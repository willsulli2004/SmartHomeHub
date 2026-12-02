"""Dummy plugin: read a state, call a service, and be refused something.

    "test the switch"         ->  "The test switch was off. I turned it on."
    "test a forbidden call"   ->  "That was refused, as it should be."

It only ever touches input_boolean.jarvis_test_switch, a helper that exists
for this purpose. Its plugin.toml allows nothing else, and the second phrase
proves it: the plugin tries to turn on a light it has no permission for.
"""

from jarvis_core.sdk import HomeError, NotAllowed

SWITCH = "input_boolean.jarvis_test_switch"


async def run(jarvis, request):
    try:
        if "forbidden" in request.text.lower():
            await try_something_forbidden(jarvis)
        else:
            await flip_the_switch(jarvis)
    except HomeError:
        await jarvis.say("I could not reach the home just now.")


async def flip_the_switch(jarvis):
    before = await jarvis.home.state(SWITCH)
    if before is None:
        await jarvis.say("I cannot find the Jarvis test switch.")
        return
    await jarvis.home.call("input_boolean.toggle", SWITCH)
    now_on = await jarvis.home.is_on(SWITCH)
    await jarvis.say(f"The test switch was {before.state}. I turned it {'on' if now_on else 'off'}.")


async def try_something_forbidden(jarvis):
    try:
        await jarvis.home.call("light.turn_on", "light.any_light")
    except NotAllowed:
        await jarvis.say("That was refused, as it should be.")
    else:
        await jarvis.say("That went through, and it should not have.")
