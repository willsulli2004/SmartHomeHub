# Milestone summaries

The project was built one milestone at a time. Each had a written plan confirmed before any code, its
own git branch and pull request, a checklist run on the hardware, and a doc in `docs/milestones/`
recording what was built and what was found. Those docs are the full record; this is the short form.

| # | Milestone | Outcome |
|---|---|---|
| M0 | Repo and workflow | Done |
| M1 | Home Assistant on Proxmox | Done |
| M2 | ESPHome satellite base | Done, after a hardware rebuild |
| M3 | Satellite controls and feedback | Done, with extras cut to protect the deadline |
| M4 | Core voice | Done |
| M5 | Alarms | Done |
| M6 | Robot link and local server | Done |
| M6b | Robot firmware | Done |
| M6c | Robot navigation | Closed short of its goal: the driving needs calibrating |
| M6d | Offline demo mode | Built, then dropped unmerged |
| M7 | Report and wrap-up | This material |

## M0 — Repo and workflow
**Goal:** a clean repository and a repeatable backup, update, test routine before any feature work.

**Built:** the folder layout, a `.gitignore` that keeps secrets out, a pinned ESPHome version so any
tagged firmware can be rebuilt with the same compiler, and the deploy guide: back up, tag the running
firmware, update over Wi-Fi, test, roll back if needed.

## M1 — Home Assistant on Proxmox
**Goal:** Home Assistant on the mini PC with everything the satellite needs.

**Built:** a setup guide for the Home Assistant virtual machine: a fixed address, automatic backups
plus a weekly Proxmox backup, the Mosquitto broker with separate logins for the hub, the robot and
services, and a voice pipeline using Whisper and Piper.

**Found:** Home Assistant was already installed, so the guide documents the existing machine. This
install serves its page on port 80, not the usual 8123.

## M2 — ESPHome satellite base
**Goal:** the satellite runs ESPHome, talks to Home Assistant, and updates over Wi-Fi.

**Built:** the board configuration, microphone and speaker on separate I2S buses, the on-device wake
word, the voice assistant link, the speaker level cap, and the mute button.

**Found, and what was done:**
- **The hub was rebuilt with a new ESP32** part-way through, and some pins moved.
- **Microphone gain.** The gain proven in open-air tests (32 times) clipped inside the assembled hub
  and made the wake word go deaf after the hub spoke. It was lowered to 4 times, with a level sensor
  added to tune it.
- **The speaker cap is not a simple "50%".** ESPHome's volume is in decibels, so the cap was worked
  out from its source code: a maximum of 0.87 on its scale gives just under half of full output.
- **The LED strip needed different signal timings** from ESPHome's defaults, and must always be
  driven or its data line picks up noise from the audio signals beside it.
- **The mute button moved off GPIO45,** a pin the chip reads at power-up, to an ordinary pin.
- **An idle hum** from the speaker could not be fixed in firmware and was left for M3.

## M3 — Satellite controls and feedback
**Goal:** the satellite feels like a finished device.

**Built:** a custom ESPHome component in C++ for the rotary encoder (2% volume per click), a white
arc on the ring showing the volume, the status colours, and control of the amplifier's MUTE pin so it
is silent when nothing plays.

**Found:**
- **The amp mute removed the idle hum** with no reply losing its first word.
- **The LEDs freezing on their last colour** was traced to their power supply, not the firmware: it
  stopped when the two 5 V converters were swapped. The likely cause is the LED supply sitting high
  enough that the ESP32's 3.3 V data signal was only just readable.
- **The knob cannot be pressed** in the current enclosure, so only rotation is used.

**Cut to protect the deadline:** feedback tones, the encoder's own light, LED brightness control in
the app.

## M4 — Core voice
**Goal:** device commands, timers and general questions by voice.

**Built:** timers that ring on the satellite with a circling purple light, a second on-device word
("stop") that only listens while ringing, and questions answered by Claude through Home Assistant's
Anthropic integration with local commands tried first.

**Found:** general questions failed at first because the Claude conversation agent had not been set
up in Home Assistant. Answers were then too long for speech, so the prompt was tightened to one or
two short sentences.

## M5 — Alarms
**Goal:** the CpE417 alarm on the hub side: fires on time, rings, tells the robot, and can be stopped
several ways, each reported over MQTT.

**Built:** a Home Assistant package with five alarm slots, spoken commands to set, cancel and ask
about alarms, the start and stop logic with a reason for every stop, an Alarms dashboard, and ring
settings (volumes, colours, timeouts) as entities in the app. 153 automated checks of the phrases and
the time handling, using Home Assistant's own sentence matcher.

**Found:**
- **"Set an alarm for 3:10PM" went to Claude,** which said it could not set alarms. The phrase file
  had listed exact ways of writing a time. It now hands over whatever was said, and a script works
  out the time.
- **Two files with the same name** (one for the firmware, one for Home Assistant) led to the wrong
  one being pasted into Home Assistant. The Home Assistant files were renamed.
- **Setting alarms from the app** and **settings in the app instead of the firmware** were both
  asked for during this milestone and became project rules.

## M6 — Robot link and local server
**Goal:** a full alarm, chase, caught, stop cycle against a mock robot, a dashboard, and a guide
complete enough to bring a real robot online.

**Built:** the MQTT contract and robot guide (`docs/robot-integration.md`), a mock robot with five
scenarios (catch, never caught, bump, low battery, offline), the alarm analytics service with its
history database and 16 Home Assistant entities, a Robot page on the dashboard, and a guide for
running the service in its own Proxmox container.

**Found:** the service's first real run crashed. The MQTT library delivers messages on its own
thread, and the database only accepts the thread that opened it. Every test had called the logic
directly, so none had crossed threads. The service now queues what arrives and handles it on one
thread, with a test that reproduces the crash.

## M6b — Robot firmware
**Goal:** the real robot connects and runs the cycle. Added when the robot was ready with no
networking code.

**Built:** the robot's firmware (Wi-Fi, MQTT with a Last Will, the idle, fleeing, caught, error
states, lift detection from the IMU, LiDAR obstacle avoidance, odometry, a stall check), a tool to
build and upload it over USB or Wi-Fi with settings from a gitignored file, and a console over Wi-Fi.

**Found:**
- **The alarm took about 20 seconds to stop after a catch.** The MQTT client's queued sending let
  out roughly one message a second, and telemetry was ahead of the `caught` message in the queue.
  Sending moved to a separate task with urgent messages first. In the robot's own log the
  `caught` message now goes out about a second after the lift; the time for the alarm itself to
  stop was not measured again.
- **Updates over Wi-Fi** failed through the Arduino tool and work by calling the upload program
  directly.

## M6c — Robot navigation
**Goal:** the robot runs away with purpose: away from where it started, not in circles, and away
from the person chasing it.

**Built:**
- **Stage A:** the robot streams its LiDAR scan over Wi-Fi and a browser page draws it live, with
  recording. This was used to correct the LiDAR's front direction, which was 90° out.
- **Stage B:** steering that scores all 72 directions, tracks its own position, holds a heading with
  the gyro, and rests when far from the start. The speed cap was raised from 50% to 80%.
- **Stage C** (noticing a person while moving) was not built.

**Found, from three recordings:**
1. The two motors were on each other's driver channels, so every turn came out mirrored and the
   robot spun on the spot.
2. A first fix (reversing both motors) was wrong: it made the robot drive straight but backward.
3. The wheel sensors counted forward as backward, and an automatic check of the gyro's direction
   had been fooled by wheels spinning in the air, so the robot's idea of its own position was a
   mirror image of the room.

**Where it ended:** all three were corrected in the firmware, but the last correction was not
confirmed on the robot before the milestone was closed. The robot connects to the hub and the alarm
cycle works; driving across a room with purpose is unproven.

## M6d — Offline demo mode
**Goal:** show the hub at school with no home network, from a page the hub serves on its own
hotspot.

**Built:** a firmware build (0.7.0) with a built-in web page, LED and sound controls, and a wake word
that answers on the device. It compiled; it was never confirmed on the hub.

**Dropped:** the demo took place before it was needed, so the pull request was closed without
merging. The work is kept on the branch `milestone/M06d-demo-mode`.

## M7 — Report and wrap-up
**Goal:** the material for the report. Originally "demo hardening and report"; the demo parts were
removed once the demo was over.

**Built:** this folder, and the milestone list brought up to date.

## What was learned along the way
- **Test the thing the way it will run.** The analytics crash and the robot's 20-second delay both
  passed every test and failed on first real use, because the tests did not cross threads or use a
  real connection.
- **Measure before fixing.** The LED freeze survived several firmware "fixes" and was a power supply
  problem. The robot's spinning was only understood once its own data was recorded and compared with
  what the LiDAR saw; the first guess from that data was still half wrong.
- **Bench values do not survive assembly.** The microphone gain that worked in open air clipped
  inside the enclosure.
- **A written contract lets two halves be built apart.** The hub side was finished against a mock
  robot before the robot's firmware existed, and the real robot connected with no change to the hub.
- **Keep settings out of the firmware.** Anything adjusted during testing (volumes, colours,
  timeouts) became much quicker to tune once it lived in the app.
