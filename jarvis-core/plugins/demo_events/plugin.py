"""Dummy plugin: fire an event, and react when events arrive.

    "test fire an event"   ->  "Event fired."   then, a few seconds later and
                               unasked:  "The test event arrived."
    "test event count"     ->  "I have seen two test events and one alarm."

It listens for two events. Its own test event makes the hub speak. A real
alarm starting (hub_alarm_started, from M5) is only counted, silently, because
nobody wants a plugin talking over an alarm.
"""

from jarvis_core.sdk import number_words

TEST_EVENT = "jarvis_test_event"
ALARM_EVENT = "hub_alarm_started"
# Long enough for the hub to finish saying "Event fired." before it speaks again.
PAUSE_SECONDS = 4


def plural(count, word):
    return f"{number_words(count)} {word}" + ("" if count == 1 else "s")


async def run(jarvis, request):
    if "count" in request.text.lower():
        tests = jarvis.store.get(TEST_EVENT, 0)
        alarms = jarvis.store.get(ALARM_EVENT, 0)
        await jarvis.say(f"I have seen {plural(tests, 'test event')} and {plural(alarms, 'alarm')}.")
        return
    await jarvis.home.fire(TEST_EVENT, {"from": jarvis.name})
    await jarvis.say("Event fired.")


async def on_event(jarvis, event):
    jarvis.store[event.type] = jarvis.store.get(event.type, 0) + 1
    if event.type == TEST_EVENT:
        await jarvis.wait(PAUSE_SECONDS)
        await jarvis.say("The test event arrived.")
