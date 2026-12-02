"""Finds plugins on disk and checks they are fit to load.

A plugin is a folder holding `plugin.toml` (what it is and what starts it) and
`plugin.py` (what it does). A plugin that fails any check here is left out and
the reason recorded; the others load normally.
"""

from __future__ import annotations

import importlib.util
import inspect
import re
import sys
import tomllib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hassil import Intents, recognize

MANIFEST = "plugin.toml"
CODE = "plugin.py"

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,39}$")

# Plugins are tried before Home Assistant's own commands, so a trigger that is
# too broad would swallow them. A plugin whose trigger matches any of these is
# refused.
EVERYDAY_COMMANDS = [
    "turn on the lights", "turn off the lights", "turn on the kitchen lights", "turn off the bedroom light",
    "turn on the fan", "dim the lights", "set the lights to fifty percent", "lights on", "lights off",
    "set a timer for five minutes", "set a ten minute timer", "cancel the timer", "cancel my timer",
    "how long is left on the timer", "pause the timer",
    "set an alarm for seven am", "set an alarm for 7:30", "cancel my alarm", "cancel the alarm",
    "when is my alarm", "stop the alarm",
    "what time is it", "what is the time", "what day is it", "what is the date", "what is the weather",
    "what's the temperature", "volume up", "volume down", "set the volume to fifty percent",
    "pause", "play", "next", "stop", "cancel", "never mind", "yes", "no", "help", "hello", "thank you",
    "why is the sky blue", "who are you", "what can you do",
]  # fmt: skip


class PluginError(Exception):
    """A plugin cannot be loaded. The message says why, in words for its author."""


@dataclass(frozen=True)
class Plugin:
    name: str
    description: str
    version: str
    triggers: tuple[str, ...]
    run: Callable[[Any, Any], Awaitable[None]]
    folder: Path


@dataclass(frozen=True)
class Problem:
    """A plugin folder that was left out, and why."""

    folder: str
    reason: str


def slot_names(trigger: str) -> list[str]:
    return re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", trigger)


def build_intents(triggers_by_plugin: dict[str, tuple[str, ...]]) -> Intents:
    """One matcher for the given plugins. Every {slot} accepts any words."""
    slots = {name for triggers in triggers_by_plugin.values() for t in triggers for name in slot_names(t)}
    return Intents.from_dict(
        {
            "language": "en",
            "intents": {
                name: {"data": [{"sentences": list(triggers)}]} for name, triggers in triggers_by_plugin.items()
            },
            "lists": {slot: {"wildcard": True} for slot in sorted(slots)},
        }
    )


def fixed_word_count(trigger: str) -> int:
    """How many words of a trigger must always be said: not slots, not optional parts."""
    text = re.sub(r"\{[^}]*\}", " ", trigger)
    while re.search(r"\[[^\[\]]*\]", text):
        text = re.sub(r"\[[^\[\]]*\]", " ", text)
    while re.search(r"\([^()]*\)", text):
        text = re.sub(r"\([^()]*\)", " word ", text)
    return len(re.findall(r"[A-Za-z0-9']+", text))


def check_triggers(name: str, triggers: Any) -> tuple[str, ...]:
    if not isinstance(triggers, list) or not triggers or not all(isinstance(t, str) and t.strip() for t in triggers):
        raise PluginError("`triggers` must be a list of at least one phrase")
    cleaned = tuple(t.strip() for t in triggers)
    for trigger in cleaned:
        try:
            intents = build_intents({name: (trigger,)})
            recognize("this checks that the trigger can be read", intents)
        except Exception as error:  # noqa: BLE001 - hassil raises several kinds
            raise PluginError(f"the trigger {trigger!r} is not written correctly: {error}") from error
        if fixed_word_count(trigger) < 2:
            raise PluginError(
                f"the trigger {trigger!r} is too broad: it needs at least two words that are always said"
            )
        for command in EVERYDAY_COMMANDS:
            if recognize(command, intents) is not None:
                raise PluginError(
                    f"the trigger {trigger!r} would take over the everyday request {command!r}; make it more specific"
                )
    return cleaned


def read_manifest(folder: Path) -> dict[str, Any]:
    path = folder / MANIFEST
    if not path.is_file():
        raise PluginError(f"there is no {MANIFEST}")
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise PluginError(f"{MANIFEST} could not be read: {error}") from error


def load_plugin(folder: Path, module_suffix: str = "") -> Plugin | None:
    """Load the plugin in `folder`. None if it is switched off (`enabled = false`).

    Raises PluginError if it cannot be loaded.
    """
    manifest = read_manifest(folder)
    if manifest.get("enabled", True) is False:
        return None

    name = manifest.get("name")
    if not isinstance(name, str) or not NAME_PATTERN.match(name):
        raise PluginError("`name` must be lower-case letters, digits and underscores, starting with a letter")
    if name != folder.name:
        raise PluginError(f"`name` is {name!r} but the folder is called {folder.name!r}; they must match")
    description = manifest.get("description")
    if not isinstance(description, str) or not description.strip():
        raise PluginError("`description` is missing: one sentence saying what the plugin does")
    version = str(manifest.get("version", "0.1.0"))
    triggers = check_triggers(name, manifest.get("triggers"))

    code = folder / CODE
    if not code.is_file():
        raise PluginError(f"there is no {CODE}")
    module_name = f"jarvis_plugin_{name}{module_suffix}"
    spec = importlib.util.spec_from_file_location(module_name, code)
    if spec is None or spec.loader is None:
        raise PluginError(f"{CODE} could not be opened")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as error:  # noqa: BLE001 - any error in the plugin's own code
        sys.modules.pop(module_name, None)
        raise PluginError(f"{CODE} failed while loading: {type(error).__name__}: {error}") from error

    run = getattr(module, "run", None)
    if run is None:
        raise PluginError(f"{CODE} has no `run` function")
    if not inspect.iscoroutinefunction(run):
        raise PluginError("`run` must be defined with `async def`")
    if len(inspect.signature(run).parameters) != 2:
        raise PluginError("`run` must take exactly two arguments: `async def run(jarvis, request)`")

    return Plugin(name, description.strip(), version, triggers, run, folder)


def fingerprint(plugins_dir: Path) -> tuple:
    """Changes whenever a plugin file is added, removed or saved."""
    if not plugins_dir.is_dir():
        return ()
    entries = []
    for path in sorted(plugins_dir.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix in (".py", ".toml"):
            stat = path.stat()
            entries.append((str(path.relative_to(plugins_dir)), stat.st_mtime_ns, stat.st_size))
    return tuple(entries)


def discover(plugins_dir: Path, module_suffix: str = "") -> tuple[list[Plugin], list[Problem]]:
    """Load every plugin folder in `plugins_dir`. Folders starting with "_" or "." are skipped."""
    plugins: list[Plugin] = []
    problems: list[Problem] = []
    if not plugins_dir.is_dir():
        return plugins, problems
    seen_triggers: dict[str, str] = {}
    for folder in sorted(p for p in plugins_dir.iterdir() if p.is_dir()):
        if folder.name.startswith(("_", ".")):
            continue
        try:
            plugin = load_plugin(folder, module_suffix)
            if plugin is None:
                continue
            for trigger in plugin.triggers:
                key = " ".join(trigger.lower().split())
                if key in seen_triggers:
                    raise PluginError(f"the trigger {trigger!r} is already used by the plugin {seen_triggers[key]!r}")
            for trigger in plugin.triggers:
                seen_triggers[" ".join(trigger.lower().split())] = plugin.name
            plugins.append(plugin)
        except PluginError as error:
            problems.append(Problem(folder.name, str(error)))
    return plugins, problems
