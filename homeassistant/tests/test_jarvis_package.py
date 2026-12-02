"""Checks packages/hub_jarvis.yaml against what Jarvis Core's test plugins expect.

The test plugins name an entity, an event and a media file. If the package or
the media folder drifts from those names, the plugins fail on the hub with
nothing to say why, so the names are compared here.

    .\\.venv\\Scripts\\python.exe -m pytest homeassistant
"""

from __future__ import annotations

import tomllib
import wave
from pathlib import Path

import yaml

HOMEASSISTANT = Path(__file__).parent.parent
PACKAGE = HOMEASSISTANT / "packages" / "hub_jarvis.yaml"
MEDIA = HOMEASSISTANT / "media"
PLUGINS = HOMEASSISTANT.parent / "jarvis-core" / "plugins"


def package() -> dict:
    return yaml.safe_load(PACKAGE.read_text(encoding="utf-8"))


def manifest(plugin: str) -> dict:
    with (PLUGINS / plugin / "plugin.toml").open("rb") as file:
        return tomllib.load(file)


def test_the_test_switch_the_plugin_uses_is_defined():
    entities = manifest("demo_home")["home"]["entities"]
    assert entities == ["input_boolean.jarvis_test_switch"]
    assert "jarvis_test_switch" in package()["input_boolean"]


def test_the_script_fires_the_event_the_plugin_listens_for():
    listens = manifest("demo_events")["home"]["listen"]
    fired = [step["event"] for step in package()["script"]["jarvis_fire_test_event"]["sequence"]]
    assert fired == ["jarvis_test_event"] and fired[0] in listens


def test_the_alarm_event_the_plugin_counts_is_the_one_the_alarm_package_fires():
    alarms = (HOMEASSISTANT / "packages" / "hub_alarms.yaml").read_text(encoding="utf-8")
    assert "hub_alarm_started" in manifest("demo_events")["home"]["listen"]
    assert "event: hub_alarm_started" in alarms


def test_the_tune_the_plugin_plays_is_in_the_media_folder_and_is_a_short_wav():
    code = (PLUGINS / "demo_sound" / "plugin.py").read_text(encoding="utf-8")
    assert "media-source://media_source/local/jarvis_test_tune.wav" in code
    with wave.open(str(MEDIA / "jarvis_test_tune.wav"), "rb") as tune:
        seconds = tune.getnframes() / tune.getframerate()
        assert tune.getnchannels() == 1 and tune.getsampwidth() == 2
        assert 2.0 < seconds < 6.0
