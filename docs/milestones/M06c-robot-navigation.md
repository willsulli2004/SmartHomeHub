# M06c — Robot navigation
Status: in review   Branch: `milestone/M06c-robot-navigation`   PR: https://github.com/willsulli2004/SmartHomeHub/pull/11

## Goal
The robot runs away with purpose instead of wandering: it gets away from where it started (beside the
bed), does not circle back over where it has been, and moves away from the person chasing it.

Asked for by Will on November 28th, 2026 after the first floor runs. The M6b firmware avoided walls
and objects but drifted in slow circles, because it only steered away from whichever side was
nearer.

It is built in three stages, each one upload over Wi-Fi and tested before the next:

| Stage | What | State |
|---|---|---|
| A | See what the robot sees: scan streaming, a browser viewer, position tracking, a LiDAR test | working: Will ran the viewer and corrected the LiDAR's front offset with it |
| B | Steer for the best gap, away from the start and from where it has been; faster | built and run on the robot; the driving still needs calibrating |
| C | Find and avoid the person | not built; moved to the backlog |

**Closed on November 30th, 2026 by Will's decision,** one day before the deadline: the robot
connects to the hub and the alarm cycle works, and what is left is calibrating the driving. The
milestone's "done when" (across the room without circling, and away from a person) is not met.
Stage B's calibration and all of stage C are in the backlog in `docs/MILESTONES.md`.

## What was built (stage A)
**Firmware** (`firmware/robot/AlarmBot/`):
- `sensors.h`, `sensors.cpp` — changed. The LiDAR keeps each rotation as 72 slices of 5°, the closest
  thing in each. The IMU reports how fast the robot is turning on the floor, and measures the gyro's
  resting offset whenever it learns "level".
- `pose.h`, `pose.cpp` — new. Where the robot is and which way it faces, relative to where the chase
  (or LiDAR test) started: distance from the encoders, turning from the gyro.
- `drive.h`, `drive.cpp` — changed. Reports forward movement since last asked, for the position
  tracking. It reads the encoders directly, so it also works when the robot is pushed by hand.
- `AlarmBot.ino` — changed. Publishes each scan with the robot's position on `alarmbot/scan`, about
  three times a second while the LiDAR runs. New commands `scan on` and `scan off`: a LiDAR test with
  the motors off, which ends by itself after 10 minutes.
- `net.cpp` — changed. Room for the larger scan message.
- `config.h` — changed by Will: `INVERT_MOTOR_R = true` and `LIDAR_FRONT_OFFSET_DEG = 90`, his bench
  values, committed on their own.

**PC tools** (`firmware/robot/`):
- `viewer.py` — new. Listens to the robot on the broker and serves one page, on this PC only, that
  draws the scans live. `--record FILE` saves every message; `--demo` shows a made-up robot with no
  robot or broker.
- `viewer.html` — new. The page: Robot view and Room view, range buttons, the nearest thing, the
  robot's position and log, and buttons for LiDAR on/off, stop and start. No libraries, nothing loaded
  from the internet.
- `robot.py` — changed. The `view` command.
- `tests_pc/test_robot_tools.py` — new. 17 checks of the settings handling and the viewer.

**Docs:**
- `firmware/robot/README.md` — changed. "Seeing what the robot sees" and an eight-step LiDAR test.
- `docs/robot-integration.md` — changed. The `alarmbot/scan` development topic.
- `docs/MILESTONES.md` — changed. An M6c row and section.
- `pytest.ini` — changed. Runs the new tests.

## What was built (stage B)
- `chase.cpp`, `chase.h` — rewritten. Ten times a second it scores all 72 directions and steers
  for the best: most room for the robot's width, away from the start, not over old ground, away
  from where someone approached, and without a needless turn. It holds the heading with the gyro
  between scans, sets its speed by the room ahead, rests once it is 3 metres from the start (or as
  far as a small room allows), and runs again when it sees something move towards it.
- `pose.cpp`, `pose.h` — changed. The gyro's direction is a setting (`INVERT_GYRO_YAW`). A first
  version worked it out from the wheels; that was removed, see the third run below.
- `drive.cpp` — changed. The left wheel is on the driver's channel B and the right on channel A.
- `config.h` — changed. `MAX_SPEED` raised from 0.5 to 0.8 (Will's decision), `MIN_RUN_SPEED`, the
  robot's half-width, and the `NAV_...` settings. `CRUISE_SPEED` and the two `OBSTACLE_...`
  distances are gone. `LIDAR_FRONT_OFFSET_DEG` is 0, corrected by Will with the viewer.
- `AlarmBot.ino` — changed. The scan message also carries what the chase logic is doing, the
  direction it is steering for and the direction it was approached from. The status output has a
  second line with the position.
- `viewer.html`, `viewer.py` — changed. Draws the steering direction in green and the approach
  direction in red, and shows what the robot is doing.
- `docs/robot-navigation.md`, `firmware/robot/README.md`, `CLAUDE.md` — changed to match.

Lift detection, the stall check, the battery cut-off and the 15-minute cap are unchanged.

### First run of stage B, and what the recording showed
November 28th, 2026: Will reported that the robot only spun. A 20-second recording
(`robot.py view --record`) showed three things. The heading estimate was right: it turned the same
way as the LiDAR picture in 45 of 45 steps. The robot turned the opposite way to the one it was told
in 49 of 50 steps. Told to drive forward, it moved backward. So both motors were running in reverse:
`INVERT_MOTOR_L` and `INVERT_MOTOR_R` were each the wrong way round. The M6b logic did not care which
way was forward, which is why this only showed now. Both flags are corrected, and a turn on the spot
now keeps going one way once begun instead of choosing afresh each scan.

**That diagnosis was half wrong.** With both flags reversed, Will found the robot drove straight but
backward, into things it could not see, because it was watching the other end. Driving straight
means turns were now right; backward means forward was now wrong. Together with the first run
(forward right, turns mirrored) that leaves one explanation: the two motors are on each other's
driver channels. Will's bench values had the directions right all along. The recording's "it moved
backward" was a misreading: while spinning the robot barely moved, and a second look at the same
recording could not tell forward from backward. `drive.cpp` now sends the left wheel's command to
channel B and the right wheel's to channel A, and the flags stay as they are, which is Will's bench
values following their motors.

**Third run: forward and steering right, but it wandered and ended near where it began.** The
recording showed the motors now do what they are told, and two faults in what the robot believed:

- *Turns were mirrored.* In all 47 clear turns the robot's own heading turned the opposite way to
  the LiDAR picture, and the status line read `(gyro reversed)`. The firmware had been working
  out the gyro's direction by comparing it with the wheels. Wheels running while the robot was
  held off the ground (the test Claude had asked for) gave it 20 degrees of false evidence, which
  was all it needed. The first recording, before that, had the gyro right in 43 of 44 turns. The
  automatic check is removed and the direction is the setting `INVERT_GYRO_YAW`.
- *Forward counted as backward.* While the wall ahead came 33 cm nearer, the position went
  31 cm backward. So "away from the start" pointed at the start. Both `INVERT_ENC` flags are
  now false.

With turns mirrored and position reversed, every decision was made in a mirror image of the room,
which is the backtracking Will saw. The two wheel sensors are also believed to be on each other's
pins, like the motors (the first recording's wheel evidence agreed with the gyro, which only
fits if they are), so their pins are swapped in `config.h`. That only affects which wheel a stall
is blamed on. Not yet re-tested.

## How it connects to the rest of the project
- **Uses M6b:** the firmware, the Wi-Fi console and the update-over-Wi-Fi routine.
- **The hub is not involved.** `alarmbot/scan` is a development topic; Home Assistant and the
  analytics service ignore it.
- **For stages B and C:** the slices are what the steering will read, the position is what "away
  from the start" is measured against, and the recordings are what the person detection is tuned on.

## How to deploy
PowerShell, in the repo folder. Nothing on the hub or Home Assistant changes.

    git fetch
    git checkout milestone/M06c-robot-navigation
    .\.venv\Scripts\python.exe firmware/robot/robot.py ota
    .\.venv\Scripts\python.exe firmware/robot/robot.py view

Roll back: `git checkout milestone/M06b-robot-firmware` and run the `ota` command again.

## How to test (stage A)
Claude cannot see the robot. Pass criteria are in bold.

**1. The page, with no robot.** `robot.py view --demo`. **Pass: a page opens showing a rectangular
room with a box in it and a green triangle driving a slow circle; Robot and Room views both work.**

**2. Scans arrive.** `robot.py view`, press **LiDAR on**. **Pass: the LiDAR spins up, dots appear
within about 3 seconds and refresh about three times a second; the motors stay off.**

**3 to 8. The LiDAR test** in `firmware/robot/README.md`: front, right, left and back, distance, own
body, turning, and moving. **Pass: each step as written there.** Steps 7 and 8 also prove the
position tracking that stage B depends on.

**9. A chase still works.** Start one from the hub and pick the robot up. **Pass: it behaves as in
M6b, the alarm stops about a second after the lift, and the page shows the scans during the chase.**

**10. A recording for stage C.** `robot.py view --record walk.jsonl`, **LiDAR on**, robot still on
the floor. Walk a slow lap around it at 1 to 2 metres, walk towards it and away twice, then stand
still for 10 seconds. **Pass: `walk.jsonl` exists in the repo folder and has grown.** Tell Claude;
the file stays on this PC.

## How to test (stage B)
**The first run is with the wheels off the ground.** The driving logic is new and the speed cap is
higher. Keep `robot.py view` open throughout.

**B1. Off the ground.** `start`. **Pass: after the LiDAR spins up the wheels run, a green
"steering for" line appears in the viewer, and "Doing" reads `run`. Moving a box around the robot
makes the green line swing away from it. `stop` stops the wheels.**

**B2. Turn sense.** Still off the ground is not enough for this one: put it on the floor, press
**LiDAR on**, switch to **Room** view and turn the robot a full turn by hand with the wheels
rolling. **Pass: the walls stay put and the triangle turns the same way you turned it.** Then push
it forward half a metre. **Pass: the triangle moves the way it points.** If the first fails, flip
`INVERT_GYRO_YAW`; if the second, flip both `INVERT_ENC` flags.

**B3. First floor run.** In the largest clear space you have, `start`, ready to pick it up.
**Pass: it drives away from where it started in a fairly straight line instead of circling, avoids
walls and furniture, and the trail in Room view matches what it did.**

**B4. From beside the bed.** Start it where it will live. **Pass: it leaves that area and ends up
across the room; "Distance from start" climbs to about 3 m, or as far as the room allows.**

**B5. Rest.** **Pass: once about 3 m away it stops, and "Doing" reads `rest`.** In a small room
this happens after about 15 seconds instead.

**B6. Run again.** Walk towards it while it rests. **Pass: before you reach it, it sets off again,
a red "approached from" line points roughly at you, and it leaves in another direction.**

**B7. Speed.** In a long clear run it should be visibly faster than before. **Pass: it reaches
speed in the open and slows as it nears things, with no hard hits.** If it clips corners, raise
`ROBOT_HALF_WIDTH_MM`.

**B8. Still catchable.** Pick it up mid-run and while it rests. **Pass: both stop the alarm in
about a second.**

**B9. With the hub.** Ring the alarm and repeat B4 to B8. **Pass: as above, and the dashboard shows
the catch as `real` with a sensible distance.**

Checks Claude ran:
- `robot.py compile --example`: no errors or warnings, 37% of the app slot.
- `pytest`: 254 passed (17 new).
- The page was opened in a browser in `--demo` mode: Robot view and Room view both draw the made-up
  room correctly as the made-up robot moves and turns, which checks the page's geometry.
- A line-by-line Python copy of the steering was run in a simulated 5 m by 4 m bedroom from four
  starting positions, a room too small to reach the rest distance, and a 1 m wide corridor. In
  every case it headed away from the start without touching anything; in the bedroom it reached
  3 m in about 7 seconds. The copy is not in the repo, and the simulated robot is ideal: no wheel
  slip, no sensor noise, a guessed top speed.
- Not run: stage B on the robot. Its speeds, steering gain and weights are first guesses.

## Deviations from the plan
- **Stage C was not built,** and stage B was closed before its tests B1 to B9 were passed. See the
  note under Goal.
- **Position tracking was built in stage A** instead of B, because the viewer's Room view and the
  LiDAR test need it. It only measures; it does not change how the robot drives.
- **A demo mode was added** so the page can be checked without the robot.

## Known limitations / follow-ups
- **The last fix is unconfirmed.** The change to the gyro and wheel-sensor settings (third run,
  above) compiled, but no run on the robot has been reported since. Test B2 checks it by hand in
  a minute, and is the first thing to do when calibration resumes.
- **Stage B's numbers are untuned.** The steering gain, the weights and the half-width are first
  guesses that worked in simulation.
- **Lifting the robot mid-chase spoils its position.** Wheels turning in the air count as
  distance, and being carried does not. It carries on from the wrong place if put down.
- **Position drifts.** It is dead reckoning: wheel slip and gyro drift add up. It is meant for the
  minutes of a chase.
- **Distance needs the `cal` step** before step 8 means anything.
- **The scan is coarse on purpose:** 72 slices from about 400 points a rotation, to keep the Wi-Fi
  message small. Thin things between slices can be missed in the picture; the robot's own obstacle
  checks still use every point.
- **The viewer shows about 3 scans a second** of the LiDAR's 10.
- **A person is only noticed while the robot rests.** Moving, it cannot tell a person from
  furniture; that is stage C.
- **Anything that moves near a resting robot sets it off:** a door, a pet, a curtain.
- **It does not know the room's layout,** only where it has been. It can still pick a dead end.
- **There is no automated test of the steering in the repo.** The simulation was a one-off.
- **`alarmbot/scan` adds about 1.2 kB a second** of Wi-Fi traffic while the LiDAR runs.
