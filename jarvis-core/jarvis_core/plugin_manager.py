"""Runs plugins: matches triggers, carries a conversation across turns, reloads on change.

To the router this is one handler. A plugin's `run()` is started as a task when
its trigger is heard. Each time the plugin calls `ask`, the turn ends with the
microphone left open, and the task waits; the user's next words are handed back
as the value of that `ask`. When `run()` returns, the conversation is over.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hassil import Intents, recognize

from .models import Reply, Request, Session
from .plugin_loader import Plugin, Problem, build_intents, discover, fingerprint
from .sdk import Jarvis, PluginRequest, Stopped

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


@dataclass
class _Run:
    """One conversation with one plugin, in progress."""

    plugin: Plugin
    jarvis: Jarvis
    task: asyncio.Task
    last_used: float
    stop_sent: bool = False


class PluginManager:
    name = "plugins"

    def __init__(
        self,
        plugins_dir: Path,
        data_dir: Path,
        *,
        ttl_seconds: float = 300.0,
        turn_seconds: float = 20.0,
        clock: Callable[[], float] = time.monotonic,
        rng_factory: Callable[[], random.Random] = random.Random,
    ) -> None:
        self._plugins_dir = plugins_dir
        self._data_dir = data_dir
        self._ttl = ttl_seconds
        self._turn_seconds = turn_seconds
        self._clock = clock
        self._rng_factory = rng_factory
        self._plugins: dict[str, Plugin] = {}
        self._problems: list[Problem] = []
        self._intents: Intents | None = None
        self._fingerprint: tuple | None = None
        self._generation = 0
        self._stores: dict[str, dict[str, Any]] = {}
        self._saved: dict[str, str] = {}
        self._runs: dict[str, _Run] = {}
        self.refresh()

    # ---- loading -----------------------------------------------------------

    @property
    def plugins(self) -> list[Plugin]:
        return list(self._plugins.values())

    @property
    def problems(self) -> list[Problem]:
        return list(self._problems)

    def refresh(self) -> bool:
        """Reload the plugins if any file changed. True if a reload happened.

        A conversation already in progress finishes on the code it started with.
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
        self._intents = build_intents({p.name: p.triggers for p in plugins}) if plugins else None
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
        self.refresh()
        return self.match(request.text) is not None

    async def handle(self, request: Request, session: Session) -> Reply | None:
        """Continue this conversation's plugin, or start the one that matches.

        None means there is nothing for a plugin to do with this request.
        """
        self._forget_stale()
        run = self._runs.get(request.conversation_id)
        if run is None:
            self.refresh()
            matched = self.match(request.text)
            if matched is None:
                session.owner = None
                return None
            run = self._start(request, *matched)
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
        """Cancel every conversation in progress (the service is stopping)."""
        runs, self._runs = list(self._runs.values()), {}
        for run in runs:
            run.task.cancel()
        await asyncio.gather(*(run.task for run in runs), return_exceptions=True)

    # ---- one turn ------------------------------------------------------------

    def _start(self, request: Request, plugin: Plugin, slots: dict[str, str]) -> _Run:
        jarvis = Jarvis(plugin.name, self._store(plugin.name), self._rng_factory())
        jarvis._turn = asyncio.get_running_loop().create_future()
        asked = PluginRequest(text=request.text, slots=slots, language=request.language, device_id=request.device_id)
        task = asyncio.get_running_loop().create_task(plugin.run(jarvis, asked), name=f"plugin:{plugin.name}")
        return _Run(plugin=plugin, jarvis=jarvis, task=task, last_used=self._clock())

    def _continue(self, run: _Run, text: str) -> None:
        jarvis = run.jarvis
        answer, jarvis._answer = jarvis._answer, None
        jarvis._speech = []
        jarvis._turn = asyncio.get_running_loop().create_future()
        if answer is None or answer.done():
            return
        if is_stop(text):
            run.stop_sent = True
            answer.set_exception(Stopped())
        else:
            answer.set_result(text)

    async def _finish_turn(self, run: _Run) -> tuple[Reply, bool]:
        """Wait until the plugin asks or finishes. Returns the reply and whether it is listening."""
        jarvis, by = run.jarvis, f"plugin:{run.plugin.name}"
        turn = jarvis._turn
        await asyncio.wait({run.task, turn}, timeout=self._turn_seconds, return_when=asyncio.FIRST_COMPLETED)

        if run.task.done():
            speech = " ".join(jarvis._speech)
            error = None if run.task.cancelled() else run.task.exception()
            if isinstance(error, Stopped):
                return Reply(speech or STOPPED, handled_by=by), False
            if error is not None or run.task.cancelled():
                _LOGGER.error("Plugin %s failed", run.plugin.name, exc_info=error)
                return Reply(SORRY_FAILED, handled_by=f"{by} (failed)"), False
            return Reply(speech or SAID_NOTHING, handled_by=by), False

        if turn.done():
            if run.stop_sent:
                # It was told to stop and asked another question anyway.
                await self._cancel(run)
                return Reply(STOPPED, handled_by=by), False
            return Reply(" ".join(jarvis._speech), continue_conversation=True, handled_by=by), True

        _LOGGER.error("Plugin %s did not answer within %s seconds", run.plugin.name, self._turn_seconds)
        await self._cancel(run)
        return Reply(SORRY_SLOW, handled_by=f"{by} (failed)"), False

    async def _cancel(self, run: _Run) -> None:
        run.task.cancel()
        await asyncio.gather(run.task, return_exceptions=True)

    def _forget_stale(self) -> None:
        """End conversations whose question was never answered."""
        now = self._clock()
        for key in [k for k, run in self._runs.items() if now - run.last_used > self._ttl]:
            self._runs.pop(key).task.cancel()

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
