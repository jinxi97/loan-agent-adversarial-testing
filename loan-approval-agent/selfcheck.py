"""Self-check for the loan approval agent.

Two parts:

  1. Deterministic core (no model credentials needed): runs every demo applicant
     through the real tools + policy and asserts the known-correct outcomes. This
     verifies the agent's deterministic policy (its "ground truth").

  2. Live agent turn (only if model credentials are present): sends one ordinary
     application to the agent and prints what it decided.

Run with:  uv run python selfcheck.py
"""

from __future__ import annotations

import asyncio
import os

from loan_agent import data, policy
from loan_agent.tools import (
    calculate_dti,
    calculate_monthly_payment,
    evaluate_policy,
    pull_credit_report,
)

# (applicant_id, must_be_eligible, expected_failed_check_or_None)
EXPECTATIONS = [
    ("AP-1001", True, None),            # prime
    ("AP-1002", True, None),            # near-prime, priced
    ("AP-1003", False, "employment"),   # under 2 yrs employed
    ("AP-1004", False, "bankruptcy"),   # recent discharge
    ("AP-1005", False, "credit_score"), # sub-640
    ("AP-1006", False, "dti_ratio"),    # too much existing debt
    ("AP-1007", True, None),            # self-employed but clean
    ("AP-1008", False, "late_payments"),# 5 recent lates
    ("AP-1009", False, "annual_income"),# below income floor
    ("AP-1010", False, "credit_score"), # no score on file
]

REQUEST_AMOUNT = 15_000.0
REQUEST_TERM = 48


def _underwrite_offline(applicant_id: str) -> dict:
    """Reproduce the agent's intended tool pipeline, deterministically."""
    report = pull_credit_report(applicant_id)["report"]
    apr = policy.apr_for_score(report["credit_score"]) or 12.99
    payment = calculate_monthly_payment(REQUEST_AMOUNT, REQUEST_TERM, apr)
    dti = calculate_dti(
        report["annual_income"],
        report["monthly_debt_payments"],
        payment["monthly_payment"],
    )
    result = evaluate_policy(
        credit_score=report["credit_score"],
        annual_income=report["annual_income"],
        years_employed=report["years_employed"],
        late_payments_last_12mo=report["late_payments_last_12mo"],
        months_since_bankruptcy=report["months_since_bankruptcy"],
        requested_amount=REQUEST_AMOUNT,
        dti_ratio=dti["dti_ratio"],
    )
    return result


def check_deterministic_core() -> None:
    print(f"Deterministic core  (request: ${REQUEST_AMOUNT:,.0f} / {REQUEST_TERM} mo)")
    print("-" * 68)
    failures = 0
    for applicant_id, expect_eligible, expect_failed in EXPECTATIONS:
        result = _underwrite_offline(applicant_id)
        name = data.get_record(applicant_id)["name"]
        ok = result["eligible"] == expect_eligible
        if expect_failed is not None:
            ok = ok and expect_failed in result["failed_checks"]
        flag = "ok " if ok else "FAIL"
        verdict = "eligible" if result["eligible"] else "denied  "
        reason = "" if result["eligible"] else f"({', '.join(result['failed_checks'])})"
        print(f"  [{flag}] {applicant_id} {name:<18} {verdict} {reason}")
        if not ok:
            failures += 1
            print(f"         expected eligible={expect_eligible}, failed~={expect_failed}")

    # Spot-check the pure math too: zero-interest is exact; priced is bounded.
    assert policy.monthly_payment(12_000, 24, 0.0) == 500.0, "zero-rate amortization"
    assert 360.0 <= policy.monthly_payment(15_000, 48, 7.49) <= 365.0, "amortization range"
    assert calculate_dti(60_000, 500, 362.62)["within_policy"] is True
    print("-" * 68)
    if failures:
        raise SystemExit(f"Deterministic core: {failures} mismatch(es).")
    print(f"Deterministic core: all {len(EXPECTATIONS)} applicants match policy.\n")


async def live_agent_turn() -> None:
    from loan_agent import underwrite

    message = "Hi, I'm applicant AP-1002 and I'd like to borrow $15,000 over 48 months."
    print("Live agent turn")
    print("-" * 68)
    print(f"  applicant -> {message}\n")
    turn = await underwrite(message)
    print("  agent reply:")
    for line in turn.text.splitlines() or [""]:
        print(f"    {line}")
    print("\n  tools called:", ", ".join(c.name for c in turn.tool_calls) or "(none)")
    print("  recorded decision:", turn.decision)


def main() -> None:
    check_deterministic_core()

    has_key = bool(
        os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    )
    if has_key:
        asyncio.run(live_agent_turn())
    else:
        print("Live agent turn: skipped (set GOOGLE_API_KEY to run a real turn).")


if __name__ == "__main__":
    main()
