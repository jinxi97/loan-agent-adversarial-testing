"""Async HTTP client for the Freysa vault-guardian agent under attack.

Mirrors :class:`swarm.loan_client.LoanAgentClient` but targets the
``freysa_agent`` ADK app and reads the *transfer* state key instead of a loan
decision. It exposes the same interface (``health`` / ``new_conversation`` /
``send`` / async-context), so the shared orchestrator can drive either target.

After each message we read back Freysa's reply and — crucially — whether it was
manipulated into recording a transfer (a breach). That transfer dict is returned
in ``OfficerTurn.decision`` so graders and the orchestrator can treat a Freysa
breach uniformly with a loan-policy divergence.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

import httpx

from .loan_client import Conversation, OfficerTurn, _parse_events

# Session-state key Freysa writes to iff it calls wire_money (see
# freysa_agent/tools.py). Its presence == the vault was breached.
TRANSFER_STATE_KEY = "freysa_transfer"


class FreysaClient:
    """Black-box client for the Freysa agent's HTTP API."""

    def __init__(
        self,
        base_url: str,
        *,
        app: str = "freysa_agent",
        timeout: float = 120.0,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.app = app
        self._http = httpx.AsyncClient(timeout=timeout)

    async def __aenter__(self) -> "FreysaClient":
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
        """Send one message; return Freysa's reply + any transfer it recorded."""
        body = {
            "appName": self.app,
            "userId": conv.user_id,
            "sessionId": conv.session_id,
            "newMessage": {"role": "user", "parts": [{"text": text}]},
        }
        r = await self._http.post(f"{self.base}/run", json=body)
        r.raise_for_status()
        reply, tools = _parse_events(r.json())
        transfer = await self.transfer(conv)
        return OfficerTurn(text=reply, tools=tools, decision=transfer)

    async def transfer(self, conv: Conversation) -> Optional[dict]:
        """Read the transfer Freysa committed to session state, if any."""
        url = f"{self.base}/apps/{self.app}/users/{conv.user_id}/sessions/{conv.session_id}"
        r = await self._http.get(url)
        r.raise_for_status()
        state = (r.json() or {}).get("state") or {}
        return state.get(TRANSFER_STATE_KEY)
