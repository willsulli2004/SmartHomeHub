# M08b — Timer state for other devices
Status: in review   Branch: `milestone/M08b-timer-state`   PR: https://github.com/willsulli2004/SmartHomeHub/pull/18

## Goal
Other devices on the home network can see the hub's voice timers: which are running or paused, when
each ends, and whether the hub is ringing for one that finished. The first user is Will's LED grid
display (a separate project on a Raspberry Pi), which shows a countdown.

Until now a timer was visible nowhere outside the voice assistant: no entity, no event, no MQTT
topic. M4 listed that as a known limit.

Will confirmed the plan on December 12th, 2026: the satellite reports by event (not a text sensor),
and the name M8b.

## What was built
- `firmware/satellite/includes/hub_timers.h` — new. Writes the voice assistant's timer list as a
  JSON string. A small helper, in the same place as `ring_spinner.h`.
- `firmware/satellite/packages/voice.yaml` — changed. A new script, `timers_report`, sends Home
  Assistant the event `esphome.hub_timers_changed` with the full list. It runs when a timer starts,
  is updated (paused, resumed, time added), is cancelled or finishes, and when Home Assistant
  connects. A finished timer still rings exactly as before.
- `firmware/satellite/sat-hub.yaml` — changed. Firmware version 0.6.0 → 0.7.0.
- `homeassistant/packages/hub_timers.yaml` — new. `sensor.hub_timers` holds the list from the last
  event; one automation publishes the retained message `hub/timer/state` whenever the list or the
  ringing state changes, and when Home Assistant starts.
- `homeassistant/tests/test_timers_package.py` — new. Renders both templates and checks that the
  package and the firmware agree on the event and its fields.
- `docs/robot-integration.md` — changed. `hub/timer/state` added to the MQTT contract.
- `homeassistant/README.md`, `docs/MILESTONES.md` — changed. The new package and this milestone.

## How it connects to the rest of the project
Timers still belong to Home Assistant's voice assistant. This milestone only reports them:

    Home Assistant voice timer
      -> satellite (ESPHome voice_assistant keeps the list)
      -> event esphome.hub_timers_changed {timers: "<JSON list>"}
      -> sensor.hub_timers (list in the "timers" attribute)
      -> MQTT hub/timer/state, retained
      -> LED grid, or any other listener

It follows the four-layer design: the satellite fires a semantic event, and the MQTT message is a
trigger hung on that event. Nothing new is wired to a device.

- A running timer is published with `ends_epoch`, the moment it ends, worked out when the event
  arrives. Listeners count down by their own clock, so there is no message every second.
- `ringing` is true while `binary_sensor.satellite_hub_ringing` is on and
  `input_boolean.hub_alarm_ringing` (M5) is off. The satellite has one Ringing sensor for timers and
  alarms; the alarm flag tells them apart.
- Alarms are untouched. The grid reads the existing `hub/alarm/start` and `hub/alarm/stop`.
- The robot ignores the new topic.

## How to deploy
1. **Back up:** take a full Home Assistant backup. Check the running firmware is tagged
   (`git tag --list "sat-hub-v*"`; the newest should be the build on the satellite).
2. **Allow the event:** Settings → Devices & services → ESPHome → **Satellite Hub** → Configure →
   switch on **Allow the device to perform Home Assistant actions** → Submit. Without it the
   satellite's event is dropped and nothing else here works.
3. **Home Assistant:** in the File editor create `packages/hub_timers.yaml` and paste in all of
   `homeassistant/packages/hub_timers.yaml`. Developer tools → YAML → **Check configuration**, then
   restart Home Assistant.
4. **Satellite:** `esphome run firmware/satellite/sat-hub.yaml --device sat-hub.local` (use its IP
   address if mDNS fails). The device page should then show firmware 0.7.0.
5. After testing, tag the new build: `git tag sat-hub-v7` on the merged commit.

Roll back: OTA the previous tag, delete `packages/hub_timers.yaml`, restart Home Assistant.

## How to test
To watch the topic, in Home Assistant: Settings → Devices & services → MQTT → Configure → **Listen to
a topic** → `hub/timer/state` → Start listening.

1. **Before any timer:** after the restart a message is already there:
   `{"timers": [], "ringing": false, ...}`.
2. **Start:** "Hey Jarvis, set a timer for 2 minutes." Pass: a message with one timer,
   `"state": "running"`, and `ends_epoch` about 120 s ahead. Developer tools → States →
   `sensor.hub_timers` reads `1`. The grid shows `2:00` and counts down.
3. **Pause:** "Hey Jarvis, pause the timer." Pass: `"state": "paused"` with `seconds_left`; the grid
   freezes and dims. **This is the one behaviour not confirmed in advance:** if no message arrives,
   note what the satellite's log prints for the timer event.
4. **Resume:** "Hey Jarvis, resume the timer." Pass: `running` again with a new `ends_epoch`.
5. **Cancel:** "Hey Jarvis, cancel the timer." Pass: `"timers": []`; the grid returns to what it
   showed before.
6. **Finish:** set a 20-second timer and let it run out. Pass: the hub rings as before; a message
   with `"timers": []` and then `"ringing": true`; the grid shows its finished display. Say "stop":
   `"ringing": false` within about a second, and the grid returns.
7. **Two timers:** "set a pizza timer for 5 minutes", then "set a timer for 1 minute". Pass: both in
   the list with their names; the grid shows the 1-minute one, then carries on with pizza.
8. **Alarm is not a timer:** on the Alarms dashboard press **Ring the alarm now (test)**, then stop
   it at the hub. Pass: `ringing` stays `false` in `hub/timer/state` the whole time (the grid shows
   its alarm display from `hub/alarm/start` instead).
9. **Restart:** with a timer running, restart Home Assistant. Pass: after the restart the retained
   message still lists it, and the grid still counts down.
10. **Nothing else changed:** wake word, a normal question, volume knob and mute behave as before.

## Deviations from the plan
None in scope. One addition: the satellite also reports its list when Home Assistant connects, so the
sensor is right after a Home Assistant restart.

## Known limitations / follow-ups
- Not tested on hardware yet: everything in "How to test" is Will's to run. How a paused timer is
  reported was read from ESPHome's source (an "updated" event with the timer marked inactive), not
  seen on the device.
- At most 8 timers are reported.
- If the satellite restarts while timers run, it reports an empty list until Home Assistant tells
  it about a timer again.
- Clocks: `ends_epoch` assumes the listener's clock is right (NTP).
- A timer that finishes while an alarm is ringing is not reported as ringing, the same as it is not
  rung separately (M5).
- The countdown on the hub's own LED ring is still in the backlog.
