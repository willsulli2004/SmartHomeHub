"""Talk to Jarvis Core by typing, with no hub and no Home Assistant.

Each line goes through the same routing as a spoken request, plugins included.
Step 3, Home Assistant's own commands, cannot run here, so anything no plugin
takes goes straight to the agent; the console says so.

The console never touches the real home. Plugins get a stand-in: service calls
are printed, entities start "off" and remember what was done to them, and what
a plugin has the hub say unasked is printed as it happens.

Plugins are reloaded when their files change, so a plugin can be edited while
the console is open.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from typing import Any

from .models import Reply, Request, Turn
from .plugin_manager import PluginManager
from .router import Router
from .sdk import State
from .testing import FakeHome

CONSOLE_HUB = "assist_satellite.console"

HELP = (
    "Type a request and press Enter. Commands: /plugins lists the plugins, /event NAME fires an event, "
    "/schedule PLUGIN NAME runs a schedule, /set ENTITY STATE sets a state in the pretend home, "
    "/new starts a new conversation, /quit leaves."
)


class EchoAgent:
    """Stands in for Claude (`console --no-claude`), so no key or internet is needed."""

    name = "echo"

    async def answer(self, request: Request, history: list[Turn]) -> Reply:
        return Reply(f"(Claude would answer: {request.text})", handled_by=self.name)


class ConsoleHome(FakeHome):
    """The stand-in home for the console: prints what plugins do to it."""

    def __init__(self) -> None:
        super().__init__()
        self.states[CONSOLE_HUB] = State(CONSOLE_HUB, "idle")

    async def call(self, domain: str, service: str, data: dict[str, Any], *, timeout: float = 30.0) -> None:
        heard = len(self.heard)
        await super().call(domain, service, data, timeout=timeout)
        if domain == "assist_satellite":
            for kind, what in self.heard[heard:]:
                if kind == "say":
                    print(f"jarvis> {what}    [spoken by the hub unasked]")
                elif kind == "play":
                    print(f"        (the hub plays {what})")
                else:
                    print("        (attention chime)")
        else:
            print(f"        (home: {domain}.{service} {data})")

    async def state(self, entity_id: str) -> State | None:
        # Any entity a plugin asks about exists here, and starts "off".
        if entity_id not in self.states:
            self.states[entity_id] = State(entity_id, "off")
        return await super().state(entity_id)

    async def fire(self, event_type: str, data: dict[str, Any]) -> None:
        print(f"        (home: event {event_type} fired)")
        await super().fire(event_type, data)


async def one_turn(router: Router, text: str, conversation_id: str, marker: str | None = None) -> tuple[Reply, bool]:
    """Route one typed line. Returns the reply and whether Home Assistant was skipped."""
    request = Request(
        text=text,
        conversation_id=conversation_id,
        satellite_id=CONSOLE_HUB,
        extra_system_prompt=marker,
    )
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
        if plugin.triggers:
            print("      say: " + "  |  ".join(plugin.triggers))
        if plugin.permissions.listen:
            print("      events: " + ", ".join(plugin.permissions.listen))
        if plugin.schedules:
            print("      schedules: " + ", ".join(schedule.name for schedule in plugin.schedules))
    for problem in plugins.problems:
        print(f"  LEFT OUT {problem.folder}: {problem.reason}")
    if not plugins.plugins and not plugins.problems:
        print("  (no plugins)")


async def _command(line: str, plugins: PluginManager | None, home: "ConsoleHome | None") -> bool:
    """Handle /event, /schedule and /set. True if the line was one of them."""
    words = line.split()
    if plugins is None or words[0] not in ("/event", "/schedule", "/set"):
        return False
    if words[0] == "/event" and len(words) == 2:
        started = await plugins.dispatch_event(words[1], {})
        names = [p.name for p in plugins.plugins if words[1] in p.permissions.listen]
        print(f"  (ran on_event in: {', '.join(names)})" if started else f"  (no plugin listens for {words[1]})")
    elif words[0] == "/schedule" and len(words) == 3:
        plugin = next((p for p in plugins.plugins if p.name == words[1]), None)
        if plugin is None or plugin.on_schedule is None or words[2] not in [s.name for s in plugin.schedules]:
            print(f"  (the plugin {words[1]} has no schedule {words[2]})")
        elif plugins.start_schedule(plugin, words[2]) is None:
            print("  (that schedule's last run has not finished)")
        else:
            print(f"  (ran on_schedule in {words[1]})")
    elif words[0] == "/set" and len(words) == 3 and home is not None:
        home.states[words[1]] = State(words[1], words[2])
        print(f"  ({words[1]} is now {words[2]})")
    else:
        print("  usage: /event NAME   or   /schedule PLUGIN NAME   or   /set ENTITY STATE")
    await plugins.settle()
    return True


async def run(router: Router, plugins: PluginManager | None = None, home: ConsoleHome | None = None) -> None:
    print(HELP)
    if plugins is not None and plugins.problems:
        show_plugins(plugins)
    conversation_id = uuid.uuid4().hex
    waiting = False
    while True:
        if plugins is not None:
            await plugins.tick(datetime.now())  # schedules run in the console too, on this machine's clock
            await asyncio.sleep(0)
        asked_by_hub = home is not None and home.pending_marker is not None
        try:
            line = (await asyncio.to_thread(input, "...> " if waiting or asked_by_hub else "you> ")).strip()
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
        if line.startswith("/") and await _command(line, plugins, home):
            continue

        before = plugins.problems if plugins is not None else []
        marker = None
        if home is not None and home.pending_marker is not None:
            marker, home.pending_marker = home.pending_marker, None
        reply, skipped_home_assistant = await one_turn(router, line, conversation_id, marker)
        if plugins is not None and plugins.problems != before:
            show_plugins(plugins)  # a plugin was just edited into a state that cannot load
        if skipped_home_assistant:
            print("        (no plugin took it; Home Assistant's commands are skipped in the console)")
        print(f"jarvis> {reply.speech}    [{reply.handled_by}]")
        waiting = reply.continue_conversation
        if plugins is not None:
            # Let a plugin that left the conversation (a sound, a wait) carry on.
            # Real waits happen in real time here, so this can take as long as the plugin waits.
            while any(
                r.task is not None and not r.task.done() and not r.awaiting_marker for r in plugins._background
            ):
                await asyncio.sleep(0.05)
        if not waiting:
            # Like the hub: a finished exchange ends the conversation.
            conversation_id = uuid.uuid4().hex
    if plugins is not None:
        await plugins.close()
