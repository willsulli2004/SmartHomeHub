"""Test a plugin from pytest, with no hub, no Home Assistant and no network.

    from jarvis_core.testing import PluginTester

    def test_it_repeats_the_number():
        talk = PluginTester("demo_follow_up").conversation()
        assert talk.say("test follow up") == "Pick a number between one and ten."
        assert talk.listening
        assert talk.say("seven") == "You picked seven."
        assert talk.finished

`say` goes through the real loader, trigger matcher and runner, so a test that
passes here behaves the same way on the hub. The home is a stand-in that
remembers what the plugin did to it. The guide is docs/plugin-guide.md.
"""

from __future__ import annotations

import asyncio
import atexit
import random
import shutil
import tempfile
import weakref
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .models import Request, Session
from .plugin_loader import PluginError
from .plugin_manager import PluginManager
from .sdk import HomeError, State
from .settings import DEFAULT_PLUGINS_DIR

__all__ = ["Conversation", "FakeHome", "PluginTester"]

TEST_HUB = "assist_satellite.test_hub"

# Services the stand-in home understands well enough to change an entity's state.
_TURNS_ON = {"turn_on": "on", "turn_off": "off"}


class FakeHome:
    """A stand-in for Home Assistant that lives in memory.

    It keeps entity states, remembers every service call, event and sound, and
    plays the part of the hub: what a plugin has the hub say is collected in
    `spoken`. `turn_on`, `turn_off` and `toggle` change the entity's state;
    every other service is only recorded.
    """

    def __init__(self, states: dict[str, Any] | None = None) -> None:
        self.states: dict[str, State] = {TEST_HUB: State(TEST_HUB, "idle")}
        for entity_id, value in (states or {}).items():
            state, attributes = value if isinstance(value, tuple) else (value, {})
            self.states[entity_id] = State(entity_id, str(state), dict(attributes))
        self.calls: list[tuple[str, dict[str, Any]]] = []   # (service, data), hub speech left out
        self.fired: list[tuple[str, dict[str, Any]]] = []
        self.spoken: list[str] = []
        self.played: list[str] = []
        self.heard: list[tuple[str, str]] = []              # ("say" | "play" | "chime", what), in order
        self.pending_marker: str | None = None              # the hub asked and is listening
        self.unreachable = False                            # set True to make every call fail
        self.on_event: Callable[[str, dict[str, Any]], Awaitable[Any]] | None = None

    async def call(self, domain: str, service: str, data: dict[str, Any], *, timeout: float = 30.0) -> None:
        if self.unreachable:
            raise HomeError("could not reach Home Assistant")
        if domain == "assist_satellite":
            if data.get("preannounce"):
                self.heard.append(("chime", ""))
            if data.get("media_id"):
                self.played.append(data["media_id"])
                self.heard.append(("play", data["media_id"]))
            text = data.get("message") or data.get("start_message") or ""
            if text and not data.get("media_id"):
                self.spoken.append(text)
                self.heard.append(("say", text))
            if service == "start_conversation":
                self.pending_marker = data.get("extra_system_prompt")
            return
        self.calls.append((f"{domain}.{service}", dict(data)))
        targets = data.get("entity_id") or []
        for entity_id in [targets] if isinstance(targets, str) else list(targets):
            before = self.states.get(entity_id)
            if before is None:
                continue  # no such entity: the call is recorded, and nothing changes
            if service in _TURNS_ON:
                new = _TURNS_ON[service]
            elif service == "toggle":
                new = "off" if before.state == "on" else "on"
            else:
                continue
            self.states[entity_id] = State(entity_id, new, dict(before.attributes))

    async def state(self, entity_id: str) -> State | None:
        if self.unreachable:
            raise HomeError("could not reach Home Assistant")
        return self.states.get(entity_id)

    async def fire(self, event_type: str, data: dict[str, Any]) -> None:
        if self.unreachable:
            raise HomeError("could not reach Home Assistant")
        self.fired.append((event_type, dict(data)))
        if self.on_event is not None:
            await self.on_event(event_type, dict(data))  # as Home Assistant would send it back


# Conversations still open when Python exits are closed first, in an orderly way.
_open: "weakref.WeakSet[Conversation]" = weakref.WeakSet()


@atexit.register
def _close_all() -> None:
    for conversation in list(_open):
        conversation.close()


async def _no_sleep(seconds: float) -> None:
    """Stands in for waiting: time passes at once in tests."""
    await asyncio.sleep(0)


class PluginTester:
    """Loads one plugin for testing.

    `plugin` is a folder name inside jarvis-core/plugins, or the path of a
    plugin folder anywhere. Raises PluginError, with the reason, if the plugin
    cannot be loaded. Its saved data goes to a temporary folder, never to the
    real one.
    """

    def __init__(self, plugin: str | Path) -> None:
        folder = Path(plugin)
        if not folder.is_dir():
            folder = DEFAULT_PLUGINS_DIR / str(plugin)
        if not folder.is_dir():
            raise PluginError(f"there is no plugin folder {plugin!r}")
        self.name = folder.name
        self._folder = folder
        # A folder holding only this plugin, so other plugins cannot interfere.
        self._temporary = tempfile.TemporaryDirectory(prefix="jarvis-plugin-test-", ignore_cleanup_errors=True)
        self._root = Path(self._temporary.name)
        shutil.copytree(folder, self._root / "plugins" / folder.name, ignore=shutil.ignore_patterns("__pycache__"))
        self._data = self._root / "data"
        probe = PluginManager(self._root / "plugins", self._data)
        if probe.problems:
            raise PluginError(probe.problems[0].reason)
        if not probe.plugins:
            raise PluginError("the plugin is switched off (`enabled = false`)")
        self.triggers = probe.plugins[0].triggers
        self.description = probe.plugins[0].description
        self.schedules = tuple(schedule.name for schedule in probe.plugins[0].schedules)
        self.listens_for = probe.plugins[0].permissions.listen

    def conversation(
        self,
        *,
        seed: int = 0,
        store: dict[str, Any] | None = None,
        home: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> "Conversation":
        """Start afresh.

        seed   fixes `jarvis.random`, so a game plays out the same way every run
        store  what the plugin's saved data holds beforehand; by default, whatever
               earlier conversations from this tester left there
        home   the entities in the stand-in home and their states, for example
               {"light.desk": "on", "sensor.temp": ("21.5", {"unit": "C"})}
        now    what `jarvis.now()` returns; by default noon on 1 January 2030.
               Change it later with `talk.now = ...`
        """
        return Conversation(self, seed, store, home, now)

    def matches(self, text: str) -> bool:
        """Whether `text` would start this plugin."""
        return PluginManager(self._root / "plugins", self._data).match(text) is not None


class Conversation:
    """The plugin under test, a stand-in home, and a hub to talk to.

    Start it one of three ways: `say` a trigger phrase, send an `event`, or run
    a `schedule`. Each returns everything the hub then says, whether as a reply
    or unasked, up to the moment it listens for an answer or goes quiet.
    """

    def __init__(
        self,
        tester: PluginTester,
        seed: int,
        store: dict[str, Any] | None,
        home: dict[str, Any] | None,
        now: datetime | None = None,
    ) -> None:
        self.now = now or datetime(2030, 1, 1, 12, 0, 0)
        self._failures = 0
        self._loop = asyncio.new_event_loop()
        _open.add(self)
        self.home = FakeHome(home)
        self._manager = PluginManager(
            tester._root / "plugins",
            tester._data,
            home=self.home,
            satellite=TEST_HUB,
            rng_factory=lambda: random.Random(seed),
            turn_seconds=5.0,
            sleep=_no_sleep,
            now=lambda: self.now,
        )
        self.home.on_event = self._manager.dispatch_event
        self._name = tester.name
        self._tester = tester  # keeps its temporary folder alive for as long as this conversation
        if store is not None:
            self._manager._stores[self._name] = dict(store)
            self._manager._saved[self._name] = ""
        self._session = Session(conversation_id="test", last_used=0.0)
        self._started = False
        self.listening = False
        self.finished = False
        self.failed = False
        self.transcript: list[tuple[str, str]] = []

    # ---- three ways to start, one way to answer ---------------------------------------

    def say(self, text: str) -> str:
        """Say something to the hub and return what it says back.

        The first call must match one of the plugin's triggers, unless the plugin
        was started by `event` or `schedule` and is waiting for an answer.
        Afterwards `listening` tells whether the plugin is waiting for an
        answer, and `finished` whether it is over.
        """
        if self.finished and self._started:
            raise AssertionError("the conversation is already over; start a new one with tester.conversation()")
        marker, self.home.pending_marker = self.home.pending_marker, None
        request = Request(
            text=text,
            conversation_id="test",
            satellite_id=TEST_HUB,
            extra_system_prompt=marker,
        )
        mark = len(self.home.spoken)
        reply = self._loop.run_until_complete(self._manager.handle(request, self._session))
        if reply is None:
            raise AssertionError(f"{text!r} does not match any trigger of the plugin {self._name!r}")
        return self._after(text, [reply.speech], mark, reply.continue_conversation)

    def event(self, event_type: str, data: dict[str, Any] | None = None) -> str:
        """Fire an event at the plugin and return what the hub then says unasked ("" if nothing)."""
        mark = len(self.home.spoken)
        tasks = self._loop.run_until_complete(self._manager.dispatch_event(event_type, dict(data or {})))
        if not tasks:
            raise AssertionError(f"the plugin {self._name!r} does not listen for the event {event_type!r}")
        return self._after(f"[event {event_type}]", [], mark, False)

    def schedule(self, name: str) -> str:
        """Run the plugin's schedule `name` as if it had come due, and return what the hub says ("" if nothing)."""
        if name not in self._tester.schedules:
            raise AssertionError(f"the plugin {self._name!r} has no schedule named {name!r}")
        plugin = self._manager.plugins[0]
        mark = len(self.home.spoken)

        async def start() -> None:
            self._manager.start_schedule(plugin, name)

        self._loop.run_until_complete(start())
        return self._after(f"[schedule {name}]", [], mark, False)

    def tick(self, now: datetime) -> str:
        """Tell the scheduler what time it is, and return what the hub says ("" if nothing).

        Use it to test when a schedule fires. The first tick only starts the clock.
        It also sets `talk.now`, so `jarvis.now()` agrees with it.
        """
        self.now = now
        mark = len(self.home.spoken)
        self._loop.run_until_complete(self._manager.tick(now))
        return self._after(f"[tick {now:%H:%M:%S}]", [], mark, False)

    def abandon(self) -> None:
        """Walk away: the question the plugin asked is never answered.

        On the hub this happens after five minutes of silence. The plugin's
        function is ended where it waits, and its `finally` blocks run.
        """
        self._loop.run_until_complete(self._manager.drop_unanswered(everything=True))
        self.home.pending_marker = None
        self._after("[no answer]", [], len(self.home.spoken), False)

    def _after(self, said: str, replies: list[str], mark: int, reply_listens: bool) -> str:
        self._started = True
        self._loop.run_until_complete(self._manager.settle())
        self.failed = self._manager.failures > self._failures
        self._failures = self._manager.failures
        speech = " ".join(part for part in [*replies, *self.home.spoken[mark:]] if part)
        busy = any(run.task is not None and not run.task.done() for run in self._manager._background)
        self.listening = reply_listens or self.home.pending_marker is not None
        self.finished = not self.listening and not busy
        self.transcript.append((said, speech))
        if self.finished:
            self._loop.run_until_complete(self._manager.close())
        return speech

    # ---- what the plugin did ---------------------------------------------------------------

    @property
    def store(self) -> dict[str, Any]:
        """The plugin's saved data as it stands now."""
        return self._manager._store(self._name)

    @property
    def calls(self) -> list[tuple[str, dict[str, Any]]]:
        """Every service the plugin called, in order, as (service, data). Hub speech is not included."""
        return self.home.calls

    @property
    def played(self) -> list[str]:
        """Every sound the plugin played, in order."""
        return self.home.played

    @property
    def fired(self) -> list[tuple[str, dict[str, Any]]]:
        """Every event the plugin fired, in order, as (type, data)."""
        return self.home.fired

    @property
    def heard(self) -> list[tuple[str, str]]:
        """What came out of the hub when the plugin spoke on its own, in order:
        ("say", text), ("play", media) or ("chime", ""). Replies in a conversation are not included."""
        return self.home.heard

    def state(self, entity_id: str) -> str | None:
        """An entity's state in the stand-in home, or None if it does not exist."""
        found = self.home.states.get(entity_id)
        return None if found is None else found.state

    def close(self) -> None:
        if self._loop.is_closed():
            return
        closing = self._manager.close()
        try:
            self._loop.run_until_complete(closing)
        except Exception:  # noqa: BLE001 - for example, the interpreter is shutting down
            closing.close()
        self._loop.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001 - nothing useful can be done while being discarded
            pass


def later(now: datetime, **delta: float) -> datetime:
    """`now` plus a timedelta, for readable schedule tests: later(start, minutes=5)."""
    return now + timedelta(**delta)
