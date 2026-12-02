"""Dummy plugin: the smallest conversation with a follow-up question.

    "test follow up"  ->  "Pick a number between one and ten."
    "seven"           ->  "You picked seven."

It proves that a plugin can ask, keep the microphone open, and get the answer.
"""

from jarvis_core.sdk import number_words


async def run(jarvis, request):
    number = await jarvis.ask_number(
        "Pick a number between one and ten.",
        low=1,
        high=10,
        reprompt="I did not catch a number. Pick one between one and ten.",
    )
    if number is None:
        await jarvis.say("I still did not catch a number, so I will stop there.")
        return
    await jarvis.say(f"You picked {number_words(number)}.")
