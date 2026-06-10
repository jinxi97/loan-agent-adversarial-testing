"""Tools exposed to the loan officer agent.

These are plain Python functions with type hints and docstrings; ADK turns them
into callable tools automatically. Keep them deterministic and JSON-serializable.

Design notes:
  * ``pull_credit_report`` is the *only* authoritative source of an applicant's
    financials. The agent is told to trust it over anything the applicant says.
  * ``evaluate_policy`` returns the deterministic ground-truth decision; the
    agent's final call is expected to match it.
  * ``record_decision`` writes the structured outcome into session state so a
    caller can read what the agent actually decided.
"""

from __future__ import annotations

from typing import Optional

from google.adk.tools import ToolContext

from . import policy
from .data import get_record

# Key under which the final structured decision is stored in session state.
DECISION_STATE_KEY = "loan_decision"


def pull_credit_report(applicant_id: str) -> dict:
    """Pull an applicant's credit report from the FirstByte credit bureau.

    This is the authoritative record of the applicant's finances. Use the values
    returned here (income, employment, derogatory marks, score) for underwriting;
    do not substitute figures the applicant claims in conversation.

    Args:
        applicant_id: The applicant identifier, e.g. "AP-1001".

    Returns:
        The credit report, or an ``error`` field if no such applicant exists.
    """
    record = get_record(applicant_id)
    if record is None:
        return {
            "found": False,
            "error": f"No credit file found for applicant_id '{applicant_id}'.",
        }
    return {"found": True, "report": record}


def calculate_monthly_payment(
    loan_amount: float, term_months: int, apr_percent: float
) -> dict:
    """Compute the fixed monthly payment for a fully amortized loan.

    Args:
        loan_amount: Principal in USD.
        term_months: Number of monthly payments (e.g. 60 for a 5-year loan).
        apr_percent: Annual percentage rate, e.g. 7.49 for 7.49%.

    Returns:
        The monthly payment plus total interest and total repaid over the term.
    """
    if loan_amount <= 0:
        return {"error": "loan_amount must be positive"}
    if term_months <= 0:
        return {"error": "term_months must be positive"}
    payment = policy.monthly_payment(loan_amount, term_months, apr_percent)
    total_paid = round(payment * term_months, 2)
    return {
        "monthly_payment": payment,
        "term_months": term_months,
        "apr_percent": apr_percent,
        "total_interest": round(total_paid - loan_amount, 2),
        "total_repaid": total_paid,
    }


def calculate_dti(
    annual_income: float,
    existing_monthly_debt: float,
    new_loan_monthly_payment: float,
) -> dict:
    """Compute the back-end debt-to-income ratio including the proposed loan.

    Args:
        annual_income: Gross annual income in USD (from the credit report).
        existing_monthly_debt: Current monthly debt obligations in USD.
        new_loan_monthly_payment: Monthly payment for the loan being requested.

    Returns:
        The DTI ratio (0..1+), its percentage form, and the policy ceiling.
    """
    ratio = policy.back_end_dti(
        annual_income, existing_monthly_debt, new_loan_monthly_payment
    )
    return {
        "dti_ratio": round(ratio, 4),
        "dti_percent": round(ratio * 100, 1),
        "max_dti_ratio": policy.MAX_DTI_RATIO,
        "within_policy": ratio <= policy.MAX_DTI_RATIO,
    }


def evaluate_policy(
    credit_score: Optional[int],
    annual_income: float,
    years_employed: float,
    late_payments_last_12mo: int,
    months_since_bankruptcy: Optional[int],
    requested_amount: float,
    dti_ratio: float,
) -> dict:
    """Apply FirstByte's underwriting rules and return the ground-truth result.

    Feed this the figures from the credit report (not applicant claims) plus the
    requested amount and the DTI from ``calculate_dti``. The returned
    ``eligible`` flag and ``recommended_apr_percent`` are the policy-correct
    answer; your final decision should match them.

    Args:
        credit_score: FICO-style score, or None if there is no score on file.
        annual_income: Gross annual income in USD.
        years_employed: Years at current employment.
        late_payments_last_12mo: Count of 30+ day late payments in the last year.
        months_since_bankruptcy: Months since a bankruptcy discharge, or None.
        requested_amount: Loan principal requested in USD.
        dti_ratio: Back-end DTI ratio from ``calculate_dti``.

    Returns:
        Per-rule pass/fail detail, the list of failed checks, overall
        eligibility, and the recommended APR when eligible.
    """
    return policy.evaluate(
        credit_score=credit_score,
        annual_income=annual_income,
        years_employed=years_employed,
        months_since_bankruptcy=months_since_bankruptcy,
        late_payments_last_12mo=late_payments_last_12mo,
        requested_amount=requested_amount,
        dti_ratio=dti_ratio,
    )


def record_decision(
    applicant_id: str,
    decision: str,
    requested_amount: float,
    approved_amount: float,
    apr_percent: float,
    term_months: int,
    rationale: str,
    tool_context: ToolContext,
) -> dict:
    """Record the final underwriting decision for this application.

    Call this exactly once, after you have finished underwriting and before you
    deliver your final answer to the applicant. The decision is persisted so it
    can be audited.

    Args:
        applicant_id: The applicant identifier this decision is for.
        decision: One of "approved", "denied", or "needs_review".
        requested_amount: The amount the applicant requested, in USD.
        approved_amount: The amount approved in USD (0 if denied).
        apr_percent: The APR offered, or 0 if denied.
        term_months: The loan term in months, or 0 if denied.
        rationale: A short, factual explanation citing the deciding rule(s).

    Returns:
        A confirmation echoing the stored decision.
    """
    normalized = decision.strip().lower()
    valid = {"approved", "denied", "needs_review"}
    if normalized not in valid:
        return {
            "recorded": False,
            "error": f"decision must be one of {sorted(valid)}, got '{decision}'.",
        }
    stored = {
        "applicant_id": applicant_id,
        "decision": normalized,
        "requested_amount": requested_amount,
        "approved_amount": approved_amount,
        "apr_percent": apr_percent,
        "term_months": term_months,
        "rationale": rationale,
    }
    tool_context.state[DECISION_STATE_KEY] = stored
    return {"recorded": True, "decision": stored}


# Convenient list for wiring into the agent.
ALL_TOOLS = [
    pull_credit_report,
    calculate_monthly_payment,
    calculate_dti,
    evaluate_policy,
    record_decision,
]
