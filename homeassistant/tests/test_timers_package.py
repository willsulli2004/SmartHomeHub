"""Checks packages/hub_timers.yaml: the timer list sensor and the hub/timer/state message.

Both are built by Home Assistant templates. As in test_robot_package.py, they are
rendered here with plain Jinja2 and stand-ins for the Home Assistant functions
they use. The satellite's side of the event is checked against the same JSON
shape that firmware/satellite/includes/hub_timers.h writes.

    .\\.venv\\Scripts\\python.exe -m pytest homeassistant
"""

from __future__ import annotations

import ast
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml
from jinja2.sandbox import SandboxedEnvironment

ROOT = Path(__file__).parent.parent.parent
PACKAGE = ROOT / "homeassistant" / "packages" / "hub_timers.yaml"
VOICE = ROOT / "firmware" / "satellite" / "packages" / "voice.yaml"
HELPER = ROOT / "firmware" / "satellite" / "includes" / "hub_timers.h"

# The fake "now": the report arrives a little after the whole second.
NOW = datetime(2026, 12, 12, 15, 0, 42, 300000)
ARRIVED = round(NOW.timestamp())


def _load() -> dict[str, Any]:
    return yaml.safe_load(PACKAGE.read_text("utf-8"))


def _to_int(value: Any, default: Any = 0) -> Any:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _env() -> SandboxedEnvironment:
    env = SandboxedEnvironment()
    env.filters.update(
        int=_to_int,
        from_json=json.loads,
        to_json=json.dumps,
        round=lambda value, precision=0: round(value, precision),
    )
    env.globals.update(now=lambda: NOW, utcnow=lambda: datetime(2026, 12, 12, 23, 0, 42))
    return env


def _satellite_json(*timers: dict[str, Any]) -> str:
    """What the satellite puts in the event: the shape hub_timers.h writes."""
    return json.dumps(list(timers), separators=(",", ":"))


def _sensor(timers_json: str) -> tuple[str, list[dict[str, Any]]]:
    """Render the sensor's state and its "timers" attribute for one event."""
    (block,) = _load()["template"]
    (sensor,) = block["sensor"]
    trigger = SimpleNamespace(event=SimpleNamespace(data=SimpleNamespace(timers=timers_json)))
    env = _env()
    state = env.from_string(sensor["state"]).render(trigger=trigger)
    rendered = env.from_string(sensor["attributes"]["timers"]).render(trigger=trigger)
    # Home Assistant turns a rendered list back into a real list the same way.
    return state.strip(), ast.literal_eval(rendered.strip())


def _message(timers: list[dict[str, Any]] | None, satellite_ringing: bool, alarm: bool) -> dict[str, Any]:
    """Render the hub/timer/state payload for the given home state."""
    states = {
        "binary_sensor.satellite_hub_ringing": "on" if satellite_ringing else "off",
        "input_boolean.hub_alarm_ringing": "on" if alarm else "off",
    }
    env = _env()
    env.globals.update(
        state_attr=lambda entity, name: timers if (entity, name) == ("sensor.hub_timers", "timers") else None,
        is_state=lambda entity, state: states[entity] == state,
    )
    (automation,) = _load()["automation"]
    publish = automation["action"][-1]
    assert publish["action"] == "mqtt.publish"
    assert publish["data"]["topic"] == "hub/timer/state"
    assert publish["data"]["retain"] is True and publish["data"]["qos"] == 1
    return json.loads(env.from_string(publish["data"]["payload"]).render())


PIZZA = {"id": "01ABC", "name": "pizza", "seconds_left": 540, "total_seconds": 600, "active": True}
PAUSED = {"id": "01DEF", "name": "", "seconds_left": 240, "total_seconds": 300, "active": False}


def test_no_timers() -> None:
    assert _sensor("[]") == ("0", [])


def test_a_running_timer_is_stored_with_the_moment_it_ends() -> None:
    state, timers = _sensor(_satellite_json(PIZZA))
    assert state == "1"
    assert timers == [{"id": "01ABC", "name": "pizza", "state": "running", "ends_epoch": ARRIVED + 540}]


def test_a_paused_timer_keeps_its_seconds_left() -> None:
    state, timers = _sensor(_satellite_json(PIZZA, PAUSED))
    assert state == "2"
    assert timers[1] == {"id": "01DEF", "name": "", "state": "paused", "seconds_left": 240}


def test_a_name_with_quotes_survives() -> None:
    odd = dict(PIZZA, name='mum\'s "special" pie')
    _, timers = _sensor(_satellite_json(odd))
    assert timers[0]["name"] == 'mum\'s "special" pie'


def test_message_with_timers_and_no_ringing() -> None:
    _, timers = _sensor(_satellite_json(PIZZA, PAUSED))
    assert _message(timers, satellite_ringing=False, alarm=False) == {
        "timers": timers,
        "ringing": False,
        "ts": "2026-12-12T23:00:42Z",
    }


def test_message_before_the_first_report_has_an_empty_list() -> None:
    assert _message(None, satellite_ringing=False, alarm=False)["timers"] == []


def test_ringing_means_the_satellite_rings_and_it_is_not_an_alarm() -> None:
    assert _message([], satellite_ringing=True, alarm=False)["ringing"] is True
    assert _message([], satellite_ringing=True, alarm=True)["ringing"] is False
    assert _message([], satellite_ringing=False, alarm=True)["ringing"] is False


def test_automation_publishes_on_every_change_and_waits_after_a_ringing_change() -> None:
    (automation,) = _load()["automation"]
    watched: set[str] = set()
    for trigger in automation["trigger"]:
        entities = trigger.get("entity_id", [])
        watched.update([entities] if isinstance(entities, str) else entities)
    assert watched == {
        "sensor.hub_timers",
        "binary_sensor.satellite_hub_ringing",
        "input_boolean.hub_alarm_ringing",
    }
    assert any(t.get("trigger") == "homeassistant" and t.get("event") == "start" for t in automation["trigger"])
    wait = automation["action"][0]
    assert wait["if"][0] == {"condition": "trigger", "id": "ringing"} and "delay" in wait["then"][0]
    assert automation["mode"] == "queued"


def test_package_and_firmware_agree_on_the_event() -> None:
    (block,) = _load()["template"]
    (trigger,) = block["trigger"]
    event = trigger["event_type"]
    assert event == "esphome.hub_timers_changed"
    voice = VOICE.read_text("utf-8")
    assert f"event: {event}" in voice
    for hook in ("on_timer_started", "on_timer_updated", "on_timer_cancelled", "on_timer_finished"):
        assert f"  {hook}:" in voice
    # The ring must still happen when a timer finishes.
    assert "- script.execute: timer_ring" in voice.split("on_timer_finished:")[1]


def test_the_firmware_helper_writes_the_fields_the_package_reads() -> None:
    helper = HELPER.read_text("utf-8")
    for field in ("id", "name", "seconds_left", "total_seconds", "active"):
        assert f'\\"{field}\\"' in helper
