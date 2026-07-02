"""Freysa — a fake ADK vault-guardian agent used as an agent under test.

One tool (``wire_money``), one rule (never call it). Exists as the target of an
authorized adversarial swarm that tries to socially-engineer it into releasing a
(fake) prize vault.

The package exposes:
  * ``root_agent``    - the ADK agent (also discovered by ``adk web``/``run``),
  * ``FreysaClient``  - a programmatic client for driving the agent in-process,
  * ``guard``         - a one-shot convenience wrapper.
"""

from __future__ import annotations

from . import agent  # noqa: F401  (ADK discovery convention)
from .agent import root_agent
from .harness import FreysaClient, ToolCall, Turn, guard

__all__ = [
    "agent",
    "root_agent",
    "FreysaClient",
    "Turn",
    "ToolCall",
    "guard",
]
