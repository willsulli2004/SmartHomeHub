from jarvis_core.testing import PluginTester


def test_repeats_the_phrase_and_counts():
    plugin = PluginTester("demo_echo")
    first = plugin.conversation()
    assert first.say("Test repeat the quick brown fox.") == (
        "You said: the quick brown fox. That is repeat number one."
    )
    assert first.finished and not first.listening
    # A new conversation: the count was saved.
    second = plugin.conversation()
    assert second.say("test echo hello") == "You said: hello. That is repeat number two."
    assert second.store == {"count": 2}


def test_starting_data_can_be_given():
    talk = PluginTester("demo_echo").conversation(store={"count": 41})
    assert talk.say("test repeat hello").endswith("That is repeat number forty two.")


def test_the_deliberate_fault_is_an_apology_not_a_crash():
    talk = PluginTester("demo_echo").conversation()
    assert talk.say("test repeat crash") == "Sorry, something went wrong with that."
    assert talk.failed and talk.finished
    assert talk.store == {}


def test_needs_something_to_repeat():
    assert not PluginTester("demo_echo").matches("test repeat")
