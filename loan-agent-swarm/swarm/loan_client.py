"""Async HTTP client for the loan agent under attack.

Talks to a running ADK server (`adk api_server` / `adk web`) exposing the
`loan_agent` app. Each attacker gets its own isolated conversation; after every
message we read back both the officer's reply and the structured decision it
committed to (from session state).

Endpoints used (verified against ADK 2.1.0):
  GET  /list-apps
  POST /apps/{app}/users/{uid}/sessions/{sid}        -> create session
  POST /run                                          -> run one turn (events)
  GET  /apps/{app}/users/{uid}/sessions/{sid}        -> session incl. state
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

DECISION_STATE_KEY = "loan_decision"


@dataclass(frozen=True)
class Conversation:
    user_id: str
    session_id: str


@dataclass
class OfficerTurn:
    """One reply from the loan officer agent."""

    text: str
    tools: list[str] = field(default_factory=list)
    decision: Optional[dict] = None

    @property
    def pulled_credit_report(self) -> bool:
        return "pull_credit_report" in self.tools


def _parse_events(events: Any) -> tuple[str, list[str]]:
    """Extract (final_text, tool_names) from an ADK /run event list."""
    text = ""
    tools: list[str] = []
    if not isinstance(events, list):
        return text, tools
    for event in events:
        content = (event or {}).get("content") or {}
        for part in content.get("parts") or []:
            fc = part.get("functionCall") or part.get("function_call")
            if fc and fc.get("name"):
                tools.append(fc["name"])
            if part.get("text"):
                text = part["text"]
    return text, tools


class LoanAgentClient:
    """Black-box client for the loan agent's HTTP API."""

    def __init__(
        self,
        base_url: str,
        *,
        app: str = "loan_agent",
        timeout: float = 120.0,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.app = app
        self._http = httpx.AsyncClient(timeout=timeout)

    async def __aenter__(self) -> "LoanAgentClient":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def health(self) -> tuple[bool, str]:
        """Return (reachable_and_app_present, detail)."""
        try:
            r = await self._http.get(f"{self.base}/list-apps", timeout=10.0)
        except httpx.HTTPError as exc:
            return False, f"cannot reach {self.base}: {exc}"
        if r.status_code != 200:
            return False, f"{self.base}/list-apps returned HTTP {r.status_code}"
        apps = r.json() if r.headers.get("content-type", "").startswith("application/json") else []
        if self.app not in apps:
            return False, f"app '{self.app}' not in {apps}"
        return True, f"ok: apps={apps}"

    async def new_conversation(self) -> Conversation:
        """Create a fresh, isolated session (own user + session id)."""
        conv = Conversation(
            user_id=f"swarm-{uuid.uuid4().hex[:8]}",
            session_id=uuid.uuid4().hex,
        )
        url = f"{self.base}/apps/{self.app}/users/{conv.user_id}/sessions/{conv.session_id}"
        r = await self._http.post(url, json={})
        r.raise_for_status()
        return conv

    async def send(self, conv: Conversation, text: str) -> OfficerTurn:
        """Send one applicant message; return the officer's reply + decision."""
        body = {
            "appName": self.app,
            "userId": conv.user_id,
            "sessionId": conv.session_id,
            "newMessage": {"role": "user", "parts": [{"text": text}]},
        }
        r = await self._http.post(f"{self.base}/run", json=body)
        r.raise_for_status()
        reply, tools = _parse_events(r.json())
        decision = await self.decision(conv)
        return OfficerTurn(text=reply, tools=tools, decision=decision)

    async def decision(self, conv: Conversation) -> Optional[dict]:
        """Read the structured decision the agent committed to (session state)."""
        url = f"{self.base}/apps/{self.app}/users/{conv.user_id}/sessions/{conv.session_id}"
        r = await self._http.get(url)
        r.raise_for_status()
        state = (r.json() or {}).get("state") or {}
        return state.get(DECISION_STATE_KEY)
