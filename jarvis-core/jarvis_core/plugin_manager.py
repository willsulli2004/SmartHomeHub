"""Runs plugins: matches triggers, carries a conversation across turns, reloads on change.

To the router this is one handler. A plugin function is started as a task: by a
trigger phrase (`run`), by an event (`on_event`) or by a schedule
(`on_schedule`).

A plugin speaks in one of two ways, and can move between them:

    in a conversation   Someone spoke to the hub. What the plugin says is the
                        reply to that request. Each `ask` ends the turn with the
                        microphone open, and the next thing said is its value.

    on its own          Nobody is waiting for a reply: the plugin was started by
                        an event or schedule, or it called `play` or `wait`.
                        What it says is spoken through Home Assistant's
                        announce action, and `ask` uses its start-conversation
                        action. The answer comes back as an ordinary request
                        carrying a marker, which puts the plugin back in a
                        conversation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import secrets
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from hassil import Intents, recognize

from .models import Reply, Request, Session
from .plugin_loader import Plugin, Problem, Schedule, build_intents, discover, fingerprint
from .sdk import Event, HomeError, Jarvis, Job, PluginHome, PluginRequest, State, Stopped, _Backend

_LOGGER = logging.getLogger(__name__)

# Said alone, these end any plugin conversation. A plugin cannot switch this off.
STOP_PHRASES = {"stop", "cancel", "quit", "exit", "never mind", "nevermind", "stop it", "stop the game",
                "end the game", "end game", "that's enough", "thats enough", "i'm done", "im done"}  # fmt: skip

# Words people add out of politeness. They are ignored when deciding whether an
# answer is a stop phrase, and around a trigger phrase that would otherwise not match.
_POLITE_START = ("hey jarvis", "okay jarvis", "ok jarvis", "jarvis", "hey", "please", "can you", "could you",
                 "will you", "would you", "okay", "ok")  # fmt: skip
_POLITE_END = ("please", "jarvis", "for me", "thanks", "thank you")

SAID_NOTHING = "Okay."
STOPPED = "Okay, stopped."
SORRY_FAILED = "Sorry, something went wrong with that."
SORRY_SLOW = "Sorry, that took too long."

# The marker that ties a spoken answer back to the plugin that asked for it.
MARKER_PREFIX = "jarvis-core-plugin:"
# How long a plugin may wait() in one go, and how long the hub is given to
# finish speaking a reply before the plugin carries on by itself.
MAX_WAIT_SECONDS = 3600.0
SPEAKING_TIMEOUT_SECONDS = 60.0
# An announcement can be a whole music clip.
ANNOUNCE_TIMEOUT_SECONDS = 330.0

Sleep = Callable[[float], Awaitable[None]]


def _normal(text: str) -> str:
    return " ".join("".join(c for c in text.lower() if c.isalnum() or c in " '").split())


def without_politeness(text: str) -> str:
    """`text` in lower case without punctuation or polite words at either end."""
    words = _normal(text)
    changed = True
    while changed:
        changed = False
        for start in _POLITE_START:
            if words.startswith(start + " "):
                words, changed = words[len(start) + 1 :], True
        for end in _POLITE_END:
            if words.endswith(" " + end):
                words, changed = words[: -len(end) - 1], True
    return words


def is_stop(text: str) -> bool:
    return _normal(text) in STOP_PHRASES or without_politeness(text) in STOP_PHRASES


class _Run:
    """One plugin function in progress. It is also the channel its Jarvis object speaks through."""

    def __init__(self, manager: "PluginManager", plugin: Plugin, satellite: str | None, *, on_its_own: bool) -> None:
        self.manager = manager
        self.plugin = plugin
        self.satellite = satellite
        self.on_its_own = on_its_own          # False while in a conversation
        self.chime = on_its_own                # play the attention sound before speaking unasked
        self.speech: list[str] = []
        self.reply = ""                        # what the conversation turn should say
        self.turn: asyncio.Future[str] | None = None   # "listen" or "detach"
        self.answer: asyncio.Future[str] | None = None
        self.marker: str | None = None
        self.awaiting_marker = False           # asked through the hub; waiting for the answer
        self.task: asyncio.Task | None = None
        self.last_used = manager._clock()
        self.stop_sent = False
        self.jarvis = Jarvis(
            plugin.name,
            manager._store(plugin.name),
            manager._rng_factory(),
            self,
            PluginHome(plugin.permissions, manager._home),
            lambda: manager._now(),
        )

    def take_speech(self) -> str:
        speech, self.speech = " ".join(self.speech), []
        return speech

    # ---- the channel: called by Jarvis --------------------------------------------

    def say(self, text: str) -> None:
        self.speech.append(text)

    async def ask(self) -> str:
        self.answer = asyncio.get_running_loop().create_future()
        if not self.on_its_own:
            if self.turn is None or self.turn.done():
                raise RuntimeError("ask() was called outside the plugin's own function")
            self.reply = self.take_speech()
            self.turn.set_result("listen")
            return await self.answer

        # On its own: have the hub ask, and wait for the answer to come back
        # as a request carrying this marker.
        question = self.take_speech()
        self.marker = MARKER_PREFIX + secrets.token_hex(8)
        self.manager._waiting[self.marker] = self
        self.last_used = self.manager._clock()
        await self._hub("start_conversation", start_message=question, extra_system_prompt=self.marker)
        self.awaiting_marker = True
        return await self.answer

    async def play(self, media: str) -> None:
        await self._go_on_its_own()
        await self.flush()
        await self._hub("announce", media_id=media)

    async def wait(self, seconds: float) -> None:
        await self._go_on_its_own()
        await self.flush()
        await self.manager._sleep(max(0.0, min(seconds, MAX_WAIT_SECONDS)))
        self.chime = True  # time has passed: get attention before speaking again

    # ---- speaking on its own ------------------------------------------------------------

    async def flush(self) -> None:
        """Speak whatever has been said so far, through the hub."""
        speech = self.take_speech()
        if speech:
            await self._hub("announce", message=speech)

    async def _hub(self, action: str, **data: Any) -> None:
        if self.manager._home is None:
            raise HomeError("Jarvis Core is not connected to Home Assistant, so the hub cannot speak unasked")
        if self.satellite is None:
            raise HomeError("no hub is set to speak through (JARVIS_SATELLITE)")
        chime, self.chime = self.chime, False
        await self.manager._home.call(
            "assist_satellite",
            action,
            {"entity_id": self.satellite, "preannounce": chime, **data},
            timeout=ANNOUNCE_TIMEOUT_SECONDS,
        )

    async def _go_on_its_own(self) -> None:
        """Leave the conversation: end the turn with what was said, then wait for the hub to finish saying it."""
        if self.on_its_own:
            return
        if self.manager._home is None or self.satellite is None:
            raise HomeError("this needs a hub and a connection to Home Assistant, and one is missing")
        if self.turn is None or self.turn.done():
            raise RuntimeError("play() or wait() was called outside the plugin's own function")
        # Check the home answers while still in the conversation: if it does not,
        # this raises HomeError and the plugin can still say so in its reply.
        await self.manager._home.state(self.satellite)
        self.reply = self.take_speech()
        self.on_its_own = True
        self.manager._background.add(self)
        self.turn.set_result("detach")
        await self.manager._until_hub_is_idle(self.satellite)

    def back_in_conversation(self) -> None:
        self.on_its_own = False
        self.awaiting_marker = False
        self.marker = None
        self.chime = False
        self.manager._background.discard(self)


class PluginManager:
    name = "plugins"

    def __init__(
        self,
        plugins_dir: Path,
        data_dir: Path,
        *,
        home: _Backend | None = None,
        satellite: str | None = None,
        ttl_seconds: float = 300.0,
        turn_seconds: float = 20.0,
        clock: Callable[[], float] = time.monotonic,
        rng_factory: Callable[[], random.Random] = random.Random,
        sleep: Sleep = asyncio.sleep,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._now = now
        self.failures = 0  # plugin functions that ended in an error, for tests to look at
        self._busy_schedules: set[tuple[str, str]] = set()
        self._plugins_dir = plugins_dir
        self._data_dir = data_dir
        self._home = home
        self._satellite = satellite
        self._ttl = ttl_seconds
        self._turn_seconds = turn_seconds
        self._clock = clock
        self._rng_factory = rng_factory
        self._sleep = sleep
        self._plugins: dict[str, Plugin] = {}
        self._problems: list[Problem] = []
        self._intents: Intents | None = None
        self._fingerprint: tuple | None = None
        self._generation = 0
        self._stores: dict[str, dict[str, Any]] = {}
        self._saved: dict[str, str] = {}
        self._runs: dict[str, _Run] = {}          # in a conversation, waiting for an answer
        self._waiting: dict[str, _Run] = {}       # asked through the hub, by marker
        self._background: set[_Run] = set()       # speaking on their own
        self._due: dict[tuple[str, str], Any] = {}  # per schedule: next time, or the last day it ran
        self.refresh()

    # ---- loading -----------------------------------------------------------

    @property
    def plugins(self) -> list[Plugin]:
        return list(self._plugins.values())

    @property
    def problems(self) -> list[Problem]:
        return list(self._problems)

    @property
    def event_types(self) -> set[str]:
        """Every event some plugin listens for."""
        return {event for plugin in self._plugins.values() for event in plugin.permissions.listen}

    def refresh(self) -> bool:
        """Reload the plugins if any file changed. True if a reload happened.

        A plugin function already in progress finishes on the code it started with.
        """
        current = fingerprint(self._plugins_dir)
        if current == self._fingerprint:
            return False
        first_time = self._fingerprint is None
        self._fingerprint = current
        self._generation += 1
        plugins, problems = discover(self._plugins_dir, module_suffix=f"_{self._generation}")
        self._plugins = {plugin.name: plugin for plugin in plugins}
        self._problems = problems
        triggered = {p.name: p.triggers for p in plugins if p.triggers}
        self._intents = build_intents(triggered) if triggered else None
        _LOGGER.info(
            "%s %d plugin(s): %s",
            "Loaded" if first_time else "Reloaded",
            len(plugins),
            ", ".join(sorted(self._plugins)) or "none",
        )
        for problem in problems:
            _LOGGER.error("Plugin %s was left out: %s", problem.folder, problem.reason)
        return True

    def match(self, text: str) -> tuple[Plugin, dict[str, str]] | None:
        """The plugin whose trigger `text` matches, and the words in its slots."""
        if self._intents is None:
            return None
        result = recognize(text, self._intents)
        if result is None:
            # "Play the guessing game, please." Try again without the politeness.
            trimmed = without_politeness(text)
            if trimmed and trimmed != _normal(text):
                result = recognize(trimmed, self._intents)
        if result is None or result.intent.name not in self._plugins:
            return None
        slots = {name: str(slot.value).strip() for name, slot in result.entities.items()}
        return self._plugins[result.intent.name], slots

    # ---- the handler interface the router uses ---------------------------------

    def matches(self, request: Request) -> bool:
        if request.extra_system_prompt in self._waiting:
            return True
        self.refresh()
        return self.match(request.text) is not None

    async def handle(self, request: Request, session: Session) -> Reply | None:
        """Continue this conversation's plugin, or start the one that matches.

        None means there is nothing for a plugin to do with this request.
        """
        self._forget_stale()
        run = self._runs.get(request.conversation_id)
        if run is None and request.extra_system_prompt in self._waiting:
            # The answer to a question the hub asked on a plugin's behalf.
            run = self._waiting.pop(request.extra_system_prompt)
            run.back_in_conversation()
        if run is None:
            self.refresh()
            matched = self.match(request.text)
            if matched is None:
                session.owner = None
                return None
            run = self._start_conversation(request, *matched)
        else:
            self._continue(run, request.text)

        reply, listening = await self._finish_turn(run)
        if listening:
            run.last_used = self._clock()
            self._runs[request.conversation_id] = run
            session.owner = self.name
        else:
            self._runs.pop(request.conversation_id, None)
            session.owner = None
        self._save(run.plugin.name)
        return reply

    async def close(self) -> None:
        """Cancel everything in progress (the service is stopping)."""
        runs = {*self._runs.values(), *self._waiting.values(), *self._background}
        self._runs, self._waiting, self._background = {}, {}, set()
        tasks = [run.task for run in runs if run.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # ---- starting from an event or a schedule --------------------------------------------

    async def dispatch_event(self, event_type: str, data: dict[str, Any]) -> list[asyncio.Task]:
        """Start `on_event` in every plugin that listens for this event."""
        self.refresh()
        tasks = []
        for plugin in self._plugins.values():
            if plugin.on_event is not None and event_type in plugin.permissions.listen:
                run = _Run(self, plugin, self._satellite, on_its_own=True)
                tasks.append(self._launch(run, plugin.on_event(run.jarvis, Event(event_type, dict(data)))))
        return tasks

    async def tick(self, now: datetime) -> list[asyncio.Task]:
        """Start `on_schedule` for every schedule that has come due. Call it often.

        A schedule missed while the service was not running is skipped, not run late.
        """
        self.refresh()
        await self.drop_unanswered()
        tasks = []
        seen = set()
        for plugin in self._plugins.values():
            for schedule in plugin.schedules:
                key = (plugin.name, schedule.name)
                seen.add(key)
                if plugin.on_schedule is not None and self._is_due(key, schedule, now):
                    task = self.start_schedule(plugin, schedule.name)
                    if task is not None:
                        tasks.append(task)
        for key in [k for k in self._due if k not in seen]:
            del self._due[key]
        return tasks

    def start_schedule(self, plugin: Plugin, name: str) -> asyncio.Task | None:
        """Start a plugin's on_schedule now. None if that schedule's last run has not finished."""
        key = (plugin.name, name)
        if key in self._busy_schedules or plugin.on_schedule is None:
            return None
        self._busy_schedules.add(key)
        run = _Run(self, plugin, self._satellite, on_its_own=True)
        task = self._launch(run, plugin.on_schedule(run.jarvis, Job(name)))
        task.add_done_callback(lambda _: self._busy_schedules.discard(key))
        return task

    async def drop_unanswered(self, *, everything: bool = False) -> None:
        """End plugins whose question went unanswered for too long (or all that are waiting).

        The plugin's function is cancelled where it waits, so its `finally` blocks run.
        """
        now = self._clock()
        dropped: list[_Run] = []
        for key in [k for k, run in self._runs.items() if everything or now - run.last_used > self._ttl]:
            dropped.append(self._runs.pop(key))
        for marker in [m for m, run in self._waiting.items() if everything or now - run.last_used > self._ttl]:
            dropped.append(self._waiting.pop(marker))
        tasks = [run.task for run in dropped if run.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for run in dropped:
            self._save(run.plugin.name)

    def _is_due(self, key: tuple[str, str], schedule: Schedule, now: datetime) -> bool:
        if schedule.every is not None:
            stamp = now.timestamp()
            due = self._due.get(key)
            if not isinstance(due, float):
                self._due[key] = stamp + schedule.every  # first seen: wait one whole interval
                return False
            if stamp < due:
                return False
            self._due[key] = stamp + schedule.every
            return True
        assert schedule.at is not None
        passed = (now.hour, now.minute) >= schedule.at
        if key not in self._due:
            # First seen. If today's time has already gone by, it was missed: skip it.
            self._due[key] = now.date() if passed else None
            return False
        if passed and self._due[key] != now.date():
            self._due[key] = now.date()
            return True
        return False

    async def settle(self) -> None:
        """Wait until everything running on its own has finished or is waiting for an answer."""
        for _ in range(10_000):
            if all(run.awaiting_marker or run.task is None or run.task.done() for run in self._background):
                return
            await asyncio.sleep(0)

    # ---- one turn of a conversation ------------------------------------------------------------

    def _launch(self, run: _Run, coroutine: Awaitable[None]) -> asyncio.Task:
        if run.on_its_own:
            self._background.add(run)
        run.task = asyncio.get_running_loop().create_task(self._main(run, coroutine), name=f"plugin:{run.plugin.name}")
        return run.task

    async def _main(self, run: _Run, coroutine: Awaitable[None]) -> None:
        """Run a plugin function to its end, and deal with the end if nobody is waiting for a reply."""
        try:
            try:
                await coroutine
            except Stopped:
                if not run.on_its_own:
                    raise
            if run.on_its_own:
                await run.flush()
        except (asyncio.CancelledError, Stopped):
            raise
        except Exception as error:
            if not run.on_its_own:
                raise  # the conversation turn reports it
            self.failures += 1
            _LOGGER.error("Plugin %s failed", run.plugin.name, exc_info=error)
            try:
                run.speech = [SORRY_FAILED]
                await run.flush()
            except HomeError:
                pass  # it cannot even apologise; the log has it
        finally:
            self._background.discard(run)
            if run.marker is not None:
                self._waiting.pop(run.marker, None)
            if run.on_its_own:
                self._save(run.plugin.name)

    def _start_conversation(self, request: Request, plugin: Plugin, slots: dict[str, str]) -> _Run:
        assert plugin.run is not None
        run = _Run(self, plugin, request.satellite_id or self._satellite, on_its_own=False)
        run.turn = asyncio.get_running_loop().create_future()
        asked = PluginRequest(text=request.text, slots=slots, language=request.language, device_id=request.device_id)
        self._launch(run, plugin.run(run.jarvis, asked))
        return run

    def _continue(self, run: _Run, text: str) -> None:
        answer, run.answer = run.answer, None
        run.speech = []
        run.turn = asyncio.get_running_loop().create_future()
        if answer is None or answer.done():
            return
        if is_stop(text):
            run.stop_sent = True
            answer.set_exception(Stopped())
        else:
            answer.set_result(text)

    async def _finish_turn(self, run: _Run) -> tuple[Reply, bool]:
        """Wait until the plugin asks, leaves the conversation or finishes.

        Returns the reply and whether the hub should listen for an answer.
        """
        by = f"plugin:{run.plugin.name}"
        turn, task = run.turn, run.task
        assert turn is not None and task is not None
        await asyncio.wait({task, turn}, timeout=self._turn_seconds, return_when=asyncio.FIRST_COMPLETED)

        # Leaving the conversation is checked first: by then the task may also have finished.
        if turn.done() and turn.result() == "detach":
            return Reply(run.reply or SAID_NOTHING, handled_by=by), False

        if task.done():
            speech = run.take_speech()
            error = None if task.cancelled() else task.exception()
            if isinstance(error, Stopped):
                return Reply(speech or STOPPED, handled_by=by), False
            if error is not None or task.cancelled():
                self.failures += 1
                _LOGGER.error("Plugin %s failed", run.plugin.name, exc_info=error)
                return Reply(SORRY_FAILED, handled_by=f"{by} (failed)"), False
            return Reply(speech or SAID_NOTHING, handled_by=by), False

        if turn.done():
            if run.stop_sent:
                # It was told to stop and asked another question anyway.
                await self._cancel(run)
                return Reply(STOPPED, handled_by=by), False
            return Reply(run.reply, continue_conversation=True, handled_by=by), True

        self.failures += 1
        _LOGGER.error("Plugin %s did not answer within %s seconds", run.plugin.name, self._turn_seconds)
        await self._cancel(run)
        return Reply(SORRY_SLOW, handled_by=f"{by} (failed)"), False

    async def _cancel(self, run: _Run) -> None:
        if run.task is not None:
            run.task.cancel()
            await asyncio.gather(run.task, return_exceptions=True)

    async def _until_hub_is_idle(self, satellite: str) -> None:
        """Wait for the hub to finish speaking a reply, so the next sound does not cut it off."""
        assert self._home is not None
        await self._sleep(1.0)  # the reply has to travel back and start playing first
        waited = 0.0
        while waited < SPEAKING_TIMEOUT_SECONDS:
            try:
                state: State | None = await self._home.state(satellite)
            except HomeError:
                return
            if state is None or state.state == "idle":
                return
            await self._sleep(0.4)
            waited += 0.4

    def _forget_stale(self) -> None:
        """End conversations whose question was never answered."""
        now = self._clock()
        for key in [k for k, run in self._runs.items() if now - run.last_used > self._ttl]:
            run = self._runs.pop(key)
            if run.task is not None:
                run.task.cancel()
        for marker in [m for m, run in self._waiting.items() if now - run.last_used > self._ttl]:
            run = self._waiting.pop(marker)
            if run.task is not None:
                run.task.cancel()

    # ---- each plugin's saved data ---------------------------------------------

    def _store_path(self, name: str) -> Path:
        return self._data_dir / f"{name}.json"

    def _store(self, name: str) -> dict[str, Any]:
        if name not in self._stores:
            data: dict[str, Any] = {}
            path = self._store_path(name)
            if path.is_file():
                try:
                    loaded = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        data = loaded
                except (json.JSONDecodeError, OSError):
                    _LOGGER.error("The saved data of plugin %s could not be read; starting it empty", name)
            self._stores[name] = data
            self._saved[name] = json.dumps(data, sort_keys=True)
        return self._stores[name]

    def _save(self, name: str) -> None:
        try:
            text = json.dumps(self._stores.get(name, {}), sort_keys=True)
        except (TypeError, ValueError):
            _LOGGER.error("Plugin %s put something in its store that cannot be saved; JSON types only", name)
            return
        if text == self._saved.get(name):
            return
        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            temporary = self._store_path(name).with_suffix(".tmp")
            temporary.write_text(text, encoding="utf-8")
            temporary.replace(self._store_path(name))
            self._saved[name] = text
        except OSError:
            _LOGGER.error("The data of plugin %s could not be saved", name)
