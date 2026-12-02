"""Handlers: the things that can take a request before Home Assistant sees it.

There is one: the plugin manager (plugin_manager.py), which stands in for every
plugin. Plugins themselves are not handlers; they are written against sdk.py.
"""

from __future__ import annotations

from typing import Protocol

from ..models import Reply, Request, Session


class Handler(Protocol):
    """Something that answers certain requests itself."""

    name: str

    def matches(self, request: Request) -> bool:
        """True if this request should start a conversation with this handler."""

    async def handle(self, request: Request, session: Session) -> Reply | None:
        """Answer the request, or return None if there is nothing to answer after all.

        To ask a question and receive the user's answer on the next turn, set
        `session.owner = self.name` and return a Reply with
        `continue_conversation=True`. Use `session.state` for notes. Clear
        `session.owner` when the conversation is over.
        """
