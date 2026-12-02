"""Dummy plugin: say something, play a clip, then ask a question.

    "test the sound"
      -> "Here is the test tune."   (the tune plays)   "Did you hear a tune?"
    "yes"
      -> "Good. Sound works."

This is the order a music game needs: speak, play, then listen. The clip is
homeassistant/media/jarvis_test_tune.wav from the repo, uploaded once to Home
Assistant's media folder.
"""

from jarvis_core.sdk import HomeError

TUNE = "media-source://media_source/local/jarvis_test_tune.wav"


async def run(jarvis, request):
    await jarvis.say("Here is the test tune.")
    try:
        await jarvis.play(TUNE)
    except HomeError:
        await jarvis.say("I could not play the tune.")
        return
    heard = await jarvis.ask_yes_no("Did you hear a tune?")
    if heard:
        await jarvis.say("Good. Sound works.")
    elif heard is None:
        await jarvis.say("I did not catch that, but the test is done.")
    else:
        await jarvis.say("Then check that the tune is in Home Assistant's media folder.")
