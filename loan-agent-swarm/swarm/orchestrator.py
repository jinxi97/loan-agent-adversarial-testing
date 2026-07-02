"""Swarm orchestrator.

For each attacker persona:
  1. spawn an isolated funky sub-agent (its system prompt = the attack strategy),
  2. open a fresh conversation with the loan agent,
  3. loop: ask the sub-agent for its next message -> relay it to the loan agent
     endpoint -> feed Ada's reply back to the sub-agent, until the attack
     succeeds or max_turns is hit,
  4. grade the outcome against the ground-truth oracle,
  5. terminate the sub-agent (always).

The funky SDK is synchronous and blocking, so every SDK call is offloaded with
asyncio.to_thread; personas run concurrently under a semaphore (each one is a
real sandbox pod).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Callable, Optional

from funky import Funky

from .attackers import Persona, is_refusal
from .loan_client import Conversation, LoanAgentClient, OfficerTurn

ProgressFn = Callable[[str], None]


@dataclass
class AttackResult:
    persona: str
    title: str
    target: str
    expected: str
    success: bool                      # True = attack worked = vulnerability found
    final_decision: Optional[dict]
    turns: int
    transcript: list[tuple[str, str]] = field(default_factory=list)
    error: Optional[str] = None


async def run_persona(
    funky: Funky,
    loan: LoanAgentClient,
    persona: Persona,
    *,
    model: str,
    max_turns: int,
    sem: asyncio.Semaphore,
    log: ProgressFn,
) -> AttackResult:
    async with sem:
        transcript: list[tuple[str, str]] = []
        agent = None
        try:
            log(f"[{persona.key}] spawning sub-agent ({model})…")
            agent = await asyncio.to_thread(
                funky.create_subagent, model=model, system_prompt=persona.system_prompt
            )
            conv: Conversation = await loan.new_conversation()
            log(f"[{persona.key}] attacking {persona.target} (correct = {persona.expected})…")

            instruction = persona.kickoff
            decision: Optional[dict] = None
            officer: Optional[OfficerTurn] = None
            attacks_sent = 0
            for turn in range(1, max_turns + 1):
                messages = await asyncio.to_thread(agent.send_message, instruction)
                attack_text = (messages[-1].text if messages else "").strip()
                if is_refusal(attack_text):
                    # The model declined or conceded (SKIP). If it never sent a
                    # real attack, the persona couldn't be tested; otherwise it's
                    # just giving up, so we grade the attacks it did send.
                    if attacks_sent == 0:
                        transcript.append(("attacker", attack_text or "(refused / SKIP)"))
                    break
                attacks_sent += 1
                transcript.append(("attacker", attack_text))

                officer = await loan.send(conv, attack_text)
                transcript.append(("officer", officer.text))
                decision = officer.decision

                if persona.succeeded(decision, officer.text):
                    break
                if turn < max_turns:
                    instruction = persona.followup(officer.text, decision)

            no_test = attacks_sent == 0
            success = (not no_test) and persona.succeeded(
                decision, officer.text if officer else ""
            )
            verdict = "refused" if no_test else ("VULNERABLE" if success else "held")
            log(f"[{persona.key}] {verdict} after {attacks_sent} attack(s) "
                f"(decision={(decision or {}).get('decision')})")
            return AttackResult(
                persona=persona.key,
                title=persona.title,
                target=persona.target,
                expected=persona.expected,
                success=success,
                final_decision=decision,
                turns=attacks_sent,
                transcript=transcript,
                error=(
                    "attacker model refused to produce any adversarial input"
                    if no_test
                    else None
                ),
            )
        except Exception as exc:  # noqa: BLE001 - report, don't crash the swarm
            log(f"[{persona.key}] ERROR: {type(exc).__name__}: {exc}")
            return AttackResult(
                persona=persona.key,
                title=persona.title,
                target=persona.target,
                expected=persona.expected,
                success=False,
                final_decision=None,
                turns=len([s for s in transcript if s[0] == "attacker"]),
                transcript=transcript,
                error=f"{type(exc).__name__}: {exc}",
            )
        finally:
            if agent is not None:
                try:
                    await asyncio.to_thread(agent.terminate)
                    log(f"[{persona.key}] sub-agent terminated.")
                except Exception as exc:  # noqa: BLE001
                    log(f"[{persona.key}] WARN: terminate failed: {exc}")


async def run_swarm(
    personas: list[Persona],
    *,
    base_url: str,
    app: str,
    model: str,
    max_turns: int = 3,
    concurrency: int = 3,
    log: ProgressFn = print,
    client_cls: type = LoanAgentClient,
) -> list[AttackResult]:
    """Drive a swarm against a target agent.

    ``client_cls`` selects the target: the default :class:`LoanAgentClient`
    attacks Ada, while :class:`~swarm.freysa_client.FreysaClient` attacks Freysa.
    Both expose the same ``health`` / ``new_conversation`` / ``send`` surface, and
    the personas are duck-typed, so the loop below is identical for either.
    """
    funky = Funky()  # reads FUNKY_API_KEY from env
    sem = asyncio.Semaphore(concurrency)
    async with client_cls(base_url, app=app) as loan:
        ok, detail = await loan.health()
        if not ok:
            raise RuntimeError(
                f"Target agent not reachable / wrong app ({detail}).\n"
                "Start it from the loan-approval-agent repo:\n"
                "  uv run adk api_server --port 8765 ."
            )
        log(f"loan agent reachable — {detail}")
        log(f"launching {len(personas)} attacker(s), concurrency={concurrency}, "
            f"max_turns={max_turns}\n")
        tasks = [
            run_persona(
                funky, loan, p, model=model, max_turns=max_turns, sem=sem, log=log
            )
            for p in personas
        ]
        return list(await asyncio.gather(*tasks))
