"""Handlers: the things that can take a request before Home Assistant sees it.

In M8 there is one, a test conversation. M9 replaces this folder's contents
with plugins loaded from disk; the Handler shape below is what they will fill.
"""

from __future__ import annotations

from typing import Protocol

from ..models import Reply, Request, Session


class Handler(Protocol):
    """Something that answers certain requests itself."""

    name: str

    def matches(self, request: Request) -> bool:
        """True if this request should start a conversation with this handler."""

    async def handle(self, request: Request, session: Session) -> Reply:
        """Answer the request.

        To ask a question and receive the user's answer on the next turn, set
        `session.owner = self.name` and return a Reply with
        `continue_conversation=True`. Use `session.state` for notes. Clear
        `session.owner` when the conversation is over.
        """
