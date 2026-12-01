# Data flow

What travels where, for the four things the system does. Everything stays on the home network except
where marked.

## 1. A spoken command or question

```mermaid
sequenceDiagram
    participant U as Person
    participant S as Satellite
    participant H as Home Assistant
    participant C as Claude API

    U->>S: "Hey Jarvis"
    Note over S: Wake word detected on the device.<br/>Ring turns blue.
    U->>S: "...turn on the lights" / "...why is the sky blue?"
    S->>H: Recorded audio (encrypted, over Wi-Fi)
    Note over H: Whisper: speech to text
    alt A command Home Assistant knows
        Note over H: Handled locally: lights, timers, alarms
    else Anything else
        H->>C: The text of the question (internet)
        C-->>H: A short answer, as text
    end
    Note over H: Piper: text to speech
    H-->>S: Reply audio
    Note over S: Ring turns green. Reply plays.
```

- The microphone audio goes no further than the mini PC.
- Commands are tried locally first, so lights, timers and alarms work with the internet down.
- Claude receives text only and is given no control over devices. Its answers are kept to a sentence
  or two because they are spoken.
- Ring colours: blue listening, amber thinking, green speaking, red muted.

## 2. A timer
1. "Set a timer for five minutes" is a Home Assistant built-in command. Home Assistant keeps the timer.
2. When it ends, Home Assistant tells the satellite, which rings: a repeating sound and three purple
   LEDs circling the ring.
3. It stops when the knob is turned, when "stop" or "Hey Jarvis" is heard in a gap between rings, or
   after the Timer Ring Timeout set in the app.

The "stop" word is a second wake word model that only listens while the hub is ringing.

## 3. Setting an alarm
- **By voice:** "set an alarm for 7 AM" matches a custom sentence. Whatever was said as the time is
  handed to a script that works it out, puts it in the first free of five slots and switches the
  slot on.
- **From the app:** the Alarms dashboard shows the five slots; pick a time and switch one on.
- **The robot is told ahead of time:** Home Assistant keeps a retained message on
  `hub/alarm/schedule` listing the alarms that are on and the next one's time, so a robot that
  connects later still learns it.

## 4. An alarm, start to finish

```mermaid
sequenceDiagram
    participant H as Home Assistant
    participant S as Satellite
    participant B as MQTT broker
    participant R as Robot
    participant A as Analytics

    Note over H: The clock reaches an alarm's time
    H->>S: alarm_ring
    Note over S: Rings at the alarm volume.<br/>Orange LEDs circle.
    H->>B: hub/alarm/start {alarm_id}
    B->>R: hub/alarm/start
    B->>A: hub/alarm/start
    Note over R: LiDAR on. Drives away.
    loop while it runs
        R->>B: alarmbot/telemetry (battery, distance, tilt, lifted...)
        B->>A: alarmbot/telemetry
    end
    Note over R: Picked up: tilted past 25°<br/>for 1.2 seconds
    R->>B: alarmbot/caught {alarm_id, chase_ms, distance_m}
    B->>H: alarmbot/caught
    H->>S: stop_ring
    H->>B: hub/alarm/stop {reason: caught}
    B->>R: hub/alarm/stop
    Note over R: Motors off. Back to idle.
    B->>A: caught and stop
    Note over A: Works out time to catch and distance,<br/>judges the catch, updates the averages
    A->>B: Results as Home Assistant entities
    B->>H: Robot page updates
```

### Every way an alarm can stop
| What happens | Reason sent on `hub/alarm/stop` |
|---|---|
| The robot is picked up | `caught` |
| The knob is turned, "stop" or "Hey Jarvis" is heard, a voice command, or the stop button in the app | `user` |
| Nobody stops it within the Alarm timeout (10 minutes by default, set in the app) | `timeout` |

The alarm does not depend on the robot: with the robot offline it rings and stops the same way. If
Home Assistant disappears mid-alarm, the satellite stops by itself after 30 minutes and the robot
after 15.

### What the analytics service adds
- **Was the catch real?** It looks for a sustained lift in the robot's readings before the `caught`
  message. A catch without one, such as a bump, is marked suspicious on the Robot page. The alarm
  has already stopped by then: the robot's word is trusted first.
- **Time to catch and distance** for each alarm, and a rolling 7-day average of wake-up delay.
- **Battery:** a smoothed voltage and a low-battery flag.
- It publishes all of this through MQTT discovery, so the entities appear in Home Assistant under a
  "Hub Robot" device without any manual set-up.

## The MQTT contract
Payloads are JSON. The full field list and delivery rules are in `docs/robot-integration.md`.

| Topic | Direction | Kept by the broker | What it carries |
|---|---|---|---|
| `hub/alarm/schedule` | hub to robot | yes | The alarms that are on and the next alarm's time |
| `hub/alarm/start` | hub to robot | no | An alarm is ringing, with its id |
| `hub/alarm/stop` | hub to robot | no | The alarm stopped, and why: `caught`, `user` or `timeout` |
| `alarmbot/status` | robot to all | yes | `online`; the broker itself sends `offline` if the robot drops off (Last Will) |
| `alarmbot/state` | robot to all | yes | `idle`, `fleeing`, `caught` or `error` |
| `alarmbot/telemetry` | robot to all | no | Battery, distance driven, speed, tilt, whether it is lifted, nearest obstacle |
| `alarmbot/caught` | robot to hub | no | The robot was picked up: chase time and distance |

Three more topics exist for development only: `alarmbot/log` and `alarmbot/command` (a console over
Wi-Fi) and `alarmbot/scan` (the LiDAR picture for the browser viewer). Home Assistant and the
analytics service ignore them.

**Delivery.** Start, stop and caught are sent so the broker confirms receipt (QoS 1), and the robot
repeats `caught` every five seconds, for up to half a minute, until the hub answers with a stop. Telemetry is not confirmed (QoS 0): a lost
reading does not matter.

## How the robot decides where to drive
Ten times a second, when a LiDAR rotation completes, the robot scores each of 72 directions (every 5°)
and steers for the best. A direction scores higher when it has more room for the robot's width, leads
away from where the chase started, does not go back over ground already covered, and needs less of a
turn. It holds the chosen heading with the gyro, slows as the room ahead shrinks, and rests once it
is about 3 metres from the start. Its position comes from the wheel encoders and the gyro.

`docs/robot-navigation.md` describes this in full. The driving was not finished: see
[test-results.md](test-results.md).

## Updating the devices
- **Satellite:** built on the PC with ESPHome and sent over Wi-Fi. Every firmware that is kept gets a
  git tag (`sat-hub-v1` to `sat-hub-v6`), so any earlier one can be rebuilt and sent back.
- **Robot:** built with `firmware/robot/robot.py`, sent over USB the first time and over Wi-Fi
  afterwards. It only accepts an update while idle.
- **Home Assistant:** the packages in `homeassistant/` are copied into the live instance by hand,
  after a full backup.
