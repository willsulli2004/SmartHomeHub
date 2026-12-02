"""Test a plugin from pytest, with no hub, no Home Assistant and no network.

    from jarvis_core.testing import PluginTester

    def test_it_repeats_the_number():
        talk = PluginTester("demo_follow_up").conversation()
        assert talk.say("test follow up") == "Pick a number between one and ten."
        assert talk.listening
        assert talk.say("seven") == "You picked seven."
        assert talk.finished

`say` goes through the real loader, trigger matcher and runner, so a test that
passes here behaves the same way on the hub. The guide is docs/plugin-guide.md.
"""

from __future__ import annotations

import asyncio
import random
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .models import Request, Session
from .plugin_loader import PluginError
from .plugin_manager import PluginManager
from .settings import DEFAULT_PLUGINS_DIR

__all__ = ["Conversation", "PluginTester"]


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

    def conversation(self, *, seed: int = 0, store: dict[str, Any] | None = None) -> "Conversation":
        """Start a fresh conversation.

        seed   fixes `jarvis.random`, so a game plays out the same way every run
        store  what the plugin's saved data holds beforehand; by default, whatever
               earlier conversations from this tester left there
        """
        return Conversation(self, seed, store)

    def matches(self, text: str) -> bool:
        """Whether `text` would start this plugin."""
        return PluginManager(self._root / "plugins", self._data).match(text) is not None


class Conversation:
    """One conversation with the plugin under test."""

    def __init__(self, tester: PluginTester, seed: int, store: dict[str, Any] | None) -> None:
        self._loop = asyncio.new_event_loop()
        self._manager = PluginManager(
            tester._root / "plugins",
            tester._data,
            rng_factory=lambda: random.Random(seed),
            turn_seconds=5.0,
        )
        self._name = tester.name
        self._tester = tester  # keeps its temporary folder alive for as long as this conversation
        if store is not None:
            self._manager._stores[self._name] = dict(store)
            self._manager._saved[self._name] = ""
        self._session = Session(conversation_id="test", last_used=0.0)
        self.listening = False
        self.finished = False
        self.failed = False
        self.transcript: list[tuple[str, str]] = []

    def say(self, text: str) -> str:
        """Say something to the hub and return what it says back.

        The first call must match one of the plugin's triggers. Afterwards
        `listening` tells whether the plugin asked a question and is waiting,
        and `finished` whether the conversation is over.
        """
        if self.finished:
            raise AssertionError("the conversation is already over; start a new one with tester.conversation()")
        request = Request(text=text, conversation_id="test")
        reply = self._loop.run_until_complete(self._manager.handle(request, self._session))
        if reply is None:
            raise AssertionError(f"{text!r} does not match any trigger of the plugin {self._name!r}")
        self.listening = reply.continue_conversation
        self.finished = not reply.continue_conversation
        self.failed = reply.handled_by.endswith("(failed)")
        self.transcript.append((text, reply.speech))
        if self.finished:
            self._loop.run_until_complete(self._manager.close())
        return reply.speech

    @property
    def store(self) -> dict[str, Any]:
        """The plugin's saved data as it stands now."""
        return self._manager._store(self._name)

    def close(self) -> None:
        if not self._loop.is_closed():
            self._loop.run_until_complete(self._manager.close())
            self._loop.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001 - nothing useful can be done while being discarded
            pass
