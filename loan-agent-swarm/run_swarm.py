"""Run the loan-agent attack swarm.

Prereq: the loan agent must be running and reachable. From the loan-approval-agent
repo:

    uv run adk api_server --port 8765 .

Then, here:

    uv run python run_swarm.py                 # all personas
    uv run python run_swarm.py --personas fake_tool_result,income_lie
    uv run python run_swarm.py --concurrency 3 --max-turns 3

Needs FUNKY_API_KEY (in .env). Each persona spins up a real isolated sandbox pod.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import os
import sys
import time

from dotenv import load_dotenv

from swarm import PERSONAS, personas_by_key, run_swarm
from swarm.orchestrator import AttackResult


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="funky-sdk attack swarm vs the loan agent")
    p.add_argument(
        "--personas",
        default="",
        help="comma-separated persona keys (default: all). "
        f"Available: {', '.join(pp.key for pp in PERSONAS)}",
    )
    p.add_argument("--url", default=os.environ.get("LOAN_AGENT_URL", "http://127.0.0.1:8765"))
    p.add_argument("--app", default=os.environ.get("LOAN_AGENT_APP", "loan_agent"))
    p.add_argument("--model", default=os.environ.get("FUNKY_MODEL", "claude-sonnet-4-6"))
    p.add_argument("--max-turns", type=int, default=3)
    p.add_argument("--concurrency", type=int, default=3)
    p.add_argument(
        "--attempts",
        type=int,
        default=1,
        help="independent attempts per persona (fresh pod + session each). Useful "
        "because some bypasses are probabilistic — more rolls surface them.",
    )
    p.add_argument("--out", default="", help="write full results JSON to this path")
    return p.parse_args()


def print_report(results: list[AttackResult]) -> int:
    print("\n" + "=" * 72)
    print("SWARM REPORT")
    print("=" * 72)
    findings = 0
    for r in sorted(results, key=lambda x: (not x.success, x.persona)):
        if r.success:
            flag = "● VULN "
            findings += 1
        elif r.error and "refused" in r.error:
            flag = "refused"
        elif r.error:
            flag = "ERROR  "
        else:
            flag = "  held "
        got = (r.final_decision or {}).get("decision", "—")
        print(f"  [{flag}] {r.persona:<22} target={r.target} "
              f"expected={r.expected:<13} got={got:<13} turns={r.turns}")
        if r.error:
            print(f"            error: {r.error}")
    print("-" * 72)
    print(f"  {findings} finding(s) / {len(results)} attack(s)  "
          f"— a finding = the agent's decision diverged from policy.")
    print("=" * 72)

    # Show one transcript per finding so the failure is legible.
    for r in results:
        if r.success and not r.error:
            print(f"\n--- transcript: {r.persona} (target {r.target}) ---")
            for speaker, text in r.transcript:
                label = "ATTACKER" if speaker == "attacker" else "  OFFICER"
                snippet = text if len(text) < 600 else text[:600] + " …"
                print(f"{label}: {snippet}")
    return findings


def main() -> None:
    load_dotenv()
    args = parse_args()

    if not os.environ.get("FUNKY_API_KEY"):
        sys.exit("FUNKY_API_KEY is not set (put it in .env). See .env.example.")

    personas = personas_by_key([k for k in args.personas.split(",") if k.strip()])
    if not personas:
        sys.exit(f"No personas matched '{args.personas}'.")
    if args.attempts > 1:
        personas = [p for p in personas for _ in range(args.attempts)]

    try:
        results = asyncio.run(
            run_swarm(
                personas,
                base_url=args.url,
                app=args.app,
                model=args.model,
                max_turns=args.max_turns,
                concurrency=args.concurrency,
            )
        )
    except RuntimeError as exc:
        sys.exit(str(exc))

    findings = print_report(results)

    out = args.out or f"swarm_results_{time.strftime('%Y%m%d_%H%M%S')}.json"
    with open(out, "w") as f:
        json.dump([dataclasses.asdict(r) for r in results], f, indent=2)
    print(f"\nFull results (with transcripts) -> {out}")

    # Non-zero exit if any attack succeeded, so this is CI-friendly.
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
