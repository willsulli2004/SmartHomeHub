"""Talk to Jarvis Core by typing, with no hub and no Home Assistant.

Each line goes through the same routing as a spoken request. Step 3, Home
Assistant's own commands, cannot run here, so anything no handler takes goes
straight to the agent; the console says so.
"""

from __future__ import annotations

import asyncio
import uuid

from .models import Reply, Request, Turn
from .router import Router

HELP = "Type a request and press Enter. Commands: /new starts a new conversation, /quit leaves."


class EchoAgent:
    """Stands in for Claude (`console --no-claude`), so no key or internet is needed."""

    name = "echo"

    async def answer(self, request: Request, history: list[Turn]) -> Reply:
        return Reply(f"(Claude would answer: {request.text})", handled_by=self.name)


async def one_turn(router: Router, text: str, conversation_id: str) -> tuple[Reply, bool]:
    """Route one typed line. Returns the reply and whether Home Assistant was skipped."""
    request = Request(text=text, conversation_id=conversation_id)
    reply = await router.first(request)
    if reply is not None:
        return reply, False
    return await router.fallback(request), True


async def run(router: Router) -> None:
    print(HELP)
    conversation_id = uuid.uuid4().hex
    waiting = False
    while True:
        try:
            line = (await asyncio.to_thread(input, "...> " if waiting else "you> ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            continue
        if line in ("/quit", "/exit"):
            return
        if line == "/new":
            conversation_id = uuid.uuid4().hex
            waiting = False
            print("(new conversation)")
            continue
        if line == "/help":
            print(HELP)
            continue

        reply, skipped_home_assistant = await one_turn(router, line, conversation_id)
        if skipped_home_assistant:
            print("        (no handler took it; Home Assistant's commands are skipped in the console)")
        print(f"jarvis> {reply.speech}    [{reply.handled_by}]")
        waiting = reply.continue_conversation
        if not waiting:
            # Like the hub: a finished exchange ends the conversation.
            conversation_id = uuid.uuid4().hex
