from datetime import datetime

from jarvis_core.testing import PluginTester, later

PLUGIN = PluginTester("demo_schedule")


def test_each_run_counts_silently():
    talk = PLUGIN.conversation(store={})
    assert talk.schedule("every_minute") == ""
    assert talk.schedule("every_minute") == ""
    assert talk.heard == []
    assert talk.store == {"runs": 2, "last_job": "every_minute"}


def test_the_count_is_reported_and_reset():
    talk = PLUGIN.conversation(store={"runs": 3})
    assert talk.say("Test schedule count.") == "The schedule has run three times since I last told you."
    assert talk.store["runs"] == 0

    once = PLUGIN.conversation(store={"runs": 1})
    assert once.say("test the schedule count") == "The schedule has run once since I last told you."


def test_it_comes_due_once_a_minute():
    talk = PLUGIN.conversation(store={})
    start = datetime(2026, 12, 1, 9, 0, 0)
    talk.tick(start)                        # the clock starts; nothing is due yet
    talk.tick(later(start, seconds=59))
    assert talk.store.get("runs", 0) == 0
    talk.tick(later(start, seconds=60))
    assert talk.store["runs"] == 1
    talk.tick(later(start, seconds=90))
    assert talk.store["runs"] == 1
    talk.tick(later(start, seconds=121))
    assert talk.store["runs"] == 2


def test_the_schedule_is_declared():
    assert PLUGIN.schedules == ("every_minute",)
