"""Finds plugins on disk and checks they are fit to load.

A plugin is a folder holding `plugin.toml` (what it is, what starts it and what
it may touch in the home) and `plugin.py` (what it does). A plugin that fails
any check here is left out and the reason recorded; the others load normally.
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

from .sdk import Permissions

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


Entry = Callable[[Any, Any], Awaitable[None]]

# The shortest a repeating schedule may be. Anything quicker is a loop, not a schedule.
MIN_EVERY_SECONDS = 30.0
_EVERY_UNITS = {"s": 1.0, "m": 60.0, "h": 3600.0}


@dataclass(frozen=True)
class Schedule:
    """When a plugin's on_schedule runs: daily at a time, or every so often."""

    name: str
    at: tuple[int, int] | None = None  # (hour, minute), local time
    every: float | None = None         # seconds


@dataclass(frozen=True)
class Plugin:
    name: str
    description: str
    version: str
    triggers: tuple[str, ...]
    folder: Path
    run: Entry | None = None          # started by a trigger phrase
    on_event: Entry | None = None     # started by an event listed under [home] listen
    on_schedule: Entry | None = None  # started by a [[schedule]]
    permissions: Permissions = Permissions()
    schedules: tuple[Schedule, ...] = ()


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


def check_home(home: Any) -> Permissions:
    """The [home] table: what the plugin may read, call, fire and listen for."""
    if home is None:
        return Permissions()
    if not isinstance(home, dict):
        raise PluginError("`[home]` must be a table")
    unknown = set(home) - {"entities", "call", "fire", "listen"}
    if unknown:
        raise PluginError(f"`[home]` has an unknown key: {sorted(unknown)[0]!r}")
    lists: dict[str, tuple[str, ...]] = {}
    for key in ("entities", "call", "fire", "listen"):
        value = home.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
            raise PluginError(f"`[home] {key}` must be a list of names")
        lists[key] = tuple(item.strip() for item in value)
    for service in lists["call"]:
        if "." not in service:
            raise PluginError(f"`[home] call` entries are written 'domain.service'; {service!r} is not")
    for entity in lists["entities"]:
        if "." not in entity:
            raise PluginError(f"`[home] entities` entries are written 'domain.name'; {entity!r} is not")
    for event in lists["listen"]:
        if any(char in event for char in "*?[]"):
            raise PluginError(f"`[home] listen` needs exact event names; {event!r} has a wildcard")
    return Permissions(**lists)


def check_schedules(schedules: Any) -> tuple[Schedule, ...]:
    """The [[schedule]] tables."""
    if schedules is None:
        return ()
    if not isinstance(schedules, list) or not all(isinstance(item, dict) for item in schedules):
        raise PluginError("schedules are written as `[[schedule]]` tables")
    found: list[Schedule] = []
    for item in schedules:
        name = item.get("name")
        if not isinstance(name, str) or not NAME_PATTERN.match(name):
            raise PluginError("each `[[schedule]]` needs a `name` of lower-case letters, digits and underscores")
        if any(existing.name == name for existing in found):
            raise PluginError(f"two schedules are both named {name!r}")
        at, every = item.get("at"), item.get("every")
        if (at is None) == (every is None):
            raise PluginError(f"the schedule {name!r} needs exactly one of `at` or `every`")
        if at is not None:
            match = re.fullmatch(r"(\d{1,2}):(\d{2})", at) if isinstance(at, str) else None
            if match is None or int(match[1]) > 23 or int(match[2]) > 59:
                raise PluginError(f"the schedule {name!r}: `at` is a 24-hour time like \"07:30\"")
            found.append(Schedule(name=name, at=(int(match[1]), int(match[2]))))
        else:
            match = re.fullmatch(r"(\d+)\s*([smh])", every) if isinstance(every, str) else None
            if match is None:
                raise PluginError(f"the schedule {name!r}: `every` is a number and a unit, like \"90s\", \"15m\" or \"2h\"")
            seconds = int(match[1]) * _EVERY_UNITS[match[2]]
            if seconds < MIN_EVERY_SECONDS:
                raise PluginError(f"the schedule {name!r}: `every` must be at least 30 seconds")
            found.append(Schedule(name=name, every=seconds))
    return tuple(found)


def check_entry(module: Any, name: str) -> Entry | None:
    """A plugin function, checked: None if the plugin does not define it."""
    function = getattr(module, name, None)
    if function is None:
        return None
    if not inspect.iscoroutinefunction(function):
        raise PluginError(f"`{name}` must be defined with `async def`")
    if len(inspect.signature(function).parameters) != 2:
        second = {"run": "request", "on_event": "event", "on_schedule": "job"}[name]
        raise PluginError(f"`{name}` must take exactly two arguments: `async def {name}(jarvis, {second})`")
    return function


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
    triggers = check_triggers(name, manifest["triggers"]) if "triggers" in manifest else ()
    permissions = check_home(manifest.get("home"))
    schedules = check_schedules(manifest.get("schedule"))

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

    run = check_entry(module, "run")
    on_event = check_entry(module, "on_event")
    on_schedule = check_entry(module, "on_schedule")

    # Each way of starting needs both halves: the manifest entry and the function.
    if run is None and on_event is None and on_schedule is None:
        raise PluginError(f"{CODE} has no `run`, `on_event` or `on_schedule` function")
    if triggers and run is None:
        raise PluginError(f"plugin.toml has `triggers` but {CODE} has no `run` function")
    if run is not None and not triggers:
        raise PluginError(f"{CODE} has a `run` function but plugin.toml has no `triggers` to start it")
    if permissions.listen and on_event is None:
        raise PluginError(f"plugin.toml listens for events but {CODE} has no `on_event` function")
    if on_event is not None and not permissions.listen:
        raise PluginError(f"{CODE} has `on_event` but plugin.toml lists no events under `[home] listen`")
    if schedules and on_schedule is None:
        raise PluginError(f"plugin.toml has a schedule but {CODE} has no `on_schedule` function")
    if on_schedule is not None and not schedules:
        raise PluginError(f"{CODE} has `on_schedule` but plugin.toml has no `[[schedule]]`")

    return Plugin(
        name=name,
        description=description.strip(),
        version=version,
        triggers=triggers,
        folder=folder,
        run=run,
        on_event=on_event,
        on_schedule=on_schedule,
        permissions=permissions,
        schedules=schedules,
    )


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
