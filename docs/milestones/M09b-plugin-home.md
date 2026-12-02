# M09b — Plugin SDK: the home
Status: in review   Branch: `milestone/M09b-plugin-home`   PR: https://github.com/willsulli2004/SmartHomeHub/pull/17

## Goal
Plugins can reach the home: read and change things in Home Assistant, play sound on the hub, speak
without being asked, do things on a schedule, and react to events such as an alarm starting. This is
the second half of the plugin SDK; M9 was conversation.

## What was built
**The platform** (`jarvis-core/jarvis_core/`):
- `home.py` — new. The link to Home Assistant: services, states and firing events over HTTP;
  receiving events over a WebSocket that signs in, subscribes, and reconnects by itself.
- `sdk.py` — changed. `jarvis.home` (`state`, `is_on`, `call`, `fire`) with the permission check;
  `jarvis.play` and `jarvis.wait`; the `Event`, `Job` and `State` types; `HomeError` and
  `NotAllowed`.
- `plugin_manager.py` — rewritten. A plugin can now speak in a conversation or on its own, and move
  between the two; `on_event` and `on_schedule`; the scheduler's clock; the marker that brings a
  spoken answer back to the plugin that asked.
- `plugin_loader.py` — changed. Reads `[home]` and `[[schedule]]` from the manifest, checks them,
  and requires each way of starting to have both its manifest entry and its function.
- `testing.py` — changed. A stand-in home (`FakeHome`), and `event`, `schedule`, `tick`, `calls`,
  `played`, `fired`, `heard` and `state` on the test conversation.
- `console.py` — changed. Plugins get a stand-in home that prints what they do; `/event` and
  `/schedule` commands.
- `__main__.py`, `settings.py`, `models.py`, `server.py` — changed. Three settings (`HA_URL`,
  `HA_TOKEN`, `JARVIS_SATELLITE`); the link and the scheduler start and stop with the service; a
  request now carries which hub it came from and Home Assistant's note.

**Five more dummy plugins** (`jarvis-core/plugins/`), each with tests:
- `demo_home/` — "test the switch", "test a forbidden call".
- `demo_sound/` — "test the sound": say, play a clip, ask.
- `demo_ask_later/` — "test ask me later": the hub asks unasked ten seconds later.
- `demo_events/` — "test fire an event", "test event count"; counts alarms silently.
- `demo_schedule/` — once a minute, silently; "test schedule count".

**Home Assistant side:**
- `homeassistant/custom_components/jarvis_core/client.py`, `conversation.py` — changed. The
  integration sends which satellite spoke, and passes on the note Home Assistant attaches when the
  hub starts a conversation itself. `manifest.json` — version 0.2.0.
- `homeassistant/packages/hub_jarvis.yaml` — new. A test switch and a script that fires the test
  event.
- `homeassistant/media/jarvis_test_tune.wav`, `make_test_tune.py` — new. A four-second tune made
  from sine waves, and the script that makes it.
- `homeassistant/tests/test_jarvis_package.py` — new. Checks the names the test plugins rely on.

**Tests** (`jarvis-core/tests/`): `test_plugins_home.py` and `test_home.py` are new.

**Docs:**
- `docs/plugin-guide.md` — rewritten to cover sound, waiting, speaking unasked, the home,
  permissions, events and schedules, and how to test each.
- `docs/setup/home-assistant.md` — new section 17.
- `docs/setup/jarvis-core.md`, `jarvis-core/README.md`, `jarvis-core/.env.example`,
  `homeassistant/README.md`, `CLAUDE.md`.
- `docs/MILESTONES.md` — M9 `merged`, M9b `in review` with an "as built" note.
- `docs/milestones/M09-plugin-sdk.md` — status `merged`.

No satellite or robot firmware changed.

### What a plugin can now do

```toml
[home]
entities = ["light.desk"]
call = ["light.turn_off"]
listen = ["hub_alarm_started"]

[[schedule]]
name = "morning"
at = "07:30"
```

```python
async def run(jarvis, request):
    await jarvis.home.call("light.turn_off", "light.desk")
    await jarvis.say("Here is the first one.")
    await jarvis.play(CLIP)
    answer = await jarvis.ask("What song was that?")
```

### How speaking unasked works
A plugin started by a trigger is in a conversation: what it says is the reply. The first time it
calls `play` or `wait`, the reply is given, the conversation ends, and the plugin carries on by
itself. From then on its speech goes through Home Assistant's `assist_satellite.announce`, and a
question through `assist_satellite.start_conversation`.

When the hub asks a question that way, Home Assistant starts a brand new conversation for the
answer. To find the plugin that asked, Jarvis Core attaches a one-off marker to the question; Home
Assistant hands it back with the answer; the integration passes it on. That is why the integration
changed.

### Guard rails added
| Risk | What the platform does |
|---|---|
| A plugin touches a device it should not | Only what its manifest lists is allowed; the rest raises `NotAllowed`. `plugins` shows the list |
| A plugin talks over the reply it just gave | It waits for the hub to finish speaking before the next sound |
| A plugin on its own crashes | Logged; the hub says sorry; other plugins are unaffected |
| Home Assistant restarts | The event channel reconnects and subscribes again within seconds |
| A schedule was due while the service was off | Skipped, not run late |
| A schedule that runs too often | Refused under 30 seconds |
| The console changes the real house | It cannot: plugins get a stand-in there |

## How it connects to the rest of the project
- **Home Assistant → Jarvis Core** (M8) is unchanged in shape; two fields were added.
- **Jarvis Core → Home Assistant** is new. It uses the address and a long-lived token of a
  dedicated administrator user, `jarvis`, kept in the container's settings file.
- **Semantic events** (the four-layer design): plugins fire and listen for events and do not wire
  themselves to devices. `hub_alarm_started` and `hub_alarm_stopped` from M5 are available to them.
- **Speaker cap:** every sound is an announcement played by the hub's own media player, so hard
  rule 3 holds whatever a plugin plays.
- **Privacy:** what a plugin reads stays on the mini PC. Nothing new goes to Claude.
- **For M10:** alarms as a plugin needs events, a schedule and service calls: all here.
- **For M11:** the music game needs say, play, ask: `demo_sound` is that shape.
- **For M13:** proactive flows need the hub to ask first: `demo_ask_later`.

## How to deploy
1. **Back up.** Take a full Home Assistant backup. No firmware changes.
2. **Home Assistant:** section 17 of `docs/setup/home-assistant.md`, steps 17.1 to 17.5: the
   `jarvis` user and token, the hub's entity id, the test helpers, the test sound, and the three
   integration files. Restart Home Assistant.
3. **Container:** in its console,

       git -C /opt/SmartHomeHub fetch && git -C /opt/SmartHomeHub checkout milestone/M09b-plugin-home && git -C /opt/SmartHomeHub pull

   then step 17.6 (three settings lines) and steps 2 and 3 of "Updating" in
   `docs/setup/jarvis-core.md`.

**Pass: the status shows "Loaded 8 plugin(s)" and "Connected to Home Assistant; listening for 2
event type(s)".**

**Roll back:** `git -C /opt/SmartHomeHub checkout main` and the "Updating" steps. The updated
integration files work with the older service, so they can stay. Section 17.8 removes the rest.

After the PR is merged: `git -C /opt/SmartHomeHub checkout main && git -C /opt/SmartHomeHub pull`,
then the "Updating" steps.

## How to test
Claude cannot hear the hub. Pass criteria are in bold.

**In the console on the PC** (optional, before touching anything live)

1. `python -m jarvis_core console --no-claude`, then `test the switch`, `test the sound`, `yes`,
   `test fire an event`. **Pass: each prints what the home would have been asked to do, and the
   event comes back as "The test event arrived."**

**By voice, after deploying**

2. **Nothing broke.** A light command, a one-minute timer, a question, "test follow up", and "play
   the guessing game" for a round. **Pass: all as before.**
3. **Reading and changing the home.** "Hey Jarvis, test the switch." **Pass: "The test switch was
   off. I turned it on."**, and **Jarvis test switch** under Helpers is on. Say it again. **Pass:
   it goes off.**
4. **Permission.** "Hey Jarvis, test a forbidden call." **Pass: "That was refused, as it should
   be."**, and no light changed.
5. **Sound, then a question.** "Hey Jarvis, test the sound." **Pass: "Here is the test tune.", then
   the tune plays in full without the spoken line being cut off, then "Did you hear a tune?" and
   the ring turns blue by itself. Answer "yes": "Good. Sound works."** Note whether there is an
   awkward gap or overlap anywhere.
6. **The cap.** Repeat test 5 at full volume. **Pass: the tune is no louder than a spoken reply and
   does not distort.**
7. **The hub asks first.** "Hey Jarvis, test ask me later." **Pass: it confirms; about ten seconds
   later a chime and the question, with nobody having spoken; the ring turns blue; "yes" gets
   "Good. Asking first works."**
8. **Not answering.** Repeat test 7 and stay silent. **Pass: the ring goes back to idle by itself
   and a later command works.**
9. **Stop.** "Test the sound", and at the question say "stop". **Pass: "Okay, stopped."**
10. **An event from Jarvis Core.** "Hey Jarvis, test fire an event." **Pass: "Event fired.", then a
    few seconds later a chime and "The test event arrived."**
11. **An event from Home Assistant.** **Developer tools → Actions →**
    `script.jarvis_fire_test_event`. **Pass: a chime and "The test event arrived."**
12. **A real alarm is counted silently.** Ring a test alarm from the Alarms page and stop it. Then
    "Hey Jarvis, test event count." **Pass: the count of alarms went up by one, and nothing was
    said over the alarm.**
13. **The schedule.** Wait three minutes, then "Hey Jarvis, test schedule count." **Pass: it has
    run two or three times.** Ask again at once. **Pass: zero times.**
14. **Home Assistant restarts.** Restart Home Assistant. When it is back, repeat tests 3 and 11.
    **Pass: both work without restarting Jarvis Core.**
15. **Without the link.** In the container, put a `#` in front of the `HA_TOKEN` line and restart
    the service. "Test follow up" and "test the switch". **Pass: the first works; the second says
    "I could not reach the home just now."** Remove the `#` and restart.

Checks Claude ran:
- `pytest`: 573 passed (102 new): permissions, sound and speech order, the hub asking first, events,
  schedules, the loader's new checks, the five plugins, and the Home Assistant client against a
  stand-in server that speaks its HTTP and WebSocket interface.
- All eight plugins were played in the console.
- Home Assistant's satellite actions, WebSocket interface and permission rules were read from its
  source at 2026.11.3.
- A second agent was given only the guide and asked to build a plugin using the home, sound, an
  event and a schedule. See "The guide, tried out" below.
- Not run: anything against the real Home Assistant, and anything by voice.

### The guide, tried out
As in M9, a fresh agent was given only `docs/plugin-guide.md`, told not to read the platform's
code, and asked for a plugin that uses everything new: a sound quiz that dims a lamp, plays three
random clips and asks about each, restores the lamp, fires an event with the score, notes alarms
silently, and invites a game on a daily schedule if nobody has played for a week. It finished the
plugin with 38 passing tests. The plugin was thrown away; its report was the point. It found:

| Found | Fixed by |
|---|---|
| If the home was down, `play` failed only after the conversation had ended, so a plugin's apology was never heard. The `demo_sound` plugin had exactly this dead line | The home is now checked before leaving the conversation, so the apology is part of the reply |
| A plugin had no way to know the date or time | `jarvis.now()`, in the home's time zone, settable in tests |
| A lamp dimmed for a game stayed off if the user walked away | Documented `try`/`finally`, which runs when a plugin is dropped; the drop now happens on time instead of at the next request; `talk.abandon()` to test it |
| A schedule that asked a question started again the next day while still waiting | A schedule no longer overlaps itself |
| The stand-in home created an entity when a missing one was switched on | It no longer does, so a test can catch that mistake |
| `talk.failed` stayed false when a plugin crashed after leaving the conversation | It now covers both cases |
| One of the platform's own tests failed for any plugin that named a real entity | That test now applies to the `demo_` plugins only |
| The console showed nothing for a silent event or schedule, and could not set a state | It prints which plugins ran, and has `/set` |
| Gaps in the guide: apostrophes in triggers, how `tick` relates to downtime, the `later` helper, what `say` does when the hub is unreachable, how a schedule can tell an alarm is ringing | Each stated |

The corrected guide has not been tried by another fresh agent.

## Deviations from the plan
- **The `jarvis` user is an administrator** (Will's decision during the build). The plan was a
  non-admin user. Home Assistant only lets an administrator listen for or fire custom events;
  reading its source showed this before any code depended on it.
- **Service calls and states use HTTP; only events use the WebSocket.** The plan said one
  connection. This is less code and each call fails by itself.
- **`wait` was added.** It was not in the plan. It is what lets a plugin speak later without a
  schedule, and it is how "the hub asks first" is tested without one.
- **The console got a stand-in home,** so it can never change the real house.
- **`jarvis.now()` was added,** after the guide trial showed plugins had no clock they could test
  against.
- **The integration changed** (two fields). The plan had no integration change; routing a spoken
  answer back to the right plugin needs it.

## Known limitations / follow-ups
- **Nothing here has run against the real Home Assistant.** The client is tested against a stand-in
  built from Home Assistant's source. The three things most likely to need a fix: how long the hub
  takes to go idle after a reply (tests 5 and 7 show a gap or an overlap), whether the marker comes
  back with the answer (test 7), and the media id for the uploaded tune (test 5).
- **The token is an administrator's.** Anyone who can read `/etc/jarvis-core.env` in the container
  can do anything in Home Assistant. The file is readable by root only.
- **Plugins are trusted code** and can ask for any permission in their manifest. The manifest makes
  it visible; a person still has to read it before merging a plugin.
- **One default hub** speaks for events and schedules. With several hubs there is no way yet to
  choose.
- **A plugin cannot be interrupted mid-clip** in a way it can see, and cannot play and listen at
  once.
- **Schedules are `at` and `every` only:** no weekdays, no "sunset".
- **`every` restarts its count** when the service restarts or a plugin file is edited.
- **A wait is lost on restart.** A plugin waiting ten minutes when the service restarts never
  continues, and anything it meant to put back in a `finally` is not put back.
- **Once a plugin is speaking on its own, it is not told if its words went unheard.** The failure
  is logged.
- **The test schedule runs every minute for ever.** It is silent and cheap; delete
  `plugins/demo_schedule` when it is no longer wanted.
- **Home Assistant state is read on demand.** A plugin cannot yet be told when one entity changes,
  except through an event someone fires.
