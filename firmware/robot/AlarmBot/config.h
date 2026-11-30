// Pins and tunable numbers for the alarm robot, in one place.
//
// Pins are from Will's hardware notes (November 27th, 2026) and match the test
// sketches in firmware/robot/tests/. Do not use GPIO 9, 10, 13, 14 (dead solder
// stubs), 0/3/45/46 (strapping), 19/20 (USB), 43/44 (USB-UART), 35-37 (PSRAM)
// or 48 (RGB LED).
#pragma once

#include <Arduino.h>

// ---- motor driver (TB6612FNG) ----
// Channel A drives the RIGHT wheel and channel B the LEFT wheel, seen from behind
// with the LiDAR's front ahead. The hardware notes had them the other way round;
// see the note above INVERT_MOTOR_L.
constexpr int PIN_PWMA = 6;   // channel A speed (right wheel)
constexpr int PIN_AIN2 = 7;
constexpr int PIN_AIN1 = 15;
constexpr int PIN_STBY = 16;  // HIGH enables the driver; 10k pulldown keeps it off at boot
constexpr int PIN_BIN1 = 17;
constexpr int PIN_BIN2 = 18;
constexpr int PIN_PWMB = 8;   // channel B speed (left wheel)

// ---- wheel encoders ----
// Left and right as seen from behind with the LiDAR's front ahead. The hardware
// notes had the two sensors the other way round, like the motors.
constexpr int PIN_ENC_L_A = 4;
constexpr int PIN_ENC_L_B = 5;
constexpr int PIN_ENC_R_A = 41;
constexpr int PIN_ENC_R_B = 42;

// ---- IMU (LSM6DSOX on I2C, address 0x6A) ----
constexpr int PIN_IMU_SDA = 40;
constexpr int PIN_IMU_SCL = 39;

// ---- LiDAR (RPLIDAR C1 on Serial1) ----
constexpr int PIN_LIDAR_RX = 21;  // LiDAR TX -> ESP RX
constexpr int PIN_LIDAR_TX = 47;  // ESP TX -> LiDAR RX
constexpr int PIN_LIDAR_EN = 38;  // HIGH powers the LiDAR's 5 V buck

// ---- battery ----
constexpr int PIN_BATTERY_ADC = 1;

// Directions found in the motor test: forward gives positive counts on both wheels.
// "Forward" must mean the same thing to the motors, the encoders and the LiDAR.
// The LiDAR's front was confirmed with the viewer.
//
// History, November 28th, 2026. Will's bench values drove both wheels forward,
// but the two motors were on each other's channels: forward was right and every
// turn came out mirrored, so the robot spun instead of steering. Reversing both
// motors (the first attempted fix) made turns right and forward wrong: it drove
// straight, but backward. The real fix is which channel is which wheel, set in
// drive.cpp (left = channel B, right = channel A). The flags below belong to
// the wheel, not the channel.
//
// To re-check, with the wheels off the ground and nothing near: `start`. Both
// wheels must turn so as to carry the robot towards its LiDAR front. Then hold
// a box at the front-left: the LEFT wheel must run faster than the right.
constexpr bool INVERT_MOTOR_L = true;
constexpr bool INVERT_MOTOR_R = false;
// The wheel sensors, from a second recording the same day: driving forward
// (the wall ahead getting nearer in the LiDAR) counted as backward with both
// flags true, so the robot's idea of where it was came out behind it instead
// of ahead. To re-check: `scan on`, Room view, push the robot forward by hand;
// the triangle must move the way it points.
constexpr bool INVERT_ENC_L = false;
constexpr bool INVERT_ENC_R = false;

// The gyro counts a clockwise turn (seen from above) as positive. Checked
// against the LiDAR picture in the first recording: 43 of 44 turns agreed.
// Set true if Room view ever turns the opposite way to the robot.
constexpr bool INVERT_GYRO_YAW = false;

// ---- motors ----
constexpr float MOTOR_VOLTS = 6.0f;      // the motors' rating; duty is scaled so 1.0 = 6 V average
constexpr int PWM_HZ = 20000;
constexpr int PWM_BITS = 10;
// SAFETY: the fastest the chase logic may ask for, as a fraction of 6 V. Raised
// from 0.5 to 0.8 on November 28th, 2026 at Will's request. It is only reached
// with clear space ahead (NAV_FAST_ROOM_MM); near obstacles the robot slows down.
constexpr float MAX_SPEED = 0.8f;
constexpr float MIN_RUN_SPEED = 0.30f;   // the slowest it drives forward, in tight spaces
constexpr float TURN_SPEED = 0.40f;      // turning on the spot, and backing out
constexpr float SLEW_PER_S = 2.5f;       // how fast a command may change, so the body stays level

// Stall: power is on but a wheel is not turning. The motors can draw more than the
// driver's 1.2 A continuous rating when stalled, so cut power quickly.
constexpr float STALL_MIN_COMMAND = 0.25f;
constexpr int STALL_MIN_COUNTS = 5;      // fewer counts than this in the window = not turning
constexpr uint32_t STALL_WINDOW_MS = 300;
constexpr int STALL_LIMIT = 6;           // this many stalls in one chase ends it with an error

// Encoder counts per metre driven. 44 counts per motor turn x gear ratio / wheel
// circumference. The gear ratio is not confirmed, so this is a guess (1:34 gearbox,
// 65 mm wheel). The "cal" serial command measures the real value and saves it.
constexpr float DEFAULT_COUNTS_PER_METER = 7330.0f;

// ---- battery (2S Li-ion: 8.4 V full) ----
constexpr float BATTERY_DIVIDER = 132.0f / 32.0f;  // 100k over 32k
constexpr float BATTERY_CUTOFF_V = 6.4f;           // do not run the motors at or below this

// ---- lift detection (how the robot knows it has been caught) ----
// The robot learns which way is down while standing still, then watches how far
// it has tilted from that. Tuned on the real robot with the "status" command.
constexpr float LIFT_TILT_DEG = 25.0f;      // tilted this far = off the ground
constexpr float LIFT_RELEASE_DEG = 15.0f;   // back under this = on the ground again
constexpr uint32_t LIFT_BEGIN_MS = 200;     // tilted this long before the motors stop
constexpr uint32_t LIFT_CAUGHT_MS = 1200;   // held this long = caught

// ---- LiDAR ----
// Which LiDAR angle points straight ahead on the robot, and which way its angles
// run. Both are "TBD after mounting" in the hardware notes; measure and set them.
// Checked with the viewer on November 28th, 2026: with 90 here, a box in front
// showed on the left, so the LiDAR's own 0 degrees is the robot's front.
constexpr float LIDAR_FRONT_OFFSET_DEG = 0.0f;
constexpr bool LIDAR_ANGLES_CLOCKWISE = true;
constexpr float LIDAR_MIN_VALID_MM = 150.0f;   // closer returns are the robot's own shell
constexpr uint32_t LIDAR_WARMUP_MS = 2000;     // wait after power-on before sending commands
constexpr uint32_t LIDAR_STALE_MS = 600;       // no full rotation for this long = no LiDAR data

// ---- navigation (chase.cpp; explained in docs/robot-navigation.md) ----
// The robot's half-width plus a safety margin. A direction is blocked by anything
// closer than this to the line the robot would drive along. Measure the robot
// across its widest point, halve it, and add about 6 cm.
constexpr float ROBOT_HALF_WIDTH_MM = 200.0f;
constexpr float NAV_OPEN_MM = 4000.0f;         // beyond this, or nothing seen, counts as open space
constexpr float NAV_MIN_FREE_MM = 300.0f;      // a direction needs at least this much room to be chosen
constexpr float NAV_FAST_ROOM_MM = 2000.0f;    // this much room ahead or more = full speed
constexpr float NAV_SPIN_ABOVE_DEG = 55.0f;    // target further round than this: turn on the spot first
constexpr float NAV_STEER_PER_DEG = 0.008f;    // how hard it steers per degree off its heading
constexpr float NAV_STEER_MAX = 0.30f;         // the most the two wheels may differ by, each way
// How much each thing counts when scoring a direction. Bigger = matters more.
constexpr float NAV_W_ROOM = 1.0f;             // room to drive
constexpr float NAV_W_AWAY = 0.9f;             // leads away from where the chase started
constexpr float NAV_W_VISITED = 0.6f;          // penalty for ground already covered
constexpr float NAV_W_THREAT = 1.2f;           // penalty for heading towards whoever approached
constexpr float NAV_W_KEEP = 0.35f;            // stick with the direction already chosen
constexpr float NAV_W_TURN = 0.25f;            // penalty for a big turn
// Resting: once this far from the start it stops and watches for someone coming.
constexpr float NAV_REST_DISTANCE_M = 3.0f;
// If the room is too small for that: after this long, it rests wherever it is
// about as far from the start as it has managed to get, if that is at least
// NAV_SETTLE_MIN_M.
constexpr uint32_t NAV_SETTLE_AFTER_MS = 15000;
constexpr float NAV_SETTLE_MIN_M = 1.5f;
constexpr float NAV_APPROACH_RANGE_MM = 2500.0f;  // only things nearer than this can wake it
constexpr float NAV_APPROACH_STEP_MM = 250.0f;    // nearer by this much since it stopped = approaching
constexpr uint32_t NAV_MIN_RUN_MS = 5000;         // after being approached, run this long before resting again
constexpr uint32_t NAV_THREAT_MEMORY_MS = 8000;   // how long it keeps avoiding the direction it was approached from

// ---- chase ----
constexpr uint32_t CHASE_MAX_MS = 15UL * 60UL * 1000UL;   // give up after 15 minutes with no stop
constexpr uint32_t CAUGHT_RESEND_MS = 5000;               // send "caught" again if no stop arrives
constexpr int CAUGHT_SENDS = 3;
constexpr uint32_t CAUGHT_GIVE_UP_MS = 30000;             // back to idle if the hub never answers

// ---- telemetry ----
constexpr uint32_t TELEMETRY_FLEEING_MS = 200;    // 5 a second during a chase
constexpr uint32_t TELEMETRY_IDLE_MS = 10000;     // one every 10 seconds otherwise

// ---- network ----
constexpr char ROBOT_HOSTNAME[] = "alarmbot";     // mDNS name (alarmbot.local) and MQTT client id
constexpr int MQTT_KEEPALIVE_S = 15;
