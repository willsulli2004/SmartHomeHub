# M06d — Offline demo mode
Status: in review   Branch: `milestone/M06d-demo-mode`   PR: https://github.com/willsulli2004/SmartHomeHub/pull/13

## Goal
Show the hub off at school with no home network: no Wi-Fi, no Home Assistant and no laptop. A phone
joins the hub's own hotspot and drives it from a page the hub serves. Asked for by Will on November
30th, 2026 for a demo to his teacher on December 1st.

## What was built
**Satellite firmware** (`firmware/satellite/`), version 0.7.0:
- `packages/demo.yaml` — new. ESPHome's built-in web server with its page built into the firmware
  (nothing loads from the internet), a Demo Mode switch that follows the hotspot, six buttons for
  the built-in sounds, a wake word counter, and the script that answers "Hey Jarvis" on the hub
  itself.
- `sat-hub.yaml` — changed. Includes the demo package. The hotspot opens after 30 seconds instead of
  90. The two 15-minute restarts (no Wi-Fi, no Home Assistant) are switched off, because either
  would restart the hub in the middle of a demo.
- `packages/voice.yaml` — changed. In demo mode, or with no Home Assistant connected, the wake word
  runs the demo answer instead of starting a conversation. Losing Home Assistant no longer stops
  the wake word while demo mode is on.
- `packages/controls.yaml` — changed. Releasing the mute button restarts the wake word in demo mode
  too, not only when Home Assistant is connected.
- `packages/leds.yaml` — changed. Five effects for the demo page (Rainbow, Scan, Twinkle, Colour
  Wipe, Pulse), and the Status Ring is placed in the page's Demo group.
- `packages/audio.yaml` — changed. The four demo sounds are built in beside the two rings.
- `sounds/make_demo.py` — new. Generates the four demo sounds from sine waves: nothing downloaded,
  nothing to license.
- `sounds/demo_reply.wav`, `demo_greeting.wav`, `demo_announcement.wav`, `demo_music.wav` — new.
  0.5, 1.0, 1.8 and 8.5 seconds; 1.1 MB together.
- `sounds/README.md` — changed. The demo sounds, and how to swap in recordings in the Piper voice.

**Docs:**
- `docs/MILESTONES.md` — M6, M6b and M6c set to `merged` (a duplicated M6c row removed), M6d to
  `in review` with an "as built" note, and the backlog's demo-mode entry replaced by what is left.
- `docs/milestones/M06-robot-link.md`, `M06b-robot-firmware.md`, `M06c-robot-navigation.md` —
  status set to `merged`.
- `CLAUDE.md` — the package list gains `demo`.
- `docs/milestones/M06d-demo-mode.md` — new. This doc.

### What is on the page
The Demo group at the top:

| Control | What it does |
|---|---|
| Demo Mode | On: "Hey Jarvis" is answered by the hub itself and nothing goes to Home Assistant. Switches itself on when the hotspot opens and off when the home Wi-Fi is back. |
| Play Greeting, Play Announcement, Play Music | The three demo sounds. |
| Play Alarm Sound, Play Timer Sound | The real rings, played once. |
| Stop Sound | Stops a demo sound. |
| Status Ring | The LED ring: on/off, colour, brightness and effect. |
| Wake Word Detections | Counts "Hey Jarvis" in demo mode since the hub started. |

Below it are the hub's other entities, the same ones Home Assistant shows: the media player (volume),
Mic Peak and Mic Level, the Mute state, and the timer and alarm settings.

### What "Hey Jarvis" does in demo mode
The ring turns blue, the hub plays two rising notes, the counter goes up by one, and the ring goes
back to idle. Nothing is streamed anywhere, and no error colour is shown.

## How it connects to the rest of the project
- **Uses:** the recovery hotspot and Wi-Fi setup page from M2, the media player and speaker cap from
  M2, the LED ring and its 80% cap from M3, the wake word and mute button from M2 to M4, and the
  ring sounds from M4 and M5.
- **Every sound goes through the media player,** so hard rule 3 holds and the knob sets the volume.
- **Every LED setting goes through the Status Ring light,** whose driver scales all channels to 80%.
- **Home Assistant** sees a few new entities on the Satellite Hub device (Demo Mode, the Play
  buttons, Wake Word Detections) and needs no change. With Home Assistant connected and Demo Mode
  off, the hub behaves as before.
- **Privacy:** the page is served by the hub and loads nothing from outside. In demo mode no audio
  leaves the device.

## How to deploy
PowerShell, in the repo folder.

1. **Back up.** Take a full Home Assistant backup. Check the running firmware is tagged:

       git tag --list "sat-hub-v*" --sort=-v:refname

   The top line should be `sat-hub-v6`.
2. **Get the branch and flash it over Wi-Fi:**

       git fetch
       git checkout milestone/M06d-demo-mode
       .\.venv\Scripts\esphome.exe run firmware/satellite/sat-hub.yaml --device sat-hub.local

   Use the hub's IP address in place of `sat-hub.local` if that name is not found.
3. **After the tests pass,** tag it:

       git tag -a sat-hub-v7 -m "Satellite firmware v7: offline demo page"
       git push origin sat-hub-v7

**Roll back:** `git checkout sat-hub-v6` and run the same `esphome run` command.

Nothing in Home Assistant changes.

## How to test
Claude cannot hear the speaker or see the LEDs. Pass criteria are in bold.

**At home, on the home Wi-Fi**

1. **Nothing broke.** "Hey Jarvis, what time is it?" **Pass: a spoken answer, as before.** Set a
   one-minute timer. **Pass: it rings and a turn of the knob stops it.**
2. **The page.** On a phone or PC on the home Wi-Fi open `http://sat-hub.local` (or the hub's IP
   address). **Pass: a page loads with a Demo group at the top.**
3. **LED ring.** Switch Status Ring on, pick a colour, change the brightness, try each effect.
   **Pass: the ring follows every change; Rainbow, Scan, Twinkle, Colour Wipe and Pulse all move.**
4. **Sounds.** Press each Play button, and Stop Sound during the music. **Pass: each sound plays, the
   knob changes its volume, Stop Sound stops it, and nothing sounds distorted at full volume.**
5. **Demo wake word.** Switch Demo Mode on and say "Hey Jarvis". **Pass: blue ring, two rising
   notes, back to idle, and Wake Word Detections goes up by one. No spoken answer.**
6. **Mute.** Latch the mute button and say "Hey Jarvis". **Pass: red ring, no reaction, counter
   unchanged.** Release it. **Pass: the wake word works again.**
7. **Back to normal.** Switch Demo Mode off and ask a question. **Pass: a spoken answer.**

**Away from the home Wi-Fi** (switch the router's Wi-Fi off, or carry the hub out of range on a
power bank or another outlet)

8. **Hotspot.** Power the hub up. **Pass: within about a minute "Sat-Hub Fallback" appears on the
   phone.** Join it with the hotspot password.
9. **The page, offline.** If the phone pops up a Wi-Fi setup page, close it without saving. Open
   `http://192.168.4.1` in the browser. **Pass: the demo page loads and Demo Mode is already on.**
   If the phone complains there is no internet, choose to stay connected.
10. **Everything, offline.** Repeat steps 3 to 6. **Pass: the same results.**
11. **It stays up.** Leave it for 20 minutes. **Pass: the hub has not restarted (Wake Word
    Detections has kept its count) and the page still responds.**

**Back home**

12. **Rejoin.** Switch the router's Wi-Fi back on, or bring the hub home. **Pass: within a minute or
    two the hotspot disappears, Home Assistant shows the hub online, Demo Mode is off, and "Hey
    Jarvis, what time is it?" gets a spoken answer.**
13. **Alarm.** Set an alarm for two minutes ahead. **Pass: it rings as before.**

Checks Claude ran:
- `esphome compile` with the example secrets, in a temporary copy: compiled, 2.79 MB, 34% of the
  7.75 MB firmware slot. The only warnings are in the wake word library's own code and ESPHome's
  standing note about the update password.
- `pytest`: 254 passed (none are about the satellite firmware).
- ESPHome's source was read to confirm the page's handler is registered before the Wi-Fi setup
  page's, and that the first handler to claim an address answers it.
- Not run: anything on the hub. No sound was heard, no LED seen, and the hotspot path is untested.

## Deviations from the plan
- **The greeting and the announcement are note patterns, not speech.** The Piper voice runs in Home
  Assistant, and Will chose not to add Piper to the PC. The files are in place under the names the
  firmware uses, so recordings can replace them (`firmware/satellite/sounds/README.md`).
- **Two extra buttons** play the real alarm and timer sounds, since they were already built in.
- **The page has no "choose demo or Wi-Fi setup" screen.** ESPHome's Wi-Fi setup page and the demo
  page are separate: the phone's pop-up is Wi-Fi setup, and `http://192.168.4.1` in the browser is
  the demo. The demo page cannot change the saved Wi-Fi details.

## Known limitations / follow-ups
- **Which page answers at `192.168.4.1` is unproven.** While the hotspot is up, ESPHome's Wi-Fi
  setup page answers any address it is asked for. The demo page was registered first and should
  win at the hub's own address; test 9 is the proof. If the setup page appears instead, tell Claude:
  the fix is to close the setup page's catch-all once demo mode is on.
- **No automatic restart any more.** With both 15-minute restarts off, a hub that loses Home
  Assistant for a long time at home keeps trying instead of restarting. If it ever fails to come
  back, unplug it and plug it in again.
- **A hand-set ring colour does not last.** The next status the hub shows (a wake word, the volume
  arc, mute) replaces it, and idle is off.
- **The counter starts from zero** each time the hub restarts.
- **The page shows every entity,** including the alarm and timer settings. Changing them on the
  page changes the real settings.
- **The page has no password** (Will's decision). Anyone on the home Wi-Fi, or anyone who knows the
  hotspot password, can use it.
- **Speech is not available offline:** no speech-to-text, no spoken answers, no timers or alarms.
