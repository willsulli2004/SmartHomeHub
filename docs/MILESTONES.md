# Smart Home Hub — Milestones

Status values: `planned` · `in progress` · `in review` · `merged` · `dropped`.
Each milestone gets a doc in `docs/milestones/` when it is done (see CLAUDE.md).

## Overview

### Phase A — CpE417 demo (due December 1st, 2026)
| # | Milestone | Target | Status |
|---|---|---|---|
| M0 | Repo and workflow | Nov 20 | merged |
| M1 | Home Assistant on Proxmox | Nov 21 | merged |
| M2 | ESPHome satellite base | Nov 23 | merged |
| M3 | Satellite controls and feedback | Nov 24 | merged |
| M4 | Core voice | Nov 25 | merged |
| M5 | Alarms | Nov 27 | merged |
| M6 | Robot link and local server | Nov 29 | merged |
| M6b | Robot firmware | Nov 29 | merged |
| M6c | Robot navigation | Nov 30 | merged |
| M6d | Offline demo mode | Nov 30 | dropped |
| M7 | Report and wrap-up | Dec 10 | merged |

Target dates are a plan, not promises. Thanksgiving is November 26th. If Phase A slips, cut from M3's
extras and M6's analytics before cutting alarms or the robot link.

### Phase B — Jarvis platform (after December 1st)
| # | Milestone | Status |
|---|---|---|
| M8 | Jarvis Core | merged |
| M8b | Timer state for other devices | in review |
| M9 | Plugin SDK: conversations | in review |
| M9b | Plugin SDK: the home | planned |
| M10 | Alarms become a plugin | planned |
| M11 | Music and "guess the song" | planned |
| M12 | Sports plugin | planned |
| M13 | Proactive flows | planned |
| M14 | ChatGPT route for family | planned |
| later | A self-managing home: see "Where Phase B is heading" | not planned yet |

---

## Phase A

### M0 — Repo and workflow
**Goal:** a clean repo and a repeatable backup → update → test routine before any feature work.
- **Repo setup:**
  - `.gitignore` covering secrets, `.venv/`, ESPHome build output, `__pycache__/`, IDE files.
  - The repo layout from CLAUDE.md.
  - `firmware/satellite/secrets.example.yaml`.
  - Legacy Arduino tests in `tests/hardware/` (already copied in the initial commit).
- **Tooling:** ESPHome CLI installed in `.venv` (Python 3.12, version pinned in `requirements-dev.txt`);
  `gh` authenticated for PRs.
- **Deploy docs:** the backup/rollback routine written up in `docs/setup/deploy.md`, including git tags
  for firmware versions (`sat-hub-vN`).
- **Done when:** a test PR can be opened and merged, and the deploy doc is reviewed.

### M1 — Home Assistant on Proxmox
**Goal:** Home Assistant running on the mini PC with everything the satellite needs.
- **Install:** Home Assistant OS as a VM on Proxmox, with a fixed IP (DHCP reservation) and automatic
  backups.
- **Add-ons:** Mosquitto broker (with users for the hub, the robot and services), Whisper, Piper.
- **Voice:** an Assist pipeline using Whisper and Piper.
- **Docs:** setup guide `docs/setup/home-assistant.md`. Will does the install; Claude writes the guide
  and documents what was done. (Home Assistant OS was already running when M1 started, so the guide
  records the existing VM and covers the remaining setup.)
- **Done when:** HA is reachable on the network, a typed and a spoken test command work in HA's own
  Assist dialog, MQTT accepts a test publish/subscribe, and a backup exists.

### M2 — ESPHome satellite base
**Goal:** the satellite runs ESPHome, talks to HA, and updates over Wi-Fi from now on.
- **Hardware config:** board config for the N16R8 (octal PSRAM, 16MB flash), Wi-Fi, HA API with
  encryption, OTA with a password.
- **Audio:** the mic on its own I2S bus and the DAC/amp on another, at the levels proven in the Arduino
  tests. The speaker cap from hard rule 3 is enforced and verified.
- **Voice:** on-device wake word "Hey Jarvis" plus the voice assistant connected to the M1 pipeline.
- **Mute (software):** GPIO45 latching button. While muted, wake word detection stops and no audio
  leaves the device.
- **First flash** over USB; every later update goes OTA. Tag `sat-hub-v1`.
- **Done when:**
  - "Hey Jarvis, what time is it?" gets a spoken answer.
  - Mute blocks the wake word.
  - A second build goes on over OTA.
  - Rolling back to `sat-hub-v1` works.

### M3 — Satellite controls and feedback
**Goal:** the satellite feels like a finished device.
- **LED states:** idle, listening, thinking, speaking, muted, timer/alarm ringing, error. Brightness is
  capped for the strip's current budget.
- **Encoder:** a custom ESPHome external component (C++) for the seesaw. Rotation changes volume by 2%
  per click, and the press stops a timer/alarm or the current response. The encoder's pixel shows status.
  **Enclosure limit (found in M2):** the current enclosure gives no way to press the knob, so M3
  delivers rotation only. The press comes back when the enclosure is changed.
- **HA entities:** volume, mute state and LED brightness exposed in Home Assistant.
- **Sounds:** short feedback tones for volume changes and mute on/off.
- **Amp MUTE on GPIO4:** cleared by Will's measurement, built in M3, wired and working. It removes the
  idle hum.
- **Done when:** every state shows correctly, the knob and HA volume stay in sync, and the cap holds at
  100%.

### M4 — Core voice
**Goal:** the everyday assistant basics work.
- **Device control:** HA's built-in commands, on real devices or test helpers.
- **Timers:** set, cancel and check timers. They ring on the satellite with the LED state, and stop by
  voice ("stop" or the wake word), by turning the knob, or after five minutes.
- **Questions:** answered by Claude through HA's Anthropic integration, with local handling of commands
  preferred. Responses are short and written for speech.
- **Done when:**
  - device commands, timers and a general question each work by voice
  - device commands still work with the internet unplugged
  - questions fail gracefully with the internet unplugged

### M5 — Alarms
**Goal:** the CpE417 alarm feature on the hub side.
- **Alarm data:** stored in Home Assistant (helpers), so both voice and the app can set them. An
  Alarms dashboard in the app sets and changes alarms (moved here from M6 during M5 testing).
  Five alarm slots; each alarm fires once.
- **Voice commands:** "set an alarm for 7 AM", "cancel my alarm", "when is my alarm".
- **Settings in the app:** ringing volumes, colours and timeouts for timers and alarms are Home
  Assistant entities, not firmware values.
- **When an alarm fires:**
  - it rings on the satellite (loud, repeating, within the cap) with the LED alarm state
  - it publishes `hub/alarm/start` with an `alarm_id`
- **Stopping:** by turning the knob, by voice, by `alarmbot/caught`, or by a timeout. Every stop
  publishes `hub/alarm/stop` with the reason.
- **Robot-independent:** the alarm works the same when the robot is offline.
- **Known risk:** the wake word may not hear "stop" over a loud alarm without echo cancellation, so the
  knob press is the guaranteed stop.
  **Decided in M5:** the knob cannot be pressed in the current enclosure, so turning it either way
  is the guaranteed stop. The mute button does not stop an alarm.
- **Done when:** an alarm set by voice fires on time, every stop path works, and the MQTT messages appear
  on the broker.

### M6 — Robot link and local server
**Note:** the alarm robot (Runaway Chase Bot) is a separate ESP32 node being built in parallel by its own
agent. Its design is discussed separately; this milestone covers only how the hub and robot connect.
- **Broker:** Mosquitto inside Home Assistant is the only broker. Nothing goes to a public cloud.
- **Robot setup guide:** `docs/robot-integration.md` brings any robot online easily:
  - broker address and credentials
  - the topic list and message formats (the MQTT contract)
  - delivery guarantees and online/offline status
  - the connection order
  - a bring-up checklist
- **Mock robot:** `tools/mock-robot/` behaves like the robot on the broker, so the hub side can be tested
  without the real robot.
- **Alarm analytics service:** `services/alarm-analytics/`, running in its own container on Proxmox. It:
  - filters IMU and distance readings to reject false catches
  - computes time-to-catch and distance traveled
  - keeps rolling 7-day averages of wake-up delay
  - flags low battery from the voltage trend
  - publishes results to HA through MQTT discovery
- **Home Assistant dashboard:** live robot status and battery, wake-up history charts (alarm setting was
  built in M5).
- **Done when:** a full alarm → chase → caught → stop cycle works with the mock robot, the dashboard
  updates, and the guide is ready for the robot agent.

**MQTT contract.** `docs/robot-integration.md` is now the reference and has every field. In short
(payloads are JSON, timestamps ISO 8601 UTC):

| Topic | Direction | QoS / retain | Payload |
|---|---|---|---|
| `hub/alarm/schedule` | hub → robot | 1 / retained | `{"alarms", "next_epoch", "next", "ts"}` (added in M6, so a sleeping robot knows when to wake) |
| `hub/alarm/start` | hub → robot | 1 / no | `{"alarm_id", "ts"}` |
| `hub/alarm/stop` | hub → robot | 1 / no | `{"alarm_id", "reason": "caught\|user\|timeout", "ts"}` |
| `alarmbot/status` | robot → all | 1 / retained | `{"state": "online"}`; Last Will (sent automatically on disconnect): `{"state": "offline"}` |
| `alarmbot/state` | robot → all | 1 / retained | `{"state": "idle\|fleeing\|caught\|error", "ts"}` |
| `alarmbot/telemetry` | robot → all | 0 / no | `{"alarm_id", "ts_ms", "state", "battery_v", "odom_m", "speed_mps", "pitch_deg", "lifted", "nearest_cm", "bearing_deg"}` |
| `alarmbot/caught` | robot → hub | 1 / no | `{"alarm_id", "ts", "chase_ms", "distance_m"}` |

### M6b — Robot firmware
**Goal:** the real robot connects and runs the alarm → chase → caught → stop cycle. Added on
November 27th, 2026, when Will moved the robot's firmware into this repo.
- **Firmware** (`firmware/robot/AlarmBot/`): Wi-Fi, MQTT, the state machine from the robot guide,
  lift detection from the IMU, a simple reactive chase using the LiDAR, odometry, a stall check.
- **Build tool** (`firmware/robot/robot.py`): compile, upload over USB, update over Wi-Fi, with
  settings from a gitignored `.env`.
- **Navigation guide** (`docs/robot-navigation.md`): how it drives now and how to refine it.
- **Not included:** deep sleep, and fleeing from the person specifically.
- **Done when:** the bring-up checklist in `docs/robot-integration.md` passes through step 12.

### M6c — Robot navigation
**Goal:** the robot runs away with purpose instead of wandering. Asked for by Will on November
28th, 2026 after the first floor runs: it avoided walls but drifted in slow circles.
- **Stage A, see what it sees:** scans streamed over Wi-Fi, a browser viewer (`robot.py view`) with
  recording, position tracking from the encoders and gyro, and a LiDAR test.
- **Stage B, get away from the start:** steer for the best gap using the whole scan, favour gaps
  that lead away from where it started and from where it has been, hold a heading with the gyro,
  speed scaled to the room ahead with the cap raised to 80%.
- **Stage C, avoid people:** find narrow moving clusters (legs), track the best one, and prefer
  gaps away from it. Tuned on recordings from stage A.
- **Done when:** from a start beside the bed it ends up across the room without circling, and
  moves away from a person walking towards it.
- **Closed short of that on November 30th, 2026 (Will's decision):** stage A works, stage B drives
  but needs calibrating, stage C was not built. The rest is in the backlog.

### M6d — Offline demo mode
**Dropped on November 30th, 2026 (Will's decision).** It was built as firmware 0.7.0 and compiled,
but the demo was over before it was needed, so its pull request (#13) was closed without merging.
The work is kept on the branch `milestone/M06d-demo-mode`; it was never confirmed on the hub. The
plan below is kept as written.

**Goal:** show the hub off at school with no home network: no Wi-Fi, no Home Assistant and no
laptop. Asked for by Will on November 30th, 2026 for a demo to his teacher on December 1st.
- **Getting in:** away from home the hub can't join its Wi-Fi, so it opens its existing recovery
  hotspot ("Sat-Hub Fallback", password from secrets). A phone joins the hotspot and opens the hub's
  page at `192.168.4.1`. The page offers Demo mode alongside the existing Wi-Fi setup; choosing demo
  never changes the saved Wi-Fi details.
- **Demo page:** ESPHome's built-in web server. It is also reachable on the home network, so the demo
  can be rehearsed at home.
  - **LED ring:** on/off, colour, brightness and a few effects, all within the 80% current cap.
  - **Sounds:** one button per saved sound, 3–5 short clips built into the firmware like the alarm
    sounds: for example a greeting and a sample alarm announcement in the Piper voice (made at home
    ahead of time), plus a short royalty-free music clip to show off the speaker. They play through
    the media player, so the speaker cap holds and the volume knob works.
  - **Wake word:** "Hey Jarvis" runs on the hub alone. A detection shows the listening colour, plays a
    short reply sound and bumps a detection counter on the page. While offline it must not try to
    reach Home Assistant or show the error state.
  - **Mic:** the live mic level is shown on the page.
  - **Mute button:** still blocks the wake word and shows the muted colour.
- **Not included:** speech-to-text, text-to-speech and typed speech (they need Home Assistant with
  Whisper and Piper), the robot, and any change to the home setup.
- **Check at plan time:**
  - how ESPHome's captive portal and web server share the hotspot page
  - how long the hub waits before opening the hotspot
  - how much flash the clips take (use FLAC if the app partition is tight)
- **If time runs short:** cut the LED effects and the detection counter first. LED control and the
  sounds are the core of the demo.
- **Done when:**
  - with the home Wi-Fi out of reach, a phone joins the hotspot and the demo page loads
  - the LED controls, every sound, the wake word response and the mute button all work from the page
  - back home, the hub rejoins the Wi-Fi by itself, and the voice assistant, alarms and Home Assistant
    work as before

### M7 — Report and wrap-up
**Goal:** the material for the CpE417 report, due December 10th, 2026. This was "Demo hardening
and report"; on November 30th Will removed the demo parts (the demo script, the failure-case runs
and "three clean demo runs"), because the live demo was done and the rest is shown in use at home.
- **Report material** in `docs/report/`: architecture diagram, data flow, milestone summaries,
  test results, including what was left unfinished.
- **Housekeeping:** milestone statuses brought up to date.
- **Done when:** Will has what he needs to write the report.

---

## Phase B

### M8 — Jarvis Core
- **Service:** a Python service in `jarvis-core/`, plus a small HA custom integration that registers it as
  the conversation agent.
- **Routing order:**
  1. active plugin session
  2. plugin trigger
  3. HA's built-in commands
  4. LLM fallback
- **Follow-ups:** supports continued conversations, so plugins can ask follow-up questions and HA's
  "start conversation" action works.
- **Text console:** test conversations by typing.
- **As built (December 1st, 2026):**
  - Jarvis Core calls Claude itself (Will's decision), so it owns the prompt, the conversation
    history and the choice of agent. The agent is a swappable part; there is one so far.
  - Step 3 runs inside Home Assistant, in the integration, so a timer still belongs to the
    satellite that asked. Jarvis Core answers "your turn" and is asked again only if Home
    Assistant does not recognise the request.
  - Plugins do not exist until M9, so steps 1 and 2 are proved by one built-in test conversation
    ("test follow up").
  - With Jarvis Core stopped, commands, timers and alarms still work.

### Where Phase B is heading
Will's goal for Jarvis Core, stated on December 1st, 2026: a home that looks after itself. It
should notice and diagnose problems, propose the fix, and act once Will says to; and it should be
able to build automations and plugins. None of this is planned as milestones yet. What it will need:
- **More than one agent,** chosen per task: answering, diagnosing, drafting. M8's `agents/` folder
  and `Router._choose_agent` are where they go.
- **Claude seeing the home's state and proposing changes.** Today it sees neither, under the
  project's privacy rule. Sending device states or logs to Claude is a change to that rule, for
  Will to decide, feature by feature.
- **Approval before action:** a proposal is spoken or shown, and nothing changes until Will agrees.
  M9's follow-up questions are the mechanism.
- **A safe way to add what it writes:** generated automations and plugins reviewed before they run.

### M8b — Timer state for other devices
Added on December 12th, 2026 (Will's decision), so that his LED grid display, a separate project, can
show a countdown for the hub's voice timers. Until now a running timer was visible nowhere.
- **Satellite:** on every timer change (started, paused or resumed, cancelled, finished) it sends
  Home Assistant the event `esphome.hub_timers_changed` with its full timer list.
- **Home Assistant:** a new package, `hub_timers.yaml`, keeps the list in `sensor.hub_timers` and
  publishes the retained MQTT message `hub/timer/state`, with a `ringing` flag for a finished timer.
- **Not in this milestone:** a countdown on the hub's own LED ring (still in the backlog), and any
  change to how timers are set or how they ring.

### M9 — Plugin SDK: conversations
Split in two on December 1st, 2026 (Will's decision): this half needs nothing new on the live
system, and each half is testable alone.
- **Format:** a plugin is a folder with a manifest (`plugin.toml`) and a Python file (`plugin.py`).
- **SDK functions:** `say`, `ask` and helpers for numbers, yes/no and choices; persistent state;
  seeded chance for games.
- **Developer tools:** hot reload, a test harness, a `plugins` check command, plugins in the console.
- **Safety:** a plugin whose trigger would take over an everyday command is refused; "stop" always
  ends a plugin; a plugin that crashes or hangs is cut off without affecting the rest.
- **Plugins:** dummy test plugins only (Will's decision). Real plugins are games and other long
  back-and-forth conversations, built later.
- **Guide:** `docs/plugin-guide.md`, complete enough to hand to another agent to build plugins from.

### M9b — Plugin SDK: the home
- **Home Assistant link:** Jarvis Core gets Home Assistant's address and a long-lived access token
  (in its settings file), so plugins can call a service and read a state.
- **SDK functions:** `play_media` on the hub, speaking without being asked, a scheduler, and firing
  and listening for semantic events such as `hub_alarm_started`.
- **Plugins:** dummy test plugins for each of those. The guide grows to cover them.
- **Privacy:** what a plugin reads about the home stays on the mini PC; nothing new goes to Claude.

### M10 — Alarms become a plugin
- Move the M5 alarm logic onto the plugin platform without changing the MQTT contract. This proves the
  SDK on a real feature.

### M11 — Music and "guess the song"
- **Music library:** set up a library source (to be decided) through Music Assistant.
- **Game plugin:**
  1. play a random clip
  2. ask for the song
  3. fuzzy-match the answer against the title and artist
  4. keep score, with multiple rounds

### M12 — Sports plugin
- **Heads-up:** announcements before your teams' games.
- **"Keep me updated":** subscribes to a game and announces score changes until it ends or you say stop.

### M13 — Proactive flows
- **Calendar + traffic:** a heads-up on when to leave, using a poll-and-compare pattern.
- **Arrival welcome:** a greeting with a follow-up question when you get home.

### M14 — ChatGPT route for family
- The "ask ___" trigger routes general questions to ChatGPT for family members.

---

## Backlog
- Failure cases never run as a set (cut from M7): broker restart and a Wi-Fi drop mid-alarm on the
  real system; robot offline and a false catch on the real robot instead of the mock
- Robot driving, left over from M6c (details in `docs/milestones/M06c-robot-navigation.md`):
  - confirm the gyro and wheel-sensor directions by hand (test B2), then run tests B3 to B9
  - calibrate distance (`cal`) and tune the steering numbers in `config.h`
  - stage C: notice and avoid a person while moving
  - move the robot's tunable numbers into the app (navigation guide, step 6)
- Demo mode: the satellite opens its own hotspot and serves a simple web page for showing off features
  from a phone, without the home network (asked for during M2). Built as M6d and dropped unmerged;
  the branch `milestone/M06d-demo-mode` has it
- Cut from M3 to protect the December 1st deadline:
  - feedback tones for volume changes and mute
  - the encoder's own status light
  - LED brightness control in Home Assistant
  - the encoder press (needs a new enclosure)
  - removing and testing the three unproven M2 measures (LED frame re-send, 500 ms ring delay,
    lowered DAC pin drive)
- Web search for Claude's answers: a switch in Home Assistant's Anthropic integration, left off in M4
  (see section 13.4 of the Home Assistant setup guide)
- A countdown on the LED ring while a timer runs (since M8b the satellite reports its timers, so
  the data for it exists)
- More settings in the app: the other status colours (listening, thinking, speaking), the silence
  between ring repeats, and a choice of ring sound
- Snooze, repeating alarms, and more than five alarms
- Custom wake word (train a model for the hub's own name)
- Automatic deploy on merge via the mini PC over Tailscale
- Echo cancellation and ducking
- Music streaming improvements
- Enclosure with diffused LEDs
- Camera with a local vision model
- More satellites around the house

## Decisions
- **Satellite firmware:** ESPHome plus custom C++ components; the deep customization lives in
  Jarvis Core (Python).
- **Updates:** OTA, using the backup → update → test routine. Claude compiles; Will flashes.
- **Home Assistant:** HAOS as a VM on Proxmox on the mini PC.
- **Robot traffic:** the MQTT broker is local (Mosquitto in HA). The robot dashboard is a Home Assistant
  dashboard.
- **Wake word:** "Hey Jarvis" for now.
- **Camera:** out of scope; camera data never leaves the home.
- **Questions:** may go to the Claude API as text only.
- **Plugins:** written in Python.
- **CpE417 "cloud" part:** the self-hosted Mosquitto broker is accepted (Will, November 27th, 2026).
- **Catches:** Home Assistant trusts the robot's `caught` report at once; the analytics service marks
  a catch as suspicious afterwards. A stopped service never leaves an alarm ringing.
- **Robot code:** lives in this repo under `firmware/robot/` (Will, November 27th, 2026), so it has
  the same git history and update-over-Wi-Fi routine as the hub. The original test sketches were
  copied from Will's Arduino folder into `firmware/robot/tests/`.

## Open questions
- The robot's gear ratio, IMU axis mapping and LiDAR front offset are still to be measured (they
  decide its odometry, pitch and bearing).
- Music library source (decide at M11).
