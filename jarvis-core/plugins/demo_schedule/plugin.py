"""Dummy plugin: a schedule that runs by itself.

    (once a minute, silently)   the count goes up by one
    "test schedule count"   ->  "The schedule has run three times since I last told you."

It is silent on purpose: a test plugin that spoke every minute would not stay
installed for long. Asking for the count resets it, so the answer shows the
schedule is running now and not just that it once did.
"""

from jarvis_core.sdk import number_words


async def on_schedule(jarvis, job):
    jarvis.store["runs"] = jarvis.store.get("runs", 0) + 1
    jarvis.store["last_job"] = job.name


async def run(jarvis, request):
    runs = jarvis.store.get("runs", 0)
    jarvis.store["runs"] = 0
    times = "once" if runs == 1 else f"{number_words(runs)} times"
    await jarvis.say(f"The schedule has run {times} since I last told you.")
