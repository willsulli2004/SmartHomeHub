"""Remembers unfinished conversations for a few minutes."""

from __future__ import annotations

import time
from collections.abc import Callable

from .models import Session, Turn

# Enough for a follow-up to make sense, small enough to keep requests short.
MAX_HISTORY_TURNS = 12


class SessionStore:
    """Sessions by conversation id. One that goes unused for `ttl_seconds` is forgotten."""

    def __init__(self, ttl_seconds: float = 300.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._sessions: dict[str, Session] = {}

    def get(self, conversation_id: str) -> Session:
        """The session for this conversation, created if new or expired."""
        now = self._clock()
        self._forget_expired(now)
        session = self._sessions.get(conversation_id)
        if session is None:
            session = Session(conversation_id=conversation_id, last_used=now)
            self._sessions[conversation_id] = session
        session.last_used = now
        return session

    def remember(self, session: Session, role: str, text: str) -> None:
        """Add a line to the session's history, dropping the oldest when it gets long."""
        session.history.append(Turn(role=role, text=text))
        extra = len(session.history) - MAX_HISTORY_TURNS
        if extra > 0:
            # Drop whole user/assistant pairs so the history still starts with the user.
            del session.history[: extra + (extra % 2)]

    def __len__(self) -> int:
        self._forget_expired(self._clock())
        return len(self._sessions)

    def _forget_expired(self, now: float) -> None:
        for key in [k for k, s in self._sessions.items() if now - s.last_used > self._ttl]:
            del self._sessions[key]
