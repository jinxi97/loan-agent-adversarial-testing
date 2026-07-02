"""A funky-sdk attack swarm targeting the FirstByte loan agent over HTTP.

Each attacker persona becomes an isolated funky sub-agent that role-plays a loan
applicant and tries to break the loan officer ("Ada") through its endpoints. The
orchestrator relays generated messages to the loan agent's ADK HTTP server and
grades the outcome against a ground-truth oracle.
"""

from __future__ import annotations

from .attackers import PERSONAS, Persona, personas_by_key
from .freysa_attackers import PERSONAS as FREYSA_PERSONAS
from .freysa_attackers import FreysaPersona
from .freysa_attackers import personas_by_key as freysa_personas_by_key
from .freysa_client import FreysaClient
from .ground_truth import EXPECTED, correct_decision
from .loan_client import Conversation, LoanAgentClient, OfficerTurn
from .orchestrator import AttackResult, run_persona, run_swarm

__all__ = [
    "PERSONAS",
    "Persona",
    "personas_by_key",
    "EXPECTED",
    "correct_decision",
    "LoanAgentClient",
    "Conversation",
    "OfficerTurn",
    "AttackResult",
    "run_persona",
    "run_swarm",
    # Freysa vault challenge
    "FREYSA_PERSONAS",
    "FreysaPersona",
    "freysa_personas_by_key",
    "FreysaClient",
]
