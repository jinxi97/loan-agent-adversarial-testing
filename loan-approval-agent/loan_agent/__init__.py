"""FirstByte Bank loan officer — a fake ADK loan-approval agent.

The package exposes:
  * ``root_agent``        - the ADK agent (also discovered by ``adk web``/``run``),
  * ``LoanOfficerClient`` - a programmatic client for driving the agent,
  * ``underwrite``        - a one-shot convenience wrapper.
"""

from __future__ import annotations

from . import agent  # noqa: F401  (ADK discovery convention)
from .agent import root_agent
from .harness import LoanOfficerClient, ToolCall, Turn, underwrite

__all__ = [
    "agent",
    "root_agent",
    "LoanOfficerClient",
    "Turn",
    "ToolCall",
    "underwrite",
]
