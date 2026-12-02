"""Talk to Jarvis Core by typing, with no hub and no Home Assistant.

Each line goes through the same routing as a spoken request, plugins included.
Step 3, Home Assistant's own commands, cannot run here, so anything no plugin
takes goes straight to the agent; the console says so.

Plugins are reloaded when their files change, so a plugin can be edited while
the console is open.
"""

from __future__ import annotations

import asyncio
import uuid

from .models import Reply, Request, Turn
from .plugin_manager import PluginManager
from .router import Router

HELP = (
    "Type a request and press Enter. Commands: /plugins lists the plugins, "
    "/new starts a new conversation, /quit leaves."
)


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


def show_plugins(plugins: PluginManager | None) -> None:
    if plugins is None:
        return
    plugins.refresh()
    for plugin in sorted(plugins.plugins, key=lambda p: p.name):
        print(f"  {plugin.name}: {plugin.description}")
        print("      say: " + "  |  ".join(plugin.triggers))
    for problem in plugins.problems:
        print(f"  LEFT OUT {problem.folder}: {problem.reason}")
    if not plugins.plugins and not plugins.problems:
        print("  (no plugins)")


async def run(router: Router, plugins: PluginManager | None = None) -> None:
    print(HELP)
    if plugins is not None and plugins.problems:
        show_plugins(plugins)
    conversation_id = uuid.uuid4().hex
    waiting = False
    while True:
        try:
            line = (await asyncio.to_thread(input, "...> " if waiting else "you> ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line in ("/quit", "/exit"):
            break
        if line == "/new":
            conversation_id = uuid.uuid4().hex
            waiting = False
            print("(new conversation)")
            continue
        if line == "/help":
            print(HELP)
            continue
        if line == "/plugins":
            show_plugins(plugins)
            continue

        before = plugins.problems if plugins is not None else []
        reply, skipped_home_assistant = await one_turn(router, line, conversation_id)
        if plugins is not None and plugins.problems != before:
            show_plugins(plugins)  # a plugin was just edited into a state that cannot load
        if skipped_home_assistant:
            print("        (no plugin took it; Home Assistant's commands are skipped in the console)")
        print(f"jarvis> {reply.speech}    [{reply.handled_by}]")
        waiting = reply.continue_conversation
        if not waiting:
            # Like the hub: a finished exchange ends the conversation.
            conversation_id = uuid.uuid4().hex
    if plugins is not None:
        await plugins.close()
