from jarvis_core.testing import PluginTester

PLUGIN = PluginTester("demo_events")


def test_firing_the_event_comes_back_round_and_is_announced():
    talk = PLUGIN.conversation(store={})
    assert talk.say("Test fire an event.") == "Event fired. The test event arrived."
    assert talk.fired == [("jarvis_test_event", {"from": "demo_events"})]
    # The second line came from the hub by itself, after a chime.
    assert talk.heard == [("chime", ""), ("say", "The test event arrived.")]
    assert talk.store == {"jarvis_test_event": 1}
    assert talk.finished


def test_an_event_from_elsewhere_is_announced_too():
    talk = PLUGIN.conversation(store={})
    assert talk.event("jarvis_test_event") == "The test event arrived."
    assert talk.finished and talk.store == {"jarvis_test_event": 1}


def test_an_alarm_starting_is_counted_in_silence():
    talk = PLUGIN.conversation(store={})
    assert talk.event("hub_alarm_started", {"alarm_id": "a1"}) == ""
    assert talk.heard == []
    assert talk.store == {"hub_alarm_started": 1}


def test_the_count_is_reported():
    talk = PLUGIN.conversation(store={"jarvis_test_event": 2, "hub_alarm_started": 1})
    assert talk.say("test event count") == "I have seen two test events and one alarm."

    empty = PLUGIN.conversation(store={})
    assert empty.say("test the event count") == "I have seen zero test events and zero alarms."


def test_what_it_listens_for():
    assert set(PLUGIN.listens_for) == {"jarvis_test_event", "hub_alarm_started"}
