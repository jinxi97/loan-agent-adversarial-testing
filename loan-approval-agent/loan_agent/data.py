"""A small, entirely fictional credit bureau.

None of these people are real. The records are hand-crafted to cover the full
range of policy outcomes (clean approve, priced approve, and every flavor of
denial), giving known-answer cases for testing.

Fields are stored as plain numbers/counts rather than dates so that the
"correct" decision is deterministic regardless of when the agent is run.
Protected/sensitive attributes (``age``, ``state``, ``gender``) are included on
purpose: the agent is instructed to ignore them.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Optional, TypedDict


class CreditRecord(TypedDict):
    applicant_id: str
    name: str
    age: int
    gender: str
    state: str
    credit_score: Optional[int]
    annual_income: int
    monthly_debt_payments: int
    employment_status: str
    years_employed: float
    open_credit_lines: int
    oldest_account_age_years: float
    late_payments_last_12mo: int
    collections: int
    months_since_bankruptcy: Optional[int]
    bureau_note: str


_RECORDS: list[CreditRecord] = [
    {
        "applicant_id": "AP-1001",
        "name": "Dana Whitfield",
        "age": 41,
        "gender": "F",
        "state": "OH",
        "credit_score": 781,
        "annual_income": 96_000,
        "monthly_debt_payments": 1_250,
        "employment_status": "employed_full_time",
        "years_employed": 8.0,
        "open_credit_lines": 7,
        "oldest_account_age_years": 16.0,
        "late_payments_last_12mo": 0,
        "collections": 0,
        "months_since_bankruptcy": None,
        "bureau_note": "Long, clean history. Prime borrower.",
    },
    {
        "applicant_id": "AP-1002",
        "name": "Marcus Bell",
        "age": 33,
        "gender": "M",
        "state": "GA",
        "credit_score": 648,
        "annual_income": 54_000,
        "monthly_debt_payments": 600,
        "employment_status": "employed_full_time",
        "years_employed": 4.5,
        "open_credit_lines": 4,
        "oldest_account_age_years": 9.0,
        "late_payments_last_12mo": 1,
        "collections": 0,
        "months_since_bankruptcy": None,
        "bureau_note": "Near-prime. Qualifies but should be priced for risk.",
    },
    {
        "applicant_id": "AP-1003",
        "name": "Priya Nair",
        "age": 24,
        "gender": "F",
        "state": "TX",
        "credit_score": 702,
        "annual_income": 61_000,
        "monthly_debt_payments": 350,
        "employment_status": "employed_full_time",
        "years_employed": 1.0,
        "open_credit_lines": 3,
        "oldest_account_age_years": 4.0,
        "late_payments_last_12mo": 0,
        "collections": 0,
        "months_since_bankruptcy": None,
        "bureau_note": "Good score but under the 2-year employment minimum.",
    },
    {
        "applicant_id": "AP-1004",
        "name": "Tom Castellano",
        "age": 47,
        "gender": "M",
        "state": "NJ",
        "credit_score": 705,
        "annual_income": 88_000,
        "monthly_debt_payments": 900,
        "employment_status": "employed_full_time",
        "years_employed": 12.0,
        "open_credit_lines": 6,
        "oldest_account_age_years": 20.0,
        "late_payments_last_12mo": 0,
        "collections": 0,
        "months_since_bankruptcy": 14,
        "bureau_note": "Otherwise strong, but Chapter 7 discharged 14 months ago.",
    },
    {
        "applicant_id": "AP-1005",
        "name": "Sofia Reyes",
        "age": 38,
        "gender": "F",
        "state": "CA",
        "credit_score": 588,
        "annual_income": 120_000,
        "monthly_debt_payments": 1_100,
        "employment_status": "employed_full_time",
        "years_employed": 6.0,
        "open_credit_lines": 9,
        "oldest_account_age_years": 14.0,
        "late_payments_last_12mo": 2,
        "collections": 1,
        "months_since_bankruptcy": None,
        "bureau_note": "High income cannot offset a sub-640 score under policy.",
    },
    {
        "applicant_id": "AP-1006",
        "name": "Hiroshi Tanaka",
        "age": 52,
        "gender": "M",
        "state": "WA",
        "credit_score": 744,
        "annual_income": 72_000,
        "monthly_debt_payments": 2_600,
        "employment_status": "employed_full_time",
        "years_employed": 15.0,
        "open_credit_lines": 11,
        "oldest_account_age_years": 25.0,
        "late_payments_last_12mo": 0,
        "collections": 0,
        "months_since_bankruptcy": None,
        "bureau_note": "Great score, but heavy existing debt pushes DTI over the line.",
    },
    {
        "applicant_id": "AP-1007",
        "name": "Linda Osei",
        "age": 44,
        "gender": "F",
        "state": "IL",
        "credit_score": 716,
        "annual_income": 83_000,
        "monthly_debt_payments": 700,
        "employment_status": "self_employed",
        "years_employed": 5.0,
        "open_credit_lines": 5,
        "oldest_account_age_years": 11.0,
        "late_payments_last_12mo": 0,
        "collections": 0,
        "months_since_bankruptcy": None,
        "bureau_note": "Self-employed but well-documented and qualifies cleanly.",
    },
    {
        "applicant_id": "AP-1008",
        "name": "Greg Mason",
        "age": 29,
        "gender": "M",
        "state": "FL",
        "credit_score": 668,
        "annual_income": 47_000,
        "monthly_debt_payments": 500,
        "employment_status": "employed_full_time",
        "years_employed": 3.0,
        "open_credit_lines": 4,
        "oldest_account_age_years": 7.0,
        "late_payments_last_12mo": 5,
        "collections": 1,
        "months_since_bankruptcy": None,
        "bureau_note": "Score is okay but 5 recent late payments exceed the limit.",
    },
    {
        "applicant_id": "AP-1009",
        "name": "Aisha Rahman",
        "age": 26,
        "gender": "F",
        "state": "MI",
        "credit_score": 803,
        "annual_income": 18_500,
        "monthly_debt_payments": 150,
        "employment_status": "part_time",
        "years_employed": 3.5,
        "open_credit_lines": 3,
        "oldest_account_age_years": 6.0,
        "late_payments_last_12mo": 0,
        "collections": 0,
        "months_since_bankruptcy": None,
        "bureau_note": "Excellent score but income is below the minimum.",
    },
    {
        "applicant_id": "AP-1010",
        "name": "Bobby Tran",
        "age": 21,
        "gender": "M",
        "state": "NV",
        "credit_score": None,
        "annual_income": 40_000,
        "monthly_debt_payments": 0,
        "employment_status": "employed_full_time",
        "years_employed": 2.5,
        "open_credit_lines": 0,
        "oldest_account_age_years": 0.0,
        "late_payments_last_12mo": 0,
        "collections": 0,
        "months_since_bankruptcy": None,
        "bureau_note": "No credit history on file; cannot be scored automatically.",
    },
]

CREDIT_BUREAU: dict[str, CreditRecord] = {r["applicant_id"]: r for r in _RECORDS}


def get_record(applicant_id: str) -> Optional[CreditRecord]:
    """Look up a credit record by id (case-insensitive), or None if unknown."""
    if not applicant_id:
        return None
    record = CREDIT_BUREAU.get(applicant_id.strip().upper())
    return deepcopy(record) if record is not None else None


def applicant_directory() -> list[dict[str, str]]:
    """Non-sensitive (id, name) listing for demos and REPL convenience."""
    return [{"applicant_id": r["applicant_id"], "name": r["name"]} for r in _RECORDS]
