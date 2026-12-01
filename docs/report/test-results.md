# Test results

Two kinds of testing were used, and they prove different things.

- **Automated checks** run on the PC with no hardware. They prove the logic: phrases, time handling,
  the alarm cycle against a mock robot, the analytics.
- **Hardware checklists** were run by Will on the real devices, one per milestone. They prove what
  can only be heard, seen or picked up. The results below are as Will reported them; the milestone
  docs in `docs/milestones/` have each checklist in full.

## Automated checks
All 254 pass (`.\.venv\Scripts\python.exe -m pytest`, November 30th, 2026).

| Area | Checks | What they cover |
|---|---|---|
| Home Assistant config | 159 | Alarm phrases matched with `hassil`, Home Assistant's own matcher, written the way speech-to-text writes them; the spoken-time parser; slot handling; the spoken replies; the dashboards naming real entities; the robot package |
| Alarm analytics | 61 | Time to catch, distance, wake-up delay, real versus suspicious catches, battery; whole alarms with the mock robot through an in-memory broker; messages arriving from another thread |
| Mock robot | 17 | The robot's states and its five scenarios |
| Robot PC tools | 17 | Settings handling and the LiDAR viewer |

Compile checks, with placeholder secrets:
- **Satellite firmware:** `esphome compile` succeeds: 1.59 MB, 20% of its firmware slot.
- **Robot firmware:** `robot.py compile --example` succeeds with no warnings, using 37% of its
  firmware slot.

What the automated checks do not cover: the satellite firmware's behaviour, the robot firmware's
behaviour, and a real connection to the broker.

## Hardware results by milestone

| Milestone | Result | Notes |
|---|---|---|
| M1 Home Assistant | Passed | Home Assistant reachable, typed and spoken commands in its own Assist dialog, MQTT publish and subscribe, a backup |
| M2 Satellite base | Passed | Wake word from across the room, spoken answers, mute blocks the wake word, 100% volume check, update over Wi-Fi, rollback to an earlier tag |
| M3 Controls | Passed | Knob changes volume in the right direction, status colours, no hum when idle, no reply with its first word cut off |
| M4 Core voice | Passed | Device commands, timers that ring and stop, general questions answered by Claude |
| M5 Alarms | Passed | Alarms set by voice and from the app, ringing on time, every stop path, MQTT messages on the broker |
| M6 Robot link | Passed | The analytics service running in its container, the Robot page updating, a real catch marked `real` (confirmed by Will on November 30th) |
| M6b Robot firmware | Passed | The robot connects, runs when the alarm rings, and picking it up stops the alarm; update and console over Wi-Fi. The stop time after the delay fix was not measured |
| M6c Robot navigation | Partly | The LiDAR viewer works and was used to set the LiDAR's front. Purposeful driving is not proven |

### Problems the hardware tests found
Each was fixed on the same branch and re-tested, unless noted.

| Milestone | Problem | Cause | Fix |
|---|---|---|---|
| M2 | Wake word went deaf after the hub spoke | Microphone gain clipping inside the enclosure | Gain lowered from 32 times to 4 times |
| M2 | LED strip ignored the firmware | Signal timings | Timings from the Adafruit NeoPixel library |
| M2, M3 | LEDs froze on their last colour after a reply | The LEDs' power supply, not the firmware | The two 5 V converters swapped |
| M2, M3 | Speaker hummed when idle | The amplifier amplifying noise with nothing playing | Amp muted through its MUTE pin when idle |
| M3 | Knob turned the volume the wrong way | Encoder direction | An `inverted` setting |
| M4 | General questions got "Sorry, I couldn't understand that" | The Claude agent was not yet set up in Home Assistant | Set-up steps added to the guide |
| M4 | Answers too long to listen to | Prompt | One or two short sentences |
| M5 | Home Assistant rejected the alarm package | The firmware file of the same name had been pasted instead | Home Assistant files renamed |
| M5 | "Set an alarm for 3:10PM" went to Claude | The phrase file listed exact time formats | Any wording is handed to a time parser |
| M6 | Analytics service crashed on its first real run | A database used from two threads | Messages queued and handled on one thread |
| M6b | Alarm took about 20 seconds to stop after a catch | The MQTT client's send queue | A separate sender with urgent messages first. The robot's log shows `caught` sent about a second after the lift |
| M6b | Update over Wi-Fi failed | The Arduino tool's network upload | Calls the upload program directly |
| M6c | LiDAR's front was 90° out | A bench value | Corrected using the viewer |
| M6c | Robot spun on the spot | Left and right motors on each other's channels | Channels swapped in the firmware |
| M6c | Robot wandered and backtracked | Its own turn and position estimates were mirrored | Gyro direction fixed as a setting; wheel sensor directions corrected. **Not re-tested** |

## What was not tested, or not finished
Stated plainly, because a report should not claim more than was shown.

- **The robot's driving.** The last correction to its position tracking was never run on the robot.
  Tests B2 to B9 of the M6c checklist (drives away from its start, rests about 3 metres away, runs
  again when approached, speed, a full cycle with the new driving) are open.
- **Avoiding a person while moving** was not built.
- **Failure cases** planned for M7 were not run as a set: broker restart and a Wi-Fi drop
  mid-alarm. Robot offline and a false catch from a bump are covered by the automated checks with
  the mock robot, not on the real robot.
- **Device commands with the internet unplugged** (M4, test 14) and how a question fails with no
  internet (test 15): the results were not recorded.
- **The one-day soak tests** in M3 and M4 were not run for a full day.
- **The speaker cap** is verified by reading ESPHome's source code and by ear at full volume, not by
  measuring the output with an instrument.
- **The offline demo mode** (M6d) compiled and was never run on the hub.
- **The Mic Peak reading** during normal speech (M2, test 5) was not recorded as a number; the wake
  word working from across the room is the evidence that the gain is right.

## Known limits of the finished system
- **No echo cancellation.** The hub may not hear "stop" or "Hey Jarvis" over its own ringing; the
  sound has 1.2-second gaps for listening, and turning the knob always works.
- **A bump can stop the alarm.** The robot's word is trusted first; the analytics service marks the
  catch as suspicious afterwards.
- **A level lift is not detected.** The robot must be tilted when picked up.
- **Five alarms, each firing once.** No snooze and no repeating alarms.
- **The robot does not sleep** between alarms, so battery life overnight is not addressed.
- **The robot's tunable values are in its firmware,** not the app, against the project's own rule.
- **The robot's position drifts.** It comes from the wheels and the gyro, and is only meant to last
  the minutes of a chase.
