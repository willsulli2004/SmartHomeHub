"""Dummy plugin: the hub starts talking by itself and listens for the answer.

    "test ask me later"
      -> "Okay. I will ask you something in ten seconds."
    (ten seconds pass; a chime)
      -> "This is Jarvis, asking without being asked. Can you hear me?"
    "yes"
      -> "Good. Asking first works."

It proves that a plugin can wait, speak unasked, open the microphone, and get
the answer back.
"""

WAIT_SECONDS = 10


async def run(jarvis, request):
    await jarvis.say("Okay. I will ask you something in ten seconds.")
    await jarvis.wait(WAIT_SECONDS)
    heard = await jarvis.ask_yes_no("This is Jarvis, asking without being asked. Can you hear me?")
    if heard:
        await jarvis.say("Good. Asking first works.")
    elif heard is None:
        await jarvis.say("I heard something, which is enough for this test.")
    else:
        await jarvis.say("You answered, so you could.")
