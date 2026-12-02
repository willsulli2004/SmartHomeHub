"""The plugin platform: loading, refusing, running across turns, reloading, saving."""

from __future__ import annotations

import asyncio
import json
import os
import textwrap
from pathlib import Path

import pytest
from fakes import RecordingAgent

from jarvis_core import console
from jarvis_core.__main__ import build_plugins, build_router, list_plugins
from jarvis_core.models import Request
from jarvis_core.plugin_loader import EVERYDAY_COMMANDS, discover, fixed_word_count
from jarvis_core.plugin_manager import SORRY_FAILED, SORRY_SLOW, STOP_PHRASES, STOPPED, PluginManager
from jarvis_core.router import Router
from jarvis_core.sessions import SessionStore
from jarvis_core.settings import DEFAULT_PLUGINS_DIR, Settings
from jarvis_core.testing import PluginTester

ASK_TWICE = """
    async def run(jarvis, request):
        first = await jarvis.ask("First?")
        second = await jarvis.ask("Second?")
        await jarvis.say(f"{first} then {second}")
"""


def write_plugin(root: Path, name: str, code: str = ASK_TWICE, *, triggers=None, manifest: str | None = None) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    if manifest is None:
        triggers = triggers or [f"start {name.replace('_', ' ')} now"]
        manifest = f'name = "{name}"\ndescription = "A test plugin."\ntriggers = {json.dumps(triggers)}\n'
    (folder / "plugin.toml").write_text(manifest, encoding="utf-8")
    (folder / "plugin.py").write_text(textwrap.dedent(code), encoding="utf-8")
    return folder


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Harness:
    """A router with a plugin manager on one event loop, so a conversation can span turns."""

    def __init__(self, plugins_dir: Path, data_dir: Path, **manager_options) -> None:
        self.loop = asyncio.new_event_loop()
        self.clock = manager_options.setdefault("clock", Clock())
        self.manager = PluginManager(plugins_dir, data_dir, **manager_options)
        self.agent = RecordingAgent()
        self.router = Router([self.manager], self.agent, SessionStore(clock=self.clock))

    def say(self, text: str, conversation: str = "c"):
        return self.loop.run_until_complete(self.router.first(Request(text=text, conversation_id=conversation)))

    def close(self) -> None:
        self.loop.run_until_complete(self.manager.close())
        self.loop.close()


@pytest.fixture
def make(tmp_path):
    made: list[Harness] = []

    def _make(**options) -> Harness:
        harness = Harness(tmp_path / "plugins", tmp_path / "data", **options)
        made.append(harness)
        return harness

    yield _make
    for harness in made:
        harness.close()


@pytest.fixture
def plugins(tmp_path) -> Path:
    (tmp_path / "plugins").mkdir()
    return tmp_path / "plugins"


# ---- a conversation across turns ---------------------------------------------

def test_each_ask_ends_a_turn_and_gets_the_next_words(plugins, make):
    write_plugin(plugins, "two_questions")
    hub = make()
    first = hub.say("Start two questions now.")
    assert (first.speech, first.continue_conversation) == ("First?", True)
    assert first.handled_by == "plugin:two_questions"
    second = hub.say("apples")
    assert (second.speech, second.continue_conversation) == ("Second?", True)
    last = hub.say("pears")
    assert (last.speech, last.continue_conversation) == ("apples then pears", False)


def test_a_waiting_plugin_gets_the_answer_even_if_it_looks_like_a_command(plugins, make):
    write_plugin(plugins, "two_questions")
    hub = make()
    hub.say("start two questions now")
    assert hub.say("turn on the lights").speech == "Second?"


def test_after_it_finishes_requests_go_to_home_assistant_again(plugins, make):
    write_plugin(plugins, "two_questions")
    hub = make()
    for text in ("start two questions now", "a", "b"):
        hub.say(text)
    assert hub.say("turn on the lights") is None


def test_two_conversations_with_one_plugin_do_not_mix(plugins, make):
    write_plugin(plugins, "two_questions")
    hub = make()
    hub.say("start two questions now", "kitchen")
    hub.say("start two questions now", "bedroom")
    hub.say("red", "kitchen")
    hub.say("blue", "bedroom")
    assert hub.say("green", "kitchen").speech == "red then green"
    assert hub.say("yellow", "bedroom").speech == "blue then yellow"


def test_several_says_are_spoken_together_and_silence_is_okay(plugins, make):
    write_plugin(plugins, "chatty", """
        async def run(jarvis, request):
            await jarvis.say("One.")
            await jarvis.say("  ")
            await jarvis.say("Two.")
    """)
    write_plugin(plugins, "silent", "async def run(jarvis, request):\n    pass\n")
    hub = make()
    assert hub.say("start chatty now").speech == "One. Two."
    assert hub.say("start silent now").speech == "Okay."


def test_polite_words_around_a_trigger_do_not_block_it(plugins, make):
    write_plugin(plugins, "greeter", "async def run(jarvis, request):\n    await jarvis.say(request.slots['who'])\n",
                 triggers=["say hello to {who}"])
    write_plugin(plugins, "two_questions")
    hub = make()
    assert hub.say("Please start two questions now.").speech == "First?"
    assert hub.say("stop").speech == STOPPED
    assert hub.say("Hey Jarvis, could you start two questions now please?", "d").speech == "First?"
    # A phrase that matches as said is left exactly as said: "please" stays in the slot.
    assert hub.say("say hello to Ada please", "e").speech == "Ada please"
    assert hub.say("please", "f") is None


def test_slots_reach_the_plugin(plugins, make):
    write_plugin(plugins, "greeter", """
        async def run(jarvis, request):
            await jarvis.say(f"Hello {request.slots['who']} from {request.slots['place']}")
    """, triggers=["say hello to {who} from {place}"])
    hub = make()
    assert hub.say("Say hello to Ada Lovelace from London!").speech == "Hello Ada Lovelace from London"


# ---- stopping -----------------------------------------------------------------

@pytest.mark.parametrize(
    "word",
    ["stop", "Stop.", "cancel", "Never mind.", "QUIT", "Please stop.", "stop please", "Hey Jarvis, stop",
     "okay stop it", "that's enough thanks"],
)  # fmt: skip
def test_a_stop_word_ends_any_plugin(plugins, make, word):
    write_plugin(plugins, "two_questions")
    hub = make()
    hub.say("start two questions now")
    reply = hub.say(word)
    assert (reply.speech, reply.continue_conversation) == (STOPPED, False)
    assert hub.say("apples") is None


def test_stop_inside_a_longer_answer_is_just_an_answer(plugins, make):
    write_plugin(plugins, "two_questions")
    hub = make()
    hub.say("start two questions now")
    assert hub.say("please do not stop the music").speech == "Second?"


def test_a_plugin_may_say_goodbye_when_stopped(plugins, make):
    write_plugin(plugins, "polite", """
        from jarvis_core.sdk import Stopped

        async def run(jarvis, request):
            try:
                await jarvis.ask("Go on?")
            except Stopped:
                await jarvis.say("Goodbye then.")
    """)
    hub = make()
    hub.say("start polite now")
    assert hub.say("stop").speech == "Goodbye then."


def test_a_plugin_that_ignores_stop_is_ended_anyway(plugins, make):
    write_plugin(plugins, "stubborn", """
        from jarvis_core.sdk import Stopped

        async def run(jarvis, request):
            while True:
                try:
                    await jarvis.ask("Again?")
                except Stopped:
                    pass
    """)
    hub = make()
    hub.say("start stubborn now")
    reply = hub.say("stop")
    assert (reply.speech, reply.continue_conversation) == (STOPPED, False)
    assert hub.say("hello") is None


def test_stop_phrases_never_collide_with_a_number_or_yes_no():
    assert not STOP_PHRASES & {"yes", "no", "one", "two", "okay"}


# ---- plugins that misbehave ------------------------------------------------------

def test_a_plugin_that_raises_apologises_and_others_still_work(plugins, make):
    write_plugin(plugins, "broken", "async def run(jarvis, request):\n    raise ValueError('boom')\n")
    write_plugin(plugins, "two_questions")
    hub = make()
    reply = hub.say("start broken now")
    assert reply.speech == SORRY_FAILED and reply.continue_conversation is False
    assert reply.handled_by == "plugin:broken (failed)"
    assert hub.say("start two questions now").speech == "First?"


def test_a_plugin_that_raises_after_asking(plugins, make):
    write_plugin(plugins, "late", """
        async def run(jarvis, request):
            await jarvis.ask("Ready?")
            raise ValueError("boom")
    """)
    hub = make()
    hub.say("start late now")
    assert hub.say("yes").speech == SORRY_FAILED
    assert hub.say("hello") is None


def test_a_plugin_that_takes_too_long_is_cut_off(plugins, make):
    write_plugin(plugins, "slow", """
        import asyncio

        async def run(jarvis, request):
            await asyncio.sleep(30)
            await jarvis.say("Finally.")
    """)
    hub = make(turn_seconds=0.2)
    reply = hub.say("start slow now")
    assert reply.speech == SORRY_SLOW and reply.continue_conversation is False


def test_a_question_never_answered_is_dropped_after_the_timeout(plugins, make):
    write_plugin(plugins, "two_questions")
    hub = make(ttl_seconds=300)
    hub.say("start two questions now")
    hub.clock.now += 301
    assert hub.say("apples") is None
    assert hub.say("start two questions now").speech == "First?"


# ---- saved data ---------------------------------------------------------------------

COUNTER = """
    async def run(jarvis, request):
        jarvis.store["count"] = jarvis.store.get("count", 0) + 1
        await jarvis.say(str(jarvis.store["count"]))
"""


def test_the_store_is_saved_and_survives_a_restart(plugins, make, tmp_path):
    write_plugin(plugins, "counter", COUNTER)
    hub = make()
    assert hub.say("start counter now").speech == "1"
    assert hub.say("start counter now").speech == "2"
    assert json.loads((tmp_path / "data" / "counter.json").read_text(encoding="utf-8")) == {"count": 2}
    assert make().say("start counter now").speech == "3"  # a second manager: a restart


def test_each_plugin_has_its_own_store(plugins, make, tmp_path):
    write_plugin(plugins, "counter", COUNTER)
    write_plugin(plugins, "other_counter", COUNTER)
    hub = make()
    hub.say("start counter now")
    hub.say("start counter now")
    assert hub.say("start other counter now").speech == "1"


def test_unreadable_saved_data_starts_empty(plugins, make, tmp_path):
    write_plugin(plugins, "counter", COUNTER)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "counter.json").write_text("{not json", encoding="utf-8")
    assert make().say("start counter now").speech == "1"


def test_something_that_cannot_be_saved_does_not_break_the_reply(plugins, make, tmp_path):
    write_plugin(plugins, "hoarder", """
        async def run(jarvis, request):
            jarvis.store["thing"] = object()
            await jarvis.say("Kept.")
    """)
    assert make().say("start hoarder now").speech == "Kept."
    assert not (tmp_path / "data" / "hoarder.json").exists()


# ---- what the loader refuses -----------------------------------------------------------

def problem(plugins: Path) -> str:
    loaded, problems = discover(plugins)
    assert loaded == [] and len(problems) == 1
    return problems[0].reason


def test_a_good_plugin_loads(plugins):
    write_plugin(plugins, "fine")
    loaded, problems = discover(plugins)
    assert [p.name for p in loaded] == ["fine"] and problems == []
    assert loaded[0].description == "A test plugin." and loaded[0].version == "0.1.0"


@pytest.mark.parametrize(
    ("manifest", "expected"),
    [
        ('description = "x"\ntriggers = ["start it now"]\n', "`name` must be"),
        ('name = "Bad-Name"\ndescription = "x"\ntriggers = ["start it now"]\n', "`name` must be"),
        ('name = "other"\ndescription = "x"\ntriggers = ["start it now"]\n', "they must match"),
        ('name = "thing"\ntriggers = ["start it now"]\n', "`description` is missing"),
        ('name = "thing"\ndescription = "x"\n', "no `triggers` to start it"),
        ('name = "thing"\ndescription = "x"\ntriggers = []\n', "`triggers` must be a list"),
        ('name = "thing"\ndescription = "x"\ntriggers = "start it now"\n', "`triggers` must be a list"),
        ('name = "thing"\ndescription = "x"\ntriggers = ["play (the game"]\n', "not written correctly"),
        ('name = "thing"\ndescription = "x"\ntriggers = ["{anything}"]\n', "too broad"),
        ('name = "thing"\ndescription = "x"\ntriggers = ["play {song}"]\n', "too broad"),
        ('name = "thing"\ndescription = "x"\ntriggers = ["[please] play [it]"]\n', "too broad"),
        ('name = "thing"\ndescription = "x"\ntriggers = ["turn on the {what}"]\n', "everyday request"),
        ('name = "thing"\ndescription = "x"\ntriggers = ["set a timer for {time}"]\n', "everyday request"),
        ('name = "thing"\ndescription = "x"\ntriggers = ["set an alarm for {time}"]\n', "everyday request"),
        ('name = "thing"\ndescription = "x"\ntriggers = ["what {is} it"]\n', "everyday request"),
        ("this is not toml = = =", "could not be read"),
    ],
)
def test_bad_manifests_are_refused_with_a_reason(plugins, manifest, expected):
    write_plugin(plugins, "thing", manifest=manifest)
    assert expected in problem(plugins)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("x = 1\n", "no `run`, `on_event` or `on_schedule` function"),
        ("def run(jarvis, request):\n    pass\n", "`async def`"),
        ("async def run(jarvis):\n    pass\n", "exactly two arguments"),
        ("import a_module_that_does_not_exist\n", "failed while loading"),
        ("async def run(jarvis, request)\n    pass\n", "failed while loading"),
    ],
)
def test_bad_code_is_refused_with_a_reason(plugins, code, expected):
    write_plugin(plugins, "thing", code)
    assert expected in problem(plugins)


def test_missing_files_are_reported(plugins):
    (plugins / "empty").mkdir()
    assert "no plugin.toml" in problem(plugins)
    write_plugin(plugins, "empty")
    (plugins / "empty" / "plugin.py").unlink()
    assert "no plugin.py" in problem(plugins)


def test_a_second_plugin_with_the_same_trigger_is_refused(plugins):
    write_plugin(plugins, "alpha", triggers=["start the show now"])
    write_plugin(plugins, "beta", triggers=["Start  the show now"])
    loaded, problems = discover(plugins)
    assert [p.name for p in loaded] == ["alpha"]
    assert "already used by the plugin 'alpha'" in problems[0].reason


def test_switched_off_and_underscore_folders_are_skipped_silently(plugins):
    write_plugin(plugins, "off", manifest='name = "off"\ndescription = "x"\ntriggers = ["start off now"]\nenabled = false\n')
    write_plugin(plugins, "_drafts")
    assert discover(plugins) == ([], [])


def test_a_missing_plugins_folder_is_not_an_error(tmp_path):
    assert discover(tmp_path / "nowhere") == ([], [])
    manager = PluginManager(tmp_path / "nowhere", tmp_path / "data")
    assert manager.plugins == [] and manager.match("anything at all") is None


@pytest.mark.parametrize(
    ("trigger", "count"),
    [("play the game", 3), ("play [the] game", 2), ("play {song}", 1), ("(play|start) [the|a] guessing game", 3),
     ("{anything}", 0), ("test follow[ ]up", 3), ("[please] (play|start) {x} [now]", 1)],
)  # fmt: skip
def test_fixed_word_count(trigger, count):
    assert fixed_word_count(trigger) == count


# ---- reloading ---------------------------------------------------------------------------

def touch_later(path: Path) -> None:
    """Make sure the file's saved time moves on, whatever the clock's resolution."""
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))


def test_an_edited_plugin_is_reloaded_without_a_restart(plugins, make):
    folder = write_plugin(plugins, "greeting", "async def run(jarvis, request):\n    await jarvis.say('Hello.')\n")
    hub = make()
    assert hub.say("start greeting now").speech == "Hello."
    (folder / "plugin.py").write_text("async def run(jarvis, request):\n    await jarvis.say('Good day.')\n", "utf-8")
    touch_later(folder / "plugin.py")
    assert hub.say("start greeting now").speech == "Good day."


def test_a_new_plugin_appears_and_a_deleted_one_goes(plugins, make):
    hub = make()
    assert hub.say("start greeting now") is None
    folder = write_plugin(plugins, "greeting", "async def run(jarvis, request):\n    await jarvis.say('Hello.')\n")
    assert hub.say("start greeting now").speech == "Hello."
    for file in folder.iterdir():
        file.unlink()
    folder.rmdir()
    assert hub.say("start greeting now") is None


def test_an_edit_that_breaks_a_plugin_removes_only_that_plugin(plugins, make):
    folder = write_plugin(plugins, "greeting", "async def run(jarvis, request):\n    await jarvis.say('Hello.')\n")
    write_plugin(plugins, "two_questions")
    hub = make()
    (folder / "plugin.py").write_text("async def run(jarvis, request)\n", encoding="utf-8")
    touch_later(folder / "plugin.py")
    assert hub.say("start greeting now") is None
    assert [p.folder for p in hub.manager.problems] == ["greeting"]
    assert hub.say("start two questions now").speech == "First?"


def test_a_conversation_in_progress_finishes_on_the_code_it_started_with(plugins, make):
    folder = write_plugin(plugins, "two_questions")
    hub = make()
    hub.say("start two questions now")
    (folder / "plugin.py").write_text("async def run(jarvis, request):\n    await jarvis.say('New.')\n", "utf-8")
    touch_later(folder / "plugin.py")
    assert hub.say("apples").speech == "Second?"
    assert hub.say("pears").speech == "apples then pears"
    assert hub.say("start two questions now").speech == "New."


def test_nothing_is_reloaded_when_nothing_changed(plugins, make):
    write_plugin(plugins, "two_questions")
    hub = make()
    assert hub.manager.refresh() is False


# ---- the plugins that ship, the console and the command line ---------------------------------

def test_every_plugin_in_the_repo_loads():
    loaded, problems = discover(DEFAULT_PLUGINS_DIR)
    assert problems == []
    assert {p.name for p in loaded} >= {"demo_echo", "demo_follow_up", "demo_guessing_game"}


def test_no_shipped_trigger_takes_an_everyday_command():
    manager = PluginManager(DEFAULT_PLUGINS_DIR, Path("unused-data-folder"))
    for command in EVERYDAY_COMMANDS:
        assert manager.match(command) is None, command


def test_the_tester_reports_why_a_plugin_cannot_load(plugins):
    from jarvis_core.plugin_loader import PluginError

    write_plugin(plugins, "thing", "x = 1\n")
    with pytest.raises(PluginError, match="no `run`, `on_event` or `on_schedule` function"):
        PluginTester(plugins / "thing")
    with pytest.raises(PluginError, match="no plugin folder"):
        PluginTester("a_plugin_that_does_not_exist")


def test_the_tester_says_when_the_first_words_match_no_trigger(plugins):
    write_plugin(plugins, "two_questions")
    talk = PluginTester(plugins / "two_questions").conversation()
    with pytest.raises(AssertionError, match="does not match any trigger"):
        talk.say("hello there")


@pytest.fixture
def settings(monkeypatch, tmp_path, plugins) -> Settings:
    monkeypatch.setenv("JARVIS_PLUGINS_DIR", str(plugins))
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "data"))
    return Settings.from_env(need_token=False)


def test_console_turns_go_through_plugins_then_the_agent(settings, plugins):
    write_plugin(plugins, "two_questions")

    async def turns():
        manager = build_plugins(settings)
        router = build_router(settings, console.EchoAgent(), manager)
        first = await console.one_turn(router, "start two questions now", "c")
        second = await console.one_turn(router, "apples", "c")
        third = await console.one_turn(router, "pears", "c")
        other = await console.one_turn(router, "what is the capital of France", "d")
        await manager.close()
        return first, second, third, other

    first, second, third, other = asyncio.run(turns())
    assert first[0].continue_conversation and not first[1]
    assert second[0].speech == "Second?"
    assert third[0].speech == "apples then pears"
    assert other[1] and "capital of France" in other[0].speech


def test_listing_plugins_reports_problems_and_fails(settings, plugins, capsys):
    write_plugin(plugins, "two_questions")
    assert list_plugins(build_plugins(settings)) == 0
    assert "ok        two_questions" in capsys.readouterr().out
    write_plugin(plugins, "thing", "x = 1\n")
    assert list_plugins(build_plugins(settings)) == 1
    assert "LEFT OUT  thing: plugin.py has no `run`, `on_event` or `on_schedule` function" in capsys.readouterr().out
