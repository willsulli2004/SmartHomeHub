"""Agents: what answers a request nothing else claimed.

An agent is given the request and the conversation so far and returns a reply.
M8 has one, which answers questions with Claude. The Agent shape is deliberately
small so that other kinds (one that diagnoses a problem, one that drafts an
automation) can be added later and chosen per request in router.py.
"""

from __future__ import annotations

from typing import Protocol

from ..models import Reply, Request, Turn


class Agent(Protocol):
    name: str

    async def answer(self, request: Request, history: list[Turn]) -> Reply:
        """Answer `request`. `history` holds the earlier turns, oldest first, and
        does not include this request."""
