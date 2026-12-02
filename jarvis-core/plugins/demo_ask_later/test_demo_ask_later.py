from jarvis_core.testing import PluginTester

PLUGIN = PluginTester("demo_ask_later")
QUESTION = "This is Jarvis, asking without being asked. Can you hear me?"


def test_replies_waits_then_asks_unasked_and_hears_the_answer():
    talk = PLUGIN.conversation()
    # In tests the ten seconds pass at once, so the reply and the question arrive together.
    assert talk.say("Test ask me later.") == f"Okay. I will ask you something in ten seconds. {QUESTION}"
    # The question came out of the hub by itself, after an attention chime.
    assert talk.heard == [("chime", ""), ("say", QUESTION)]
    assert talk.listening
    assert talk.say("Yes.") == "Good. Asking first works."
    assert talk.finished and not talk.failed


def test_other_answers():
    talk = PLUGIN.conversation()
    talk.say("test the hub asking first")
    assert talk.say("no") == "You answered, so you could."

    talk = PLUGIN.conversation()
    talk.say("test ask me later")
    assert talk.say("purple") == "Was that a yes or a no?"
    assert talk.say("purple") == "I heard something, which is enough for this test."


def test_stop_at_the_question():
    talk = PLUGIN.conversation()
    talk.say("test ask me later")
    assert talk.say("never mind") == "Okay, stopped."
    assert talk.finished
