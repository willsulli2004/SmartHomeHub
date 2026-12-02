"""Dummy plugin: a trigger that carries words, a reply with no question, saved data.

    "test repeat the quick brown fox"  ->  "You said: the quick brown fox. That is repeat number one."

It proves that the words in a trigger's {slot} reach the plugin, that several
`say` calls are spoken together, and that `jarvis.store` survives between
conversations and restarts.

One phrase is a deliberate fault, for checking that a plugin which breaks does
not take the hub down with it:

    "test repeat crash"  ->  the plugin raises an error; the hub apologises
"""

from jarvis_core.sdk import number_words


async def run(jarvis, request):
    phrase = request.slots.get("phrase", "")
    if phrase.lower() == "crash":
        raise RuntimeError("demo_echo was asked to crash")

    count = jarvis.store.get("count", 0) + 1
    jarvis.store["count"] = count

    await jarvis.say(f"You said: {phrase}.")
    await jarvis.say(f"That is repeat number {number_words(count)}.")
