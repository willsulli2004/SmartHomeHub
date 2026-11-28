// How the robot runs away: the driving decisions during a chase.
//
// Every LiDAR rotation it scores each direction it could drive in and picks the
// best. A direction scores well when it has room, leads away from where the
// chase started, has not been driven before, is away from whoever is
// approaching, and does not need a sharp turn. Between rotations it holds the
// chosen heading with the gyro. Once it is far enough from the start it stops
// and waits, and runs again when it sees something move towards it.
//
// docs/robot-navigation.md explains the method and how to tune it.
#pragma once

#include <Arduino.h>

namespace chase {

// Start a chase: clears the memory of where it has been and what it was doing.
void begin();

// Decide the wheel speeds for this moment and send them to the drive. Call
// every loop while fleeing and not lifted.
void update();

// How many times the wheels have stalled in this chase.
int stalls();

// What the chase logic is doing, for the status line and the viewer.
const char *activity();

// The direction it is steering for, as a bearing from the robot: 0 = straight
// ahead, clockwise positive. Returns false when it has no target (waiting, or
// backing out of a stall).
bool target(float &bearing_deg);

// The direction of whatever it last saw approaching while it waited, as a
// bearing from the robot. Returns false if nothing recent.
bool threat(float &bearing_deg);

}  // namespace chase
