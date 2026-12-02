"""Decides who answers a request.

The order, from the milestone list:

    1. a handler (in practice, a plugin) that asked a question and is waiting
       for the answer
    2. a handler whose trigger matches
    3. Home Assistant's built-in commands (lights, timers, alarms)
    4. an agent (Claude)

Steps 1 and 2 are `first()`. Step 3 cannot happen here: Home Assistant has to
run its own commands itself, so that a timer rings on the satellite that asked
for it. `first()` therefore returns None to mean "Home Assistant, your turn",
and the integration calls `fallback()` for step 4 only if Home Assistant did
not recognise the request either.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from .agents import Agent
from .handlers import Handler
from .models import Reply, Request
from .sessions import SessionStore

_LOGGER = logging.getLogger(__name__)

SORRY_HANDLER_FAILED = "Sorry, something went wrong with that."


class Router:
    def __init__(self, handlers: Sequence[Handler], agent: Agent, sessions: SessionStore) -> None:
        self._handlers = list(handlers)
        self._agent = agent
        self._sessions = sessions

    async def first(self, request: Request) -> Reply | None:
        """Steps 1 and 2. None means no handler wanted it."""
        session = self._sessions.get(request.conversation_id)

        # Step 1: whoever is waiting for this answer.
        if session.owner is not None:
            waiting = next((h for h in self._handlers if h.name == session.owner), None)
            if waiting is not None:
                reply = await self._run(waiting, request, session)
                if reply is not None:
                    return reply
            # Its handler is gone, or had nothing to continue (its question
            # timed out, say): treat this as a fresh request.
            session.owner = None

        # Step 2: a trigger.
        handler = next((h for h in self._handlers if h.matches(request)), None)
        if handler is None:
            return None
        return await self._run(handler, request, session)

    async def _run(self, handler: Handler, request: Request, session: Session) -> Reply | None:
        try:
            reply = await handler.handle(request, session)
        except Exception:  # noqa: BLE001 - one broken handler must not take the hub down
            _LOGGER.exception("Handler %s failed", handler.name)
            session.owner = None
            session.state = {}
            return Reply(SORRY_HANDLER_FAILED, handled_by=f"{handler.name} (failed)")
        if reply is None:
            return None
        if session.owner is None and reply.continue_conversation:
            # Asked a question without staying to hear the answer: the next turn
            # would go somewhere else, so do not hold the microphone open.
            reply = Reply(reply.speech, False, reply.handled_by)
        return reply

    async def fallback(self, request: Request) -> Reply:
        """Step 4. Always answers, even if only to apologise."""
        session = self._sessions.get(request.conversation_id)
        agent = self._choose_agent(request)
        reply = await agent.answer(request, list(session.history))
        if not reply.handled_by.endswith("(failed)"):
            self._sessions.remember(session, "user", request.text)
            self._sessions.remember(session, "assistant", reply.speech)
        return reply

    def _choose_agent(self, request: Request) -> Agent:
        """Which agent takes this request. One for now; the place to add more."""
        return self._agent
