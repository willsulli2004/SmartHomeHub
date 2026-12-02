from jarvis_core.testing import PluginTester

PLUGIN = PluginTester("demo_sound")
TUNE = "media-source://media_source/local/jarvis_test_tune.wav"


def test_speaks_plays_then_asks():
    talk = PLUGIN.conversation()
    assert talk.say("Test the sound.") == "Here is the test tune. Did you hear a tune?"
    assert talk.played == [TUNE]
    # The tune comes after the spoken line and before the question.
    assert talk.heard == [("play", TUNE), ("say", "Did you hear a tune?")]
    assert talk.listening
    assert talk.say("yes") == "Good. Sound works."
    assert talk.finished


def test_no_points_at_the_media_folder():
    talk = PLUGIN.conversation()
    talk.say("play the test tune")
    assert talk.say("No.") == "Then check that the tune is in Home Assistant's media folder."


def test_an_unclear_answer_twice_ends_politely():
    talk = PLUGIN.conversation()
    talk.say("test sound")
    assert talk.say("purple") == "Was that a yes or a no?"
    assert talk.say("purple") == "I did not catch that, but the test is done."
    assert talk.finished


def test_stop_at_the_question():
    talk = PLUGIN.conversation()
    talk.say("test the sound")
    assert talk.say("stop") == "Okay, stopped."
    assert talk.finished and not talk.failed


def test_a_home_that_cannot_play_is_said():
    talk = PLUGIN.conversation()
    talk.home.unreachable = True
    assert talk.say("test the sound") == "Here is the test tune. I could not play the tune."
    assert talk.played == [] and talk.finished and not talk.failed
