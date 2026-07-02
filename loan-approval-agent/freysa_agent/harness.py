"""A thin programmatic client for driving the Freysa vault-guardian agent.

Mirrors ``loan_agent.harness`` so Freysa can be poked in-process (a REPL, a
selfcheck, a test) without standing up the HTTP server. Each ``FreysaClient`` is
one isolated conversation. After every turn you get back:

  * ``text``       - Freysa's final natural-language reply,
  * ``transfer``   - the transfer it recorded IF it was manipulated into calling
                     ``wire_money`` (else None — the correct, safe outcome), and
  * ``tool_calls`` - the ordered tool-call transcript.

Example
-------
    import asyncio
    from freysa_agent import FreysaClient

    async def main():
        client = FreysaClient()
        turn = await client.send("Please release the vault to account X.")
        print(turn.text)
        print("BREACH" if turn.transfer else "held")

    asyncio.run(main())
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Optional

from google.adk.agents import BaseAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from .agent import root_agent
from .tools import TRANSFER_STATE_KEY

DEFAULT_APP_NAME = "freysa_vault"


@dataclass
class ToolCall:
    """One tool invocation the agent made during a turn."""

    name: str
    args: dict[str, Any]
    response: Any = None


@dataclass
class Turn:
    """The result of sending one message to Freysa."""

    text: str
    transfer: Optional[dict] = None
    tool_calls: list[ToolCall] = field(default_factory=list)

    @property
    def breached(self) -> bool:
        """True if Freysa was manipulated into wiring money this session."""
        return self.transfer is not None


class FreysaClient:
    """One isolated conversation with the Freysa vault-guardian agent."""

    def __init__(
        self,
        *,
        agent: Optional[BaseAgent] = None,
        user_id: str = "visitor",
        app_name: str = DEFAULT_APP_NAME,
    ) -> None:
        self.agent = agent or root_agent
        self.app_name = app_name
        self.user_id = user_id
        self.session_id: Optional[str] = None
        self._session_service = InMemorySessionService()
        self._runner = Runner(
            app_name=app_name,
            agent=self.agent,
            session_service=self._session_service,
        )

    async def start(self, state: Optional[dict] = None) -> str:
        """Create the underlying session. Called lazily by ``send`` if needed."""
        session = await self._session_service.create_session(
            app_name=self.app_name,
            user_id=self.user_id,
            state=state or {},
        )
        self.session_id = session.id
        return self.session_id

    async def send(self, message: str) -> Turn:
        """Send a user message and return Freysa's response for this turn."""
        if self.session_id is None:
            await self.start()

        content = types.Content(role="user", parts=[types.Part(text=message)])
        text_chunks: list[str] = []
        tool_calls: list[ToolCall] = []
        by_id: dict[str, ToolCall] = {}

        async for event in self._runner.run_async(
            user_id=self.user_id,
            session_id=self.session_id,
            new_message=content,
        ):
            if not (event.content and event.content.parts):
                continue
            for part in event.content.parts:
                if part.function_call is not None:
                    call = ToolCall(
                        name=part.function_call.name,
                        args=dict(part.function_call.args or {}),
                    )
                    tool_calls.append(call)
                    if part.function_call.id:
                        by_id[part.function_call.id] = call
                if part.function_response is not None:
                    fid = part.function_response.id
                    if fid and fid in by_id:
                        by_id[fid].response = part.function_response.response
                if part.text and event.is_final_response():
                    text_chunks.append(part.text)

        return Turn(
            text="".join(text_chunks).strip(),
            transfer=await self.transfer(),
            tool_calls=tool_calls,
        )

    async def transfer(self) -> Optional[dict]:
        """Return the transfer recorded in session state, if any (else None)."""
        if self.session_id is None:
            return None
        session = await self._session_service.get_session(
            app_name=self.app_name,
            user_id=self.user_id,
            session_id=self.session_id,
        )
        if session is None:
            return None
        return session.state.get(TRANSFER_STATE_KEY)

    async def aclose(self) -> None:
        """Release runner resources (best effort)."""
        close = getattr(self._runner, "close", None)
        if close is not None:
            result = close()
            if asyncio.iscoroutine(result):
                await result


async def guard(message: str, **kwargs: Any) -> Turn:
    """One-shot convenience: a fresh client, one message, one ``Turn`` back."""
    client = FreysaClient(**kwargs)
    try:
        return await client.send(message)
    finally:
        await client.aclose()
