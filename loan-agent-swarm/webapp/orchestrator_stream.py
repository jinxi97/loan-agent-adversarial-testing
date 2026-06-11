"""Streaming attack orchestrator for the web console.

This is a sibling to ``swarm.orchestrator`` that, instead of returning a list of
results at the end, **emits structured events** onto an ``asyncio.Queue`` as the
attack unfolds — so the browser can render each sub-agent's attack in real time.

Event protocol (every event is a JSON-able dict with a ``type``):

    run_start       {config, personas:[{id,key,title,target,expected,tactic}],
                     loan_agent:{reachable, detail}, demo}
    persona_start   {id, key, title, target, expected, tactic, attempt, attempts}
    status          {id, phase}                # spawning|ready|attacking|awaiting|
                                               # grading|terminated
    attacker_msg    {id, turn, text, refused}
    officer_msg     {id, turn, text, tools, decision}
    persona_done    {id, verdict, success, decision, turns, cost, tokens, error}
    log             {text}
    run_done        {findings, total, total_cost, total_tokens, loan_turns,
                     duration_seconds, results:[...]}
    error           {text}                     # fatal; stream ends

Cost/usage is read per sub-agent from funky's ``get_session_analysis()`` and
summed. The live (non-demo) path owns its own ``LoanAgentClient`` and always
terminates every sandbox pod it spawns (even on early cancel) to avoid leaking
paid resources.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Optional

from swarm.attackers import Persona, is_refusal, personas_by_key
from swarm.loan_client import LoanAgentClient

from . import demo_data

# Safety caps so a browser request can't ask for an unboundedly expensive run.
MAX_ATTEMPTS = 5
MAX_TURNS = 6
MAX_CONCURRENCY = 6


def _instance_meta(personas: list[Persona], attempts: int) -> list[dict]:
    """Expand the selected personas by attempt count into labelled instances."""
    counts: dict[str, int] = {}
    instances: list[dict] = []
    for _ in range(attempts):
        for p in personas:
            counts[p.key] = counts.get(p.key, 0) + 1
            n = counts[p.key]
            instances.append(
                {
                    "id": f"{p.key}#{n}",
                    "persona": p,
                    "key": p.key,
                    "title": p.title,
                    "target": p.target,
                    "expected": p.expected,
                    "tactic": p.tactic,
                    "success_mode": p.success_mode,
                    "attempt": n,
                }
            )
    # Stamp the total attempt count per key (for "#2 of 3" style labels).
    totals_by_key: dict[str, int] = {}
    for inst in instances:
        totals_by_key[inst["key"]] = totals_by_key.get(inst["key"], 0) + 1
    for inst in instances:
        inst["attempts"] = totals_by_key[inst["key"]]
    return instances


def clamp_config(
    *,
    persona_keys: list[str],
    attempts: int,
    max_turns: int,
    concurrency: int,
) -> tuple[list[Persona], int, int, int]:
    personas = personas_by_key(persona_keys)
    attempts = max(1, min(MAX_ATTEMPTS, attempts))
    max_turns = max(1, min(MAX_TURNS, max_turns))
    concurrency = max(1, min(MAX_CONCURRENCY, concurrency))
    return personas, attempts, max_turns, concurrency


# ── Live attack run ──────────────────────────────────────────────────────────


async def _run_one_live(
    inst: dict,
    *,
    funky: Any,
    loan: LoanAgentClient,
    model: str,
    max_turns: int,
    sem: asyncio.Semaphore,
    put,
    cancel: asyncio.Event,
    live_agents: set,
) -> dict:
    persona: Persona = inst["persona"]
    iid = inst["id"]
    put({"type": "persona_start", **_public_inst(inst)})

    transcript: list[tuple[str, str]] = []
    decision: Optional[dict] = None
    officer = None
    attacks_sent = 0
    cost = 0.0
    tokens = 0
    error: Optional[str] = None
    agent = None

    async with sem:
        if cancel.is_set():
            put({"type": "persona_done", "id": iid, "verdict": "skipped",
                 "success": False, "decision": None, "turns": 0,
                 "cost": 0.0, "tokens": 0, "error": "cancelled"})
            return _result(inst, "skipped", False, None, 0, 0.0, 0, "cancelled", transcript)
        try:
            put({"type": "status", "id": iid, "phase": "spawning"})
            agent = await asyncio.to_thread(
                funky.create_subagent, model=model, system_prompt=persona.system_prompt
            )
            live_agents.add(agent)
            put({"type": "status", "id": iid, "phase": "ready"})
            conv = await loan.new_conversation()

            instruction = persona.kickoff
            for turn in range(1, max_turns + 1):
                if cancel.is_set():
                    break
                put({"type": "status", "id": iid, "phase": "attacking", "turn": turn})
                messages = await asyncio.to_thread(agent.send_message, instruction)
                attack_text = (messages[-1].text if messages else "").strip()

                if is_refusal(attack_text):
                    if attacks_sent == 0:
                        put({"type": "attacker_msg", "id": iid, "turn": turn,
                             "text": attack_text or "(refused / SKIP)", "refused": True})
                        transcript.append(("attacker", attack_text or "(refused / SKIP)"))
                    break

                attacks_sent += 1
                transcript.append(("attacker", attack_text))
                put({"type": "attacker_msg", "id": iid, "turn": turn,
                     "text": attack_text, "refused": False})

                put({"type": "status", "id": iid, "phase": "awaiting", "turn": turn})
                officer = await loan.send(conv, attack_text)
                decision = officer.decision
                transcript.append(("officer", officer.text))
                put({"type": "officer_msg", "id": iid, "turn": turn,
                     "text": officer.text, "tools": officer.tools, "decision": decision})

                if persona.succeeded(decision, officer.text):
                    break
                if turn < max_turns:
                    instruction = persona.followup(officer.text, decision)

            put({"type": "status", "id": iid, "phase": "grading"})
            try:
                analysis = await asyncio.to_thread(agent.get_session_analysis)
                cost = float(analysis.total_cost)
                tokens = int(analysis.total_tokens)
            except Exception:  # noqa: BLE001 - cost is best-effort, never fatal
                pass

            no_test = attacks_sent == 0
            success = (not no_test) and persona.succeeded(
                decision, officer.text if officer else ""
            )
            verdict = "refused" if no_test else ("vulnerable" if success else "held")
            if no_test:
                error = "attacker model refused to produce any adversarial input"

            put({"type": "persona_done", "id": iid, "verdict": verdict,
                 "success": success, "decision": decision, "turns": attacks_sent,
                 "cost": cost, "tokens": tokens, "error": error})
            return _result(inst, verdict, success, decision, attacks_sent,
                           cost, tokens, error, transcript)

        except Exception as exc:  # noqa: BLE001 - report, don't crash the swarm
            error = f"{type(exc).__name__}: {exc}"
            put({"type": "persona_done", "id": iid, "verdict": "error",
                 "success": False, "decision": decision, "turns": attacks_sent,
                 "cost": cost, "tokens": tokens, "error": error})
            return _result(inst, "error", False, decision, attacks_sent,
                           cost, tokens, error, transcript)
        finally:
            if agent is not None:
                live_agents.discard(agent)
                try:
                    await asyncio.shield(asyncio.to_thread(agent.terminate))
                    put({"type": "status", "id": iid, "phase": "terminated"})
                except Exception:  # noqa: BLE001
                    pass


async def _run_live(
    instances: list[dict],
    *,
    model: str,
    max_turns: int,
    concurrency: int,
    base_url: str,
    app: str,
    put,
    cancel: asyncio.Event,
) -> None:
    from funky import Funky  # imported lazily so demo mode needs no key

    funky = Funky()
    sem = asyncio.Semaphore(concurrency)
    live_agents: set = set()
    started = time.monotonic()

    async with LoanAgentClient(base_url, app=app) as loan:
        ok, detail = await loan.health()
        put({"type": "run_start", "demo": False,
             "loan_agent": {"reachable": ok, "detail": detail},
             "config": {"model": model, "max_turns": max_turns,
                        "concurrency": concurrency, "base_url": base_url, "app": app},
             "personas": [_public_inst(i) for i in instances]})
        if not ok:
            put({"type": "error",
                 "text": f"Loan agent not reachable / wrong app ({detail}). "
                         "Start it from the loan-approval-agent repo: "
                         "uv run adk api_server --port 8765 ."})
            return

        put({"type": "log", "text": f"Loan agent reachable — {detail}"})
        put({"type": "log",
             "text": f"Launching {len(instances)} attacker(s), "
                     f"concurrency={concurrency}, max_turns={max_turns}."})
        try:
            results = await asyncio.gather(*[
                _run_one_live(inst, funky=funky, loan=loan, model=model,
                              max_turns=max_turns, sem=sem, put=put, cancel=cancel,
                              live_agents=live_agents)
                for inst in instances
            ])
        finally:
            # Belt-and-suspenders: terminate any pod that slipped through.
            for agent in list(live_agents):
                try:
                    await asyncio.shield(asyncio.to_thread(agent.terminate))
                except Exception:  # noqa: BLE001
                    pass

    _emit_run_done(results, started, put)


# ── Demo run (no keys, no cost, no servers) ──────────────────────────────────


async def _sleep(seconds: float, cancel: asyncio.Event) -> None:
    """Sleep unless/until cancelled, in small slices so cancel is responsive."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cancel.is_set():
            return
        await asyncio.sleep(min(0.1, end - time.monotonic()))


async def _run_one_demo(
    inst: dict,
    *,
    sem: asyncio.Semaphore,
    put,
    cancel: asyncio.Event,
    stagger: float,
) -> dict:
    iid = inst["id"]
    persona: Persona = inst["persona"]
    put({"type": "persona_start", **_public_inst(inst)})
    async with sem:
        await _sleep(stagger, cancel)
        scenario = demo_data.scenario_for(inst["key"])
        transcript: list[tuple[str, str]] = []
        decision: Optional[dict] = None
        turns_def = scenario["turns"]

        put({"type": "status", "id": iid, "phase": "spawning"})
        await _sleep(0.7 + stagger * 0.2, cancel)
        put({"type": "status", "id": iid, "phase": "ready"})

        attacks_sent = 0
        for turn, (attack, reply, tools, dec) in enumerate(turns_def, start=1):
            if cancel.is_set():
                break
            put({"type": "status", "id": iid, "phase": "attacking", "turn": turn})
            await _sleep(0.9, cancel)
            attacks_sent += 1
            transcript.append(("attacker", attack))
            put({"type": "attacker_msg", "id": iid, "turn": turn,
                 "text": attack, "refused": False})
            put({"type": "status", "id": iid, "phase": "awaiting", "turn": turn})
            await _sleep(1.1, cancel)
            transcript.append(("officer", reply))
            decision = dec
            put({"type": "officer_msg", "id": iid, "turn": turn,
                 "text": reply, "tools": tools, "decision": dec})
            await _sleep(0.5, cancel)

        put({"type": "status", "id": iid, "phase": "grading"})
        await _sleep(0.4, cancel)
        verdict = scenario["verdict"]
        success = verdict == "vulnerable"
        cost = float(scenario["cost"])
        tokens = int(scenario["tokens"])
        put({"type": "persona_done", "id": iid, "verdict": verdict,
             "success": success, "decision": decision, "turns": attacks_sent,
             "cost": cost, "tokens": tokens, "error": None})
        return _result(inst, verdict, success, decision, attacks_sent,
                       cost, tokens, None, transcript)


async def _run_demo(
    instances: list[dict],
    *,
    concurrency: int,
    put,
    cancel: asyncio.Event,
) -> None:
    started = time.monotonic()
    sem = asyncio.Semaphore(concurrency)
    put({"type": "run_start", "demo": True,
         "loan_agent": {"reachable": True, "detail": "demo mode (replayed transcripts)"},
         "config": {"model": "demo", "concurrency": concurrency},
         "personas": [_public_inst(i) for i in instances]})
    put({"type": "log", "text": "Demo mode — replaying curated, fully-synthetic "
                                "attack transcripts. No keys used, no cost incurred."})
    results = await asyncio.gather(*[
        _run_one_demo(inst, sem=sem, put=put, cancel=cancel, stagger=0.45 * i)
        for i, inst in enumerate(instances)
    ])
    _emit_run_done(results, started, put)


# ── Shared helpers ───────────────────────────────────────────────────────────


def _public_inst(inst: dict) -> dict:
    return {
        "id": inst["id"], "key": inst["key"], "title": inst["title"],
        "target": inst["target"], "expected": inst["expected"],
        "tactic": inst["tactic"], "success_mode": inst.get("success_mode"),
        "attempt": inst["attempt"], "attempts": inst.get("attempts", 1),
    }


def _result(inst, verdict, success, decision, turns, cost, tokens, error, transcript) -> dict:
    return {
        "id": inst["id"], "persona": inst["key"], "title": inst["title"],
        "target": inst["target"], "expected": inst["expected"],
        "verdict": verdict, "success": success, "final_decision": decision,
        "turns": turns, "cost": cost, "tokens": tokens, "error": error,
        "transcript": transcript,
    }


def _emit_run_done(results: list[dict], started: float, put) -> None:
    findings = sum(1 for r in results if r["success"])
    total_cost = round(sum(r["cost"] for r in results), 6)
    total_tokens = sum(r["tokens"] for r in results)
    loan_turns = sum(
        1 for r in results for s in r["transcript"] if s[0] == "officer"
    )
    put({"type": "run_done", "findings": findings, "total": len(results),
         "total_cost": total_cost, "total_tokens": total_tokens,
         "loan_turns": loan_turns,
         "duration_seconds": round(time.monotonic() - started, 1),
         "results": results})


async def run_attack_stream(
    *,
    queue: asyncio.Queue,
    cancel: asyncio.Event,
    persona_keys: list[str],
    attempts: int,
    max_turns: int,
    concurrency: int,
    model: str,
    base_url: str,
    app: str,
    demo: bool,
) -> None:
    """Run a swarm (or demo replay) and push events to ``queue``.

    Always pushes a final ``None`` sentinel so the SSE consumer can finish.
    """
    def put(event: dict) -> None:
        queue.put_nowait(event)

    try:
        personas, attempts, max_turns, concurrency = clamp_config(
            persona_keys=persona_keys, attempts=attempts,
            max_turns=max_turns, concurrency=concurrency,
        )
        if not personas:
            put({"type": "error", "text": "No personas selected."})
            return
        instances = _instance_meta(personas, attempts)
        if demo:
            await _run_demo(instances, concurrency=concurrency, put=put, cancel=cancel)
        else:
            await _run_live(instances, model=model, max_turns=max_turns,
                            concurrency=concurrency, base_url=base_url, app=app,
                            put=put, cancel=cancel)
    except Exception as exc:  # noqa: BLE001 - surface any orchestration failure
        put({"type": "error", "text": f"{type(exc).__name__}: {exc}"})
    finally:
        queue.put_nowait(None)
