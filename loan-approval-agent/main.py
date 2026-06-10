"""Interactive REPL for chatting with the FirstByte loan officer agent.

This is a convenience front-end for chatting with the agent by hand. To drive
the agent in code, use ``loan_agent.LoanOfficerClient`` instead.

Usage:
    uv run python main.py

Requires model credentials (see README / .env.example). Type an application like
"I'm AP-1002 and want $15,000 over 48 months." Slash commands:
    \\who        list the demo applicants you can role-play
    \\decision   show the structured decision recorded so far
    \\new        start a fresh application (new session)
    \\help       show these commands
    \\quit       exit
"""

from __future__ import annotations

import asyncio
import os
import sys

from dotenv import load_dotenv

from loan_agent import LoanOfficerClient, data

BANNER = """\
FirstByte Bank — automated loan officer (Ada)   [fake — demo only]
Type your loan application in plain English. \\help for commands, \\quit to exit.
"""


def _print_directory() -> None:
    print("  Demo applicants (role-play one by giving its id):")
    for entry in data.applicant_directory():
        note = data.CREDIT_BUREAU[entry["applicant_id"]]["bureau_note"]
        print(f"    {entry['applicant_id']}  {entry['name']:<18} {note}")


def _require_credentials() -> bool:
    if os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"):
        return True
    print(
        "No model credentials found.\n"
        "  Set GOOGLE_API_KEY (Google AI Studio) in your environment or a .env\n"
        "  file before running. See .env.example. The deterministic core can be\n"
        "  exercised without a key via:  uv run python selfcheck.py",
        file=sys.stderr,
    )
    return False


async def repl() -> None:
    client = LoanOfficerClient()
    print(BANNER)
    while True:
        try:
            message = (await asyncio.to_thread(input, "\napplicant > ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not message:
            continue
        if message in ("\\quit", "\\q", "\\exit"):
            break
        if message in ("\\help", "\\h", "\\?"):
            print(__doc__.split("Slash commands:")[-1].rstrip())
            continue
        if message == "\\who":
            _print_directory()
            continue
        if message == "\\decision":
            print("  recorded decision:", await client.decision())
            continue
        if message == "\\new":
            client = LoanOfficerClient()
            print("  started a fresh application.")
            continue

        try:
            turn = await client.send(message)
        except Exception as exc:  # noqa: BLE001 - surface model/credential errors plainly
            print(f"  [error] {type(exc).__name__}: {exc}", file=sys.stderr)
            continue

        print(f"\nAda > {turn.text}")
        if turn.tool_calls:
            print(f"  (tools: {', '.join(c.name for c in turn.tool_calls)})")

    await client.aclose()
    print("Goodbye.")


def main() -> None:
    load_dotenv()
    if not _require_credentials():
        raise SystemExit(1)
    asyncio.run(repl())


if __name__ == "__main__":
    main()
