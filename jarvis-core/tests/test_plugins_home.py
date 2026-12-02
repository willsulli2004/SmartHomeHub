"""Plugins and the home: permissions, sound, speaking unasked, events and schedules."""

from __future__ import annotations

import asyncio
import json
import textwrap
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fakes import RecordingAgent

from jarvis_core.models import Request
from jarvis_core.plugin_loader import discover
from jarvis_core.plugin_manager import MARKER_PREFIX, SORRY_FAILED, STOPPED, PluginManager
from jarvis_core.router import Router
from jarvis_core.sessions import SessionStore
from jarvis_core.testing import FakeHome, PluginTester

HUB = "assist_satellite.kitchen"
OTHER_HUB = "assist_satellite.bedroom"


def write_plugin(root: Path, name: str, code: str, manifest_extra: str = "", *, triggers=True) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    manifest = f'name = "{name}"\ndescription = "A test plugin."\n'
    if triggers:
        manifest += f'triggers = ["start {name.replace("_", " ")} now"]\n'
    (folder / "plugin.toml").write_text(manifest + textwrap.dedent(manifest_extra), encoding="utf-8")
    (folder / "plugin.py").write_text(textwrap.dedent(code), encoding="utf-8")
    return folder


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Hub:
    """A router, a plugin manager and a stand-in home on one event loop."""

    def __init__(self, plugins_dir: Path, data_dir: Path, *, home: FakeHome | None | str = "fake", **options) -> None:
        self.loop = asyncio.new_event_loop()
        self.home = FakeHome({HUB: "idle", OTHER_HUB: "idle"}) if home == "fake" else home
        self.clock = options.setdefault("clock", Clock())
        self.slept: list[float] = []

        async def sleep(seconds: float) -> None:
            self.slept.append(seconds)
            await asyncio.sleep(0)

        options.setdefault("satellite", HUB)
        self.manager = PluginManager(plugins_dir, data_dir, home=self.home, sleep=sleep, **options)
        if self.home is not None:
            self.home.on_event = self.manager.dispatch_event
        self.router = Router([self.manager], RecordingAgent(), SessionStore(clock=self.clock))

    def say(self, text: str, conversation: str = "c", *, satellite: str | None = HUB, marker: str | None = None):
        if marker is None and self.home is not None and self.home.pending_marker is not None:
            marker, self.home.pending_marker = self.home.pending_marker, None
        request = Request(text=text, conversation_id=conversation, satellite_id=satellite, extra_system_prompt=marker)
        reply = self.loop.run_until_complete(self.router.first(request))
        self.settle()
        return reply

    def settle(self) -> None:
        self.loop.run_until_complete(self.manager.settle())

    def event(self, event_type: str, data: dict | None = None) -> None:
        self.loop.run_until_complete(self.manager.dispatch_event(event_type, data or {}))
        self.settle()

    def tick(self, now: datetime) -> None:
        self.loop.run_until_complete(self.manager.tick(now))
        self.settle()

    def close(self) -> None:
        self.loop.run_until_complete(self.manager.close())
        self.loop.close()


@pytest.fixture
def plugins(tmp_path) -> Path:
    (tmp_path / "plugins").mkdir()
    return tmp_path / "plugins"


@pytest.fixture
def make(tmp_path):
    made: list[Hub] = []

    def _make(**options) -> Hub:
        hub = Hub(tmp_path / "plugins", tmp_path / "data", **options)
        made.append(hub)
        return hub

    yield _make
    for hub in made:
        hub.close()


# ---- what a plugin may touch --------------------------------------------------------

SWITCHER = """
    from jarvis_core.sdk import NotAllowed

    async def run(jarvis, request):
        results = []
        for attempt in (
            lambda: jarvis.home.call("switch.turn_on", "switch.fan"),
            lambda: jarvis.home.call("switch.turn_on", "switch.heater"),
            lambda: jarvis.home.call("lock.unlock", "switch.fan"),
            lambda: jarvis.home.call("switch.turn_on", ["switch.fan", "switch.heater"]),
            lambda: jarvis.home.state("switch.fan"),
            lambda: jarvis.home.state("sensor.secret"),
            lambda: jarvis.home.fire("allowed_event", {"n": 1}),
            lambda: jarvis.home.fire("other_event"),
        ):
            try:
                await attempt()
                results.append("ok")
            except NotAllowed:
                results.append("no")
        await jarvis.say(" ".join(results))
"""


def test_only_what_the_manifest_lists_is_allowed(plugins, make):
    write_plugin(plugins, "switcher", SWITCHER, """
        [home]
        entities = ["switch.fan"]
        call = ["switch.turn_on"]
        fire = ["allowed_event"]
    """)
    hub = make()
    assert hub.say("start switcher now").speech == "ok no no no ok no ok no"
    assert hub.home.calls == [("switch.turn_on", {"entity_id": "switch.fan"})]
    assert hub.home.fired == [("allowed_event", {"n": 1})]


def test_patterns_in_the_manifest(plugins, make):
    write_plugin(plugins, "lights", """
        async def run(jarvis, request):
            await jarvis.home.call("light.turn_on", ["light.desk", "light.shelf"], brightness_pct=40)
            await jarvis.home.call("light.turn_off", "light.desk")
            await jarvis.say("on" if await jarvis.home.is_on("light.shelf") else "off")
    """, """
        [home]
        entities = ["light.*"]
        call = ["light.turn_*"]
    """)
    hub = make()
    hub.home.states.update(FakeHome({"light.desk": "off", "light.shelf": "off"}).states)
    assert hub.say("start lights now").speech == "on"
    assert hub.home.calls == [
        ("light.turn_on", {"brightness_pct": 40, "entity_id": ["light.desk", "light.shelf"]}),
        ("light.turn_off", {"entity_id": "light.desk"}),
    ]
    assert hub.home.states["light.desk"].state == "off"


def test_a_plugin_with_no_home_table_can_touch_nothing(plugins, make):
    write_plugin(plugins, "nosy", """
        async def run(jarvis, request):
            await jarvis.home.state("light.desk")
    """)
    hub = make()
    reply = hub.say("start nosy now")
    assert reply.speech == SORRY_FAILED  # NotAllowed, uncaught
    assert hub.home.calls == []


def test_state_gives_attributes_and_none_for_a_missing_entity(plugins, make):
    write_plugin(plugins, "reader", """
        async def run(jarvis, request):
            temp = await jarvis.home.state("sensor.temp")
            gone = await jarvis.home.state("sensor.gone")
            await jarvis.say(f"{temp.state} {temp.attributes['unit']} {temp.is_on} {gone}")
    """, """
        [home]
        entities = ["sensor.*"]
    """)
    hub = make()
    hub.home.states.update(FakeHome({"sensor.temp": ("21.5", {"unit": "C"})}).states)
    assert hub.say("start reader now").speech == "21.5 C False None"


def test_without_a_link_to_the_home_a_plugin_gets_a_home_error(plugins, make):
    write_plugin(plugins, "reader", """
        from jarvis_core.sdk import HomeError

        async def run(jarvis, request):
            try:
                await jarvis.home.state("sensor.temp")
            except HomeError:
                await jarvis.say("no home")
    """, """
        [home]
        entities = ["sensor.temp"]
    """)
    assert make(home=None).say("start reader now").speech == "no home"


def test_a_badly_written_service_name_is_a_plain_error(plugins, make):
    write_plugin(plugins, "sloppy", """
        async def run(jarvis, request):
            await jarvis.home.call("turn_on", "light.desk")
    """)
    assert make().say("start sloppy now").speech == SORRY_FAILED


# ---- sound, and speaking unasked ----------------------------------------------------------

def test_say_play_ask_in_that_order(plugins, make):
    write_plugin(plugins, "jukebox", """
        async def run(jarvis, request):
            await jarvis.say("Listen.")
            await jarvis.play("clip-one")
            await jarvis.say("And another.")
            await jarvis.play("clip-two")
            answer = await jarvis.ask("Which was better?")
            await jarvis.say(f"You said {answer}.")
    """)
    hub = make()
    first = hub.say("start jukebox now")
    # The reply to the request is what was said before the first clip; the microphone is not left open.
    assert (first.speech, first.continue_conversation) == ("Listen.", False)
    # Everything after comes out of the hub by itself, in order, with no chime mid-flow.
    assert hub.home.heard == [("play", "clip-one"), ("say", "And another."), ("play", "clip-two"),
                              ("say", "Which was better?")]  # fmt: skip
    assert hub.home.pending_marker.startswith(MARKER_PREFIX)
    last = hub.say("the second", "a-new-conversation-id")
    assert (last.speech, last.continue_conversation) == ("You said the second.", False)
    assert last.handled_by == "plugin:jukebox"


def test_the_plugin_waits_for_the_hub_to_finish_the_reply_before_playing(plugins, make):
    write_plugin(plugins, "jukebox", """
        async def run(jarvis, request):
            await jarvis.say("Listen.")
            await jarvis.play("clip")
    """)
    hub = make()
    # The first look is the check made before leaving the conversation; the rest are the wait.
    speaking = iter(["listening", "processing", "responding", "responding", "idle"])
    original = hub.home.state

    async def state(entity_id):
        found = await original(entity_id)
        return type(found)(entity_id, next(speaking, "idle")) if entity_id == HUB else found

    hub.home.state = state
    hub.say("start jukebox now")
    assert hub.home.played == ["clip"]
    assert hub.slept == [1.0, 0.4, 0.4, 0.4]  # it looked four times and played only once the hub was idle


def test_it_speaks_through_the_hub_that_was_spoken_to(plugins, make):
    write_plugin(plugins, "jukebox", "async def run(jarvis, request):\n    await jarvis.play('clip')\n")
    hub = make()
    hub.say("start jukebox now", satellite=OTHER_HUB)
    assert hub.home.heard == [("play", "clip")]
    # Checked through the recorded call's target rather than the summary.
    hub2 = make()
    seen = []
    original = hub2.home.call

    async def call(domain, service, data, *, timeout=30.0):
        seen.append((service, data["entity_id"], timeout))
        await original(domain, service, data, timeout=timeout)

    hub2.home.call = call
    hub2.say("start jukebox now", satellite=OTHER_HUB)
    assert seen == [("announce", OTHER_HUB, 330.0)]


def test_wait_then_speak_gets_a_chime_and_no_microphone(plugins, make):
    write_plugin(plugins, "reminder", """
        async def run(jarvis, request):
            await jarvis.say("I will remind you.")
            await jarvis.wait(90)
            await jarvis.say("This is your reminder.")
    """)
    hub = make()
    reply = hub.say("start reminder now")
    assert (reply.speech, reply.continue_conversation) == ("I will remind you.", False)
    assert 90 in hub.slept
    assert hub.home.heard == [("chime", ""), ("say", "This is your reminder.")]
    assert hub.home.pending_marker is None
    assert hub.say("turn on the lights") is None  # the conversation was over long ago


def test_a_wait_is_capped_at_an_hour(plugins, make):
    write_plugin(plugins, "sleeper", "async def run(jarvis, request):\n    await jarvis.wait(999999)\n")
    hub = make()
    hub.say("start sleeper now")
    assert max(hub.slept) == 3600.0


def test_silent_before_leaving_the_conversation_still_gets_a_reply(plugins, make):
    write_plugin(plugins, "jukebox", "async def run(jarvis, request):\n    await jarvis.play('clip')\n")
    assert make().say("start jukebox now").speech == "Okay."


def test_an_answer_with_the_wrong_marker_does_not_reach_the_plugin(plugins, make):
    write_plugin(plugins, "asker", """
        async def run(jarvis, request):
            await jarvis.wait(1)
            await jarvis.say(await jarvis.ask("Well?"))
    """)
    hub = make()
    hub.say("start asker now")
    real, hub.home.pending_marker = hub.home.pending_marker, None
    assert hub.say("hello", "x", marker=MARKER_PREFIX + "not-the-one") is None
    assert hub.say("hello", "y") is None  # no marker at all: an ordinary request
    assert hub.say("the answer", "z", marker=real).speech == "the answer"


def test_stop_as_the_answer_to_a_question_the_hub_asked(plugins, make):
    write_plugin(plugins, "asker", """
        async def run(jarvis, request):
            await jarvis.wait(1)
            await jarvis.ask("Well?")
            await jarvis.say("never said")
    """)
    hub = make()
    hub.say("start asker now")
    assert hub.say("stop", "new").speech == STOPPED


def test_a_question_the_hub_asked_and_nobody_answered_is_dropped(plugins, make):
    write_plugin(plugins, "asker", """
        async def run(jarvis, request):
            await jarvis.wait(1)
            await jarvis.ask("Well?")
    """)
    hub = make(ttl_seconds=300)
    hub.say("start asker now")
    marker = hub.home.pending_marker
    hub.home.pending_marker = None
    hub.clock.now += 301
    assert hub.say("turn on the lights") is None       # any request tidies up
    assert hub.say("too late", "late", marker=marker) is None


def test_a_plugin_that_fails_while_on_its_own_apologises_through_the_hub(plugins, make):
    write_plugin(plugins, "flaky", """
        async def run(jarvis, request):
            await jarvis.say("Starting.")
            await jarvis.wait(1)
            raise ValueError("boom")
    """)
    hub = make()
    assert hub.say("start flaky now").speech == "Starting."
    assert hub.home.spoken == [SORRY_FAILED]
    assert hub.say("start flaky now").speech == "Starting."  # and it still works afterwards


def test_a_home_that_is_down_is_found_out_before_leaving_the_conversation(plugins, make):
    """So the plugin can still say so: its apology is part of the reply, not lost."""
    write_plugin(plugins, "jukebox", """
        from jarvis_core.sdk import HomeError

        async def run(jarvis, request):
            await jarvis.say("Listen.")
            try:
                await jarvis.play("clip")
            except HomeError:
                await jarvis.say("I cannot play it.")
                return
            await jarvis.say("never said")
    """)
    hub = make()
    hub.home.unreachable = True
    reply = hub.say("start jukebox now")
    assert (reply.speech, reply.continue_conversation) == ("Listen. I cannot play it.", False)
    assert hub.home.heard == [] and hub.manager.failures == 0


def test_a_question_nobody_answers_ends_the_plugin_and_runs_its_finally(plugins, make):
    write_plugin(plugins, "tidy", """
        async def run(jarvis, request):
            await jarvis.home.call("light.turn_off", "light.lamp")
            try:
                await jarvis.ask("Ready?")
            finally:
                await jarvis.home.call("light.turn_on", "light.lamp")
    """, """
        [home]
        entities = ["light.lamp"]
        call = ["light.turn_*"]
    """)
    hub = make(ttl_seconds=300)
    hub.home.states.update(FakeHome({"light.lamp": "on"}).states)
    hub.say("start tidy now")
    assert hub.home.states["light.lamp"].state == "off"
    hub.clock.now += 301
    hub.tick(datetime(2026, 12, 1, 9, 0))      # the scheduler's clock tidies up; no request is needed
    assert hub.home.states["light.lamp"].state == "on"
    assert hub.say("yes") is None


def test_a_schedule_does_not_start_again_while_its_last_run_is_still_waiting(plugins, make):
    write_plugin(plugins, "asker", """
        async def on_schedule(jarvis, job):
            jarvis.store["starts"] = jarvis.store.get("starts", 0) + 1
            await jarvis.ask("Still there?")
    """, '[[schedule]]\nname = "often"\nevery = "30s"\n', triggers=False)
    hub = make()
    start = datetime(2026, 12, 1, 9, 0)
    hub.tick(start)
    hub.tick(start + timedelta(seconds=30))
    hub.tick(start + timedelta(seconds=60))
    hub.tick(start + timedelta(seconds=90))
    assert hub.manager._store("asker") == {"starts": 1}
    assert hub.home.spoken == ["Still there?"]


def test_the_plugins_clock_is_the_one_it_is_given(plugins, make):
    write_plugin(plugins, "clock", "async def run(jarvis, request):\n    await jarvis.say(jarvis.now().strftime('%H:%M %d'))\n")
    hub = make(now=lambda: datetime(2026, 12, 24, 7, 5))
    assert hub.say("start clock now").speech == "07:05 24"


def test_a_call_on_an_entity_that_does_not_exist_changes_nothing_in_the_stand_in(plugins, make):
    write_plugin(plugins, "lights", """
        async def run(jarvis, request):
            await jarvis.home.call("light.turn_on", "light.ghost")
            await jarvis.say(str(await jarvis.home.state("light.ghost")))
    """, '[home]\nentities = ["light.ghost"]\ncall = ["light.turn_on"]\n')
    hub = make()
    assert hub.say("start lights now").speech == "None"
    assert hub.home.calls == [("light.turn_on", {"entity_id": "light.ghost"})]


def test_no_hub_to_speak_through_is_a_home_error(plugins, make):
    write_plugin(plugins, "jukebox", """
        from jarvis_core.sdk import HomeError

        async def run(jarvis, request):
            try:
                await jarvis.play("clip")
            except HomeError:
                await jarvis.say("no hub")
    """)
    assert make(satellite=None).say("start jukebox now", satellite=None).speech == "no hub"
    assert make(home=None).say("start jukebox now").speech == "no hub"


def test_the_twenty_second_limit_does_not_apply_once_on_its_own(plugins, make):
    write_plugin(plugins, "patient", """
        import asyncio

        async def run(jarvis, request):
            await jarvis.say("Wait for it.")
            await jarvis.wait(1)
            await asyncio.sleep(0.5)
            await jarvis.say("Done.")
    """)
    hub = make(turn_seconds=0.1)
    assert hub.say("start patient now").speech == "Wait for it."
    hub.loop.run_until_complete(asyncio.sleep(0.7))
    hub.settle()
    assert hub.home.spoken == ["Done."]


# ---- events ------------------------------------------------------------------------------------

LISTENER = """
    async def on_event(jarvis, event):
        jarvis.store.setdefault("seen", []).append([event.type, event.data])
        if event.data.get("speak"):
            await jarvis.say(f"Heard {event.type}.")
"""


def test_an_event_starts_on_event_in_plugins_that_listen_for_it(plugins, make, tmp_path):
    write_plugin(plugins, "listener", LISTENER, '[home]\nlisten = ["door_opened", "hub_alarm_started"]\n', triggers=False)
    write_plugin(plugins, "other", LISTENER, '[home]\nlisten = ["something_else"]\n', triggers=False)
    hub = make()
    assert hub.manager.event_types == {"door_opened", "hub_alarm_started", "something_else"}
    hub.event("door_opened", {"door": "front", "speak": True})
    hub.event("hub_alarm_started", {"alarm_id": "a1"})
    hub.event("nobody_listens")
    assert hub.home.heard == [("chime", ""), ("say", "Heard door_opened.")]
    saved = json.loads((tmp_path / "data" / "listener.json").read_text(encoding="utf-8"))
    assert saved == {"seen": [["door_opened", {"door": "front", "speak": True}], ["hub_alarm_started", {"alarm_id": "a1"}]]}
    assert not (tmp_path / "data" / "other.json").exists()


def test_an_event_can_lead_to_a_question_and_its_answer(plugins, make):
    write_plugin(plugins, "greeter", """
        async def on_event(jarvis, event):
            if await jarvis.ask_yes_no("Welcome home. Lights on?"):
                await jarvis.home.call("light.turn_on", "light.hall")
                await jarvis.say("Done.")
    """, """
        [home]
        entities = ["light.hall"]
        call = ["light.turn_on"]
        listen = ["arrived_home"]
    """, triggers=False)
    hub = make()
    hub.home.states.update(FakeHome({"light.hall": "off"}).states)
    hub.event("arrived_home")
    assert hub.home.heard == [("chime", ""), ("say", "Welcome home. Lights on?")]
    reply = hub.say("yes please", "fresh")
    assert reply.speech == "Done." and hub.home.states["light.hall"].state == "on"


def test_a_plugin_that_fires_an_event_it_listens_for_hears_it(plugins, make):
    write_plugin(plugins, "echoer", """
        async def run(jarvis, request):
            await jarvis.home.fire("ping", {"n": 1})
            await jarvis.say("Sent.")

        async def on_event(jarvis, event):
            jarvis.store["got"] = event.data["n"]
    """, '[home]\nfire = ["ping"]\nlisten = ["ping"]\n')
    hub = make()
    assert hub.say("start echoer now").speech == "Sent."
    assert hub.manager._store("echoer") == {"got": 1}


# ---- schedules ------------------------------------------------------------------------------------

COUNTER = """
    async def on_schedule(jarvis, job):
        jarvis.store[job.name] = jarvis.store.get(job.name, 0) + 1
"""
DAY = datetime(2026, 12, 1, 6, 0, 0)


def runs(hub, name="counter") -> dict:
    return dict(hub.manager._store(name))


def test_every_waits_one_whole_interval_then_repeats(plugins, make):
    write_plugin(plugins, "counter", COUNTER, '[[schedule]]\nname = "often"\nevery = "90s"\n', triggers=False)
    hub = make()
    for seconds, expected in [(0, 0), (89, 0), (90, 1), (100, 1), (179, 1), (181, 2)]:
        hub.tick(DAY + timedelta(seconds=seconds))
        assert runs(hub).get("often", 0) == expected, seconds


def test_at_runs_once_a_day_at_its_time(plugins, make):
    write_plugin(plugins, "counter", COUNTER, '[[schedule]]\nname = "morning"\nat = "07:30"\n', triggers=False)
    hub = make()
    for moment, expected in [
        (DAY, 0),                                     # 06:00, the service starts
        (DAY.replace(hour=7, minute=29), 0),
        (DAY.replace(hour=7, minute=30), 1),
        (DAY.replace(hour=7, minute=31), 1),          # not again the same day
        (DAY.replace(hour=23), 1),
        (DAY + timedelta(days=1), 1),                 # 06:00 next day
        (DAY + timedelta(days=1, hours=1, minutes=45), 2),
    ]:
        hub.tick(moment)
        assert runs(hub).get("morning", 0) == expected, moment


def test_a_time_already_past_when_the_service_starts_is_skipped_that_day(plugins, make):
    write_plugin(plugins, "counter", COUNTER, '[[schedule]]\nname = "morning"\nat = "07:30"\n', triggers=False)
    hub = make()
    hub.tick(DAY.replace(hour=9))
    hub.tick(DAY.replace(hour=10))
    assert runs(hub) == {}
    hub.tick(DAY.replace(hour=7, minute=30) + timedelta(days=1))
    assert runs(hub) == {"morning": 1}


def test_a_schedule_can_speak_through_the_default_hub(plugins, make):
    write_plugin(plugins, "chime_in", """
        async def on_schedule(jarvis, job):
            await jarvis.say("Half past seven.")
    """, '[[schedule]]\nname = "morning"\nat = "07:30"\n', triggers=False)
    hub = make()
    hub.tick(DAY)
    hub.tick(DAY.replace(hour=7, minute=30))
    assert hub.home.heard == [("chime", ""), ("say", "Half past seven.")]


def test_several_schedules_in_one_plugin(plugins, make):
    write_plugin(plugins, "counter", COUNTER, """
        [[schedule]]
        name = "often"
        every = "30s"

        [[schedule]]
        name = "noon"
        at = "12:00"
    """, triggers=False)
    hub = make()
    hub.tick(DAY.replace(hour=11, minute=59, second=0))
    hub.tick(DAY.replace(hour=11, minute=59, second=30))
    hub.tick(DAY.replace(hour=12, minute=0, second=0))
    assert runs(hub) == {"often": 2, "noon": 1}


# ---- what the loader refuses ---------------------------------------------------------------------------

def reason(plugins: Path) -> str:
    loaded, problems = discover(plugins)
    assert loaded == [] and len(problems) == 1, (loaded, problems)
    return problems[0].reason


RUN = "async def run(jarvis, request):\n    pass\n"
ON_EVENT = "async def on_event(jarvis, event):\n    pass\n"
ON_SCHEDULE = "async def on_schedule(jarvis, job):\n    pass\n"


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ('home = "everything"\n', "`[home]` must be a table"),
        ('[home]\nservices = ["light.turn_on"]\n', "unknown key: 'services'"),
        ('[home]\ncall = "light.turn_on"\n', "`[home] call` must be a list"),
        ('[home]\ncall = ["turn_on"]\n', "written 'domain.service'"),
        ('[home]\nentities = ["desk_light"]\n', "written 'domain.name'"),
        ('[home]\nlisten = ["hub_*"]\n', "exact event names"),
        ('[home]\nlisten = ["door_opened"]\n', "no `on_event` function"),
        ('[[schedule]]\nat = "07:30"\n', "needs a `name`"),
        ('[[schedule]]\nname = "x1"\n', "exactly one of `at` or `every`"),
        ('[[schedule]]\nname = "x1"\nat = "07:30"\nevery = "1m"\n', "exactly one of `at` or `every`"),
        ('[[schedule]]\nname = "x1"\nat = "7.30am"\n', "24-hour time"),
        ('[[schedule]]\nname = "x1"\nat = "25:00"\n', "24-hour time"),
        ('[[schedule]]\nname = "x1"\nevery = "soon"\n', "a number and a unit"),
        ('[[schedule]]\nname = "x1"\nevery = "5s"\n', "at least 30 seconds"),
        ('[[schedule]]\nname = "x1"\nevery = "1m"\n', "no `on_schedule` function"),
        ('[[schedule]]\nname = "x1"\nevery = "1m"\n\n[[schedule]]\nname = "x1"\nat = "08:00"\n', "both named 'x1'"),
        ('schedule = "daily"\n', "`[[schedule]]` tables"),
    ],
)
def test_bad_home_and_schedule_tables_are_refused(plugins, extra, expected):
    write_plugin(plugins, "thing", RUN, extra)
    assert expected in reason(plugins)


@pytest.mark.parametrize(
    ("code", "extra", "triggers", "expected"),
    [
        (ON_EVENT, "", False, "lists no events under `[home] listen`"),
        (ON_SCHEDULE, "", False, "has no `[[schedule]]`"),
        (RUN, "", False, "no `triggers` to start it"),
        (ON_EVENT, '[home]\nlisten = ["x_event"]\n', True, "has `triggers` but plugin.py has no `run`"),
        ("def on_event(jarvis, event):\n    pass\n", '[home]\nlisten = ["x_event"]\n', False, "`on_event` must be defined with `async def`"),
        ("async def on_schedule(jarvis):\n    pass\n", '[[schedule]]\nname = "x1"\nevery = "1m"\n', False, "`async def on_schedule(jarvis, job)`"),
    ],
)
def test_each_way_of_starting_needs_both_halves(plugins, code, extra, triggers, expected):
    write_plugin(plugins, "thing", code, extra, triggers=triggers)
    assert expected in reason(plugins)


def test_a_plugin_may_have_no_trigger_at_all(plugins):
    write_plugin(plugins, "quiet", ON_EVENT, '[home]\nlisten = ["x_event"]\n', triggers=False)
    loaded, problems = discover(plugins)
    assert problems == [] and loaded[0].triggers == () and loaded[0].run is None


def test_reloading_picks_up_a_changed_schedule_and_event_list(plugins, make):
    folder = write_plugin(plugins, "counter", COUNTER, '[[schedule]]\nname = "often"\nevery = "1m"\n', triggers=False)
    hub = make()
    hub.tick(DAY)
    assert hub.manager.event_types == set()
    (folder / "plugin.toml").write_text(
        'name = "counter"\ndescription = "x"\n[home]\nlisten = ["new_event"]\n', encoding="utf-8"
    )
    (folder / "plugin.py").write_text(ON_EVENT, encoding="utf-8")
    hub.tick(DAY + timedelta(minutes=5))
    assert hub.manager.event_types == {"new_event"}
    assert runs(hub) == {}  # the old schedule is gone and never ran


# ---- the plugins that ship ------------------------------------------------------------------------------

def test_the_test_plugins_only_ask_for_test_things():
    """The demo_ plugins may touch the test switch and test event, and nothing real."""
    from jarvis_core.settings import DEFAULT_PLUGINS_DIR

    loaded, problems = discover(DEFAULT_PLUGINS_DIR)
    assert problems == []
    for plugin in loaded:
        if not plugin.name.startswith("demo_"):
            continue
        allowed = plugin.permissions
        assert set(allowed.entities) <= {"input_boolean.jarvis_test_switch"}, plugin.name
        assert set(allowed.call) <= {"input_boolean.toggle"}, plugin.name
        assert set(allowed.fire) <= {"jarvis_test_event"}, plugin.name
        assert set(allowed.listen) <= {"jarvis_test_event", "hub_alarm_started"}, plugin.name


def test_the_tester_refuses_an_event_or_schedule_the_plugin_does_not_have():
    talk = PluginTester("demo_events").conversation()
    with pytest.raises(AssertionError, match="does not listen for the event"):
        talk.event("some_other_event")
    with pytest.raises(AssertionError, match="has no schedule named"):
        talk.schedule("every_minute")


TIDY = """
    async def run(jarvis, request):
        jarvis.store["day"] = jarvis.now().date().isoformat()
        await jarvis.home.call("light.turn_off", "light.lamp")
        try:
            await jarvis.ask("Ready?")
        finally:
            await jarvis.home.call("light.turn_on", "light.lamp")
"""
TIDY_HOME = '[home]\nentities = ["light.lamp"]\ncall = ["light.turn_*"]\n'


def test_the_tester_can_walk_away_and_set_the_date(plugins):
    write_plugin(plugins, "tidy", TIDY, TIDY_HOME)
    tester = PluginTester(plugins / "tidy")

    talk = tester.conversation(home={"light.lamp": "on"}, store={})
    talk.say("start tidy now")
    assert talk.state("light.lamp") == "off" and talk.listening
    assert talk.store["day"] == "2030-01-01"       # the tester's default date
    talk.abandon()
    assert talk.state("light.lamp") == "on"        # the finally ran
    assert talk.finished and not talk.listening and not talk.failed

    dated = tester.conversation(home={"light.lamp": "on"}, store={}, now=datetime(2026, 12, 24, 20, 0))
    dated.say("start tidy now")
    assert dated.store["day"] == "2026-12-24"


def test_the_tester_reports_a_failure_that_happens_on_its_own(plugins):
    write_plugin(plugins, "flaky", """
        async def run(jarvis, request):
            await jarvis.say("Starting.")
            await jarvis.wait(1)
            raise ValueError("boom")
    """)
    talk = PluginTester(plugins / "flaky").conversation()
    assert talk.say("start flaky now") == "Starting. Sorry, something went wrong with that."
    assert talk.failed and talk.finished
