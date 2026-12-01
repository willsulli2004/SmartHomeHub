# Architecture

## In one paragraph
The Smart Home Hub is a voice assistant that runs on the home network. A small device on the desk (the
**satellite**) listens for "Hey Jarvis", plays replies, and shows what it is doing on a ring of LEDs.
A mini PC runs **Home Assistant**, which turns speech into text, decides what to do, and turns the
answer back into speech. For the CpE417 project the hub also has an alarm, and an **alarm robot**
that drives away when the alarm rings: the alarm only stops when the robot is picked up. The hub and
the robot never talk directly. They exchange short messages through an **MQTT broker** on the mini PC.

## The parts

```mermaid
flowchart LR
    subgraph SAT["Satellite (ESP32-S3, ESPHome)"]
        MIC[Microphone]
        WW["Wake word<br/>'Hey Jarvis', 'stop'"]
        SPK[DAC, amp, speaker]
        LED[24-LED ring]
        KNOB[Volume knob and mute button]
    end

    subgraph PC["Mini PC (Proxmox)"]
        subgraph HA["Home Assistant OS (virtual machine)"]
            PIPE["Voice pipeline<br/>Whisper, Piper"]
            CORE["Commands, timers,<br/>alarm package"]
            MQTT[(Mosquitto<br/>MQTT broker)]
            DASH[Dashboards]
        end
        AN["Alarm analytics<br/>(Python, own container)"]
    end

    ROBOT["Alarm robot (ESP32-S3)<br/>LiDAR, IMU, motors"]
    CLAUDE["Claude API<br/>(question text only)"]
    PHONE[Phone app]

    MIC --> WW
    SAT <-- "encrypted API over Wi-Fi<br/>audio, state, updates" --> HA
    CORE <--> MQTT
    MQTT <-- "hub/alarm/..." --> ROBOT
    ROBOT -- "alarmbot/..." --> MQTT
    MQTT <--> AN
    CORE -. "text of a question" .-> CLAUDE
    PHONE <--> DASH
```

| Part | Runs on | Its job |
|---|---|---|
| Satellite | ESP32-S3 devkit, ESPHome firmware | Hears the wake word on the device itself, records the request, plays replies and rings, shows status on the LED ring, reads the knob and the mute button. Updated over Wi-Fi. |
| Voice pipeline | Home Assistant | Whisper turns speech into text; Piper turns text into speech. Both run on the mini PC. |
| Commands and timers | Home Assistant | Device commands and timers are handled by Home Assistant's own matcher, with no internet needed. |
| Questions | Claude API | A general question that no local command matches is sent to Claude as text. Audio is never sent. Claude is given no control over devices. |
| Alarm package | Home Assistant (`homeassistant/packages/hub_alarms.yaml`) | Five alarm slots, the spoken-time parser, the start and stop logic, and the MQTT messages. |
| MQTT broker | Mosquitto add-on in Home Assistant | The only link between the hub side and the robot. One login each for the hub, the robot and the analytics service. |
| Alarm analytics | Python service in its own Proxmox container | Reads the robot's messages, works out time to catch, distance and wake-up delay, judges whether a catch looked real, watches the battery, and publishes the results as Home Assistant entities. |
| Alarm robot | ESP32-S3, Arduino firmware | Waits for the alarm, drives away using a LiDAR, reports when it is lifted. |
| Mock robot | Python tool on the PC | Behaves like the robot on the broker, so the hub side can be tested without it. |
| Dashboards | Home Assistant app | An Alarms page (set alarms, change settings) and a Robot page (status, battery, wake-up history). |

## Design choices and why

**Local first.** All audio and speech processing stay on the home network. The one exception, agreed
at the start, is the text of a question going to Claude. The broker for the course's "cloud" part is
self-hosted Mosquitto, which the instructor accepted.

**The wake word runs on the satellite.** Nothing leaves the device until "Hey Jarvis" is heard, and
the mute button stops the microphone in firmware.

**ESPHome with custom parts where needed.** ESPHome gives the voice assistant, Wi-Fi updates and the
Home Assistant link. The project adds its own C++ component for the volume knob
(`components/seesaw_encoder/`) and a small helper for the circling ring animation.

**Home Assistant owns the alarm.** It decides when an alarm fires, tells the satellite to ring, tells
the robot to run, and records why the alarm stopped. The satellite only rings and reports that it is
ringing. That keeps one place in charge when several things can stop an alarm.

**The robot is trusted first and checked afterwards.** When the robot says it was caught, the alarm
stops at once. The analytics service then looks at the robot's readings and marks the catch as real
or suspicious. A stopped service can never leave an alarm ringing.

**A written contract between hub and robot.** The MQTT topics and message formats are fixed in
`docs/robot-integration.md`. The mock robot and the real robot both follow it, which is how the hub
side was finished before the robot's firmware existed.

**Settings live in the app.** Ring volumes, colours and timeouts are Home Assistant entities, so they
can be changed without rebuilding firmware. Safety limits (below) stay fixed in the firmware.

**Four layers.** Devices, then Home Assistant entities, then reusable scripts, then events that
features react to. The alarm follows this: slots are entities, starting and stopping are scripts, and
the robot and the satellite each react to the same start and stop.

## Hardware

### The satellite
| Component | Connection |
|---|---|
| ESP32-S3-DevKitC-1 N16R8 (16 MB flash, 8 MB PSRAM) | |
| ICS-43434 microphone | I2S, 16 kHz |
| PCM5102 DAC into a MAX9744 amplifier, 4 Ω 20 W speaker | I2S, 48 kHz |
| 24-LED WS2812 ring | one data pin |
| Rotary encoder (Adafruit seesaw) | I2C |
| Latching mute button | one pin to ground |
| USB-C power delivery at 12 V, two 5 V buck converters | one for the LEDs, one for the ESP32 |

Limits built into the firmware:
- **Speaker level** never exceeds half of digital full scale, because the DAC's full output would
  overdrive the amplifier. Every sound goes through one media player that enforces it.
- **LED current** is capped at 80% per channel: 24 LEDs at full white would draw more than the
  converter's 1.2 A.
- **The amplifier is muted** through its MUTE pin whenever nothing is playing, which removes an idle
  hum.

### The robot
| Component | Use |
|---|---|
| ESP32-S3 | Wi-Fi, MQTT, control |
| RPLIDAR C1 | a 360° distance scan, ten times a second |
| LSM6DSOX IMU | tilt (to detect being picked up) and turning rate |
| Two geared motors with encoders, TB6612 driver | driving and distance |
| Two-cell lithium pack | measured through an ADC pin |

Limits built into the firmware: the motors are rated for 6 V on a pack that reaches 8.4 V, so power
is always scaled down to 6 V; a stalled wheel stops the motors; the robot will not drive at or below
6.4 V; and speed is capped at 80%.

## Where the code lives
| Folder | Contents |
|---|---|
| `firmware/satellite/` | ESPHome configuration, split into packages: audio, voice, leds, controls, alarm |
| `firmware/robot/` | The robot's firmware, a build and upload tool, and a LiDAR viewer |
| `homeassistant/` | Home Assistant packages, custom sentences, dashboards and their tests |
| `services/alarm-analytics/` | The analytics service and its tests |
| `tools/mock-robot/` | The mock robot and its tests |
| `docs/` | Milestone list, one doc per milestone, setup guides, the MQTT contract |
