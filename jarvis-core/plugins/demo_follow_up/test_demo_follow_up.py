from jarvis_core.testing import PluginTester

PLUGIN = PluginTester("demo_follow_up")


def test_asks_then_repeats_the_number():
    talk = PLUGIN.conversation()
    assert talk.say("Test follow up.") == "Pick a number between one and ten."
    assert talk.listening
    assert talk.say("Seven.") == "You picked seven."
    assert talk.finished


def test_asks_again_once_then_gives_up():
    talk = PLUGIN.conversation()
    talk.say("test followup")
    assert talk.say("banana") == "I did not catch a number. Pick one between one and ten."
    assert talk.listening
    assert talk.say("eleven") == "I still did not catch a number, so I will stop there."
    assert talk.finished


def test_stop_ends_it():
    talk = PLUGIN.conversation()
    talk.say("test the follow up")
    assert talk.say("stop") == "Okay, stopped."
    assert talk.finished and not talk.failed


def test_triggers():
    assert PLUGIN.matches("test follow up")
    assert not PLUGIN.matches("follow up")
    assert not PLUGIN.matches("turn on the lights")
