#include "chase.h"

#include "config.h"
#include "drive.h"
#include "pose.h"
#include "sensors.h"

namespace chase {

namespace {

using lidar::SLICE_DEG;
using lidar::SLICES;

enum class Step {
  WaitForLidar,  // LiDAR is still spinning up: stay put
  Run,           // steer for the best direction
  Rest,          // far enough from the start: stop and watch for someone coming
  BackOut,       // a wheel stalled: reverse
  TurnAway,      // after backing out: turn before trying again
  Blind,         // no LiDAR data: short forward runs and turns, slowly
};

Step step = Step::WaitForLidar;
uint32_t step_start_ms = 0;
uint32_t chase_start_ms = 0;
int stall_count = 0;
int blind_leg = 0;
float escape_direction = 1;        // which way to turn after backing out: +1 clockwise

// ---- the chosen direction ----
bool have_target = false;
float target_room_deg = 0;         // the heading to hold, in the room's frame
float target_free_mm = 0;          // how much room there is along it
uint32_t last_rotation = 0;
uint32_t no_way_since_ms = 0;      // when every direction first became blocked; 0 = not blocked
float spin_direction = 0;          // while turning on the spot: +1 clockwise, -1 anticlockwise, 0 = not

// ---- someone approaching (seen while resting) ----
uint16_t rest_baseline[SLICES];    // the scan when the robot came to rest
bool rest_baseline_set = false;
float threat_room_deg = 0;
uint32_t threat_ms = 0;            // when it was seen; 0 = never
uint32_t rest_allowed_ms = 0;      // do not rest again before this time
float farthest_m = 0;              // the farthest from the start it has been in this chase

// ---- where it has been ----
// A coarse grid centred on the start. Each cell counts the times the robot has
// entered it, so directions leading back over old ground score lower.
constexpr int GRID = 17;                 // 17 x 17 cells
constexpr float CELL_M = 0.5f;           // each half a metre: 8.5 m across
uint8_t visits[GRID][GRID];
int last_cell_x = -1, last_cell_y = -1;

float wrap(float degrees) {
  while (degrees > 180.0f) degrees -= 360.0f;
  while (degrees < -180.0f) degrees += 360.0f;
  return degrees;
}

void go(Step next) {
  step = next;
  step_start_ms = millis();
  spin_direction = 0;
  if (next != Step::Run) have_target = false;
}

bool cellOf(float x, float y, int &cx, int &cy) {
  cx = (int)floorf(x / CELL_M) + GRID / 2;
  cy = (int)floorf(y / CELL_M) + GRID / 2;
  return cx >= 0 && cx < GRID && cy >= 0 && cy < GRID;
}

void rememberWhereWeAre() {
  int cx, cy;
  if (!cellOf(pose::x(), pose::y(), cx, cy)) return;
  if (cx == last_cell_x && cy == last_cell_y) return;  // still in the same cell
  last_cell_x = cx;
  last_cell_y = cy;
  if (visits[cx][cy] < 250) visits[cx][cy]++;
}

// How often the robot has been at the point `metres` away on room heading `room_deg`.
int visitsAhead(float room_deg, float metres) {
  const float rad = room_deg * PI / 180.0f;
  int cx, cy;
  if (!cellOf(pose::x() + metres * sinf(rad), pose::y() + metres * cosf(rad), cx, cy)) return 0;
  return visits[cx][cy];
}

// A slice's distance for planning: nothing seen counts as open space.
float sliceMm(const uint16_t *slice, int index) {
  const uint16_t mm = slice[((index % SLICES) + SLICES) % SLICES];
  return mm == 0 ? NAV_OPEN_MM : min((float)mm, NAV_OPEN_MM);
}

// How far the robot's body could travel along slice `candidate` before touching
// something. A thing seen at an angle to that line blocks it if it lies within
// the robot's half-width of the line.
float freeAlong(const uint16_t *slice, int candidate) {
  float free_mm = NAV_OPEN_MM;
  const int span = (int)(90.0f / SLICE_DEG);
  for (int k = -span; k <= span; k++) {
    const float d = sliceMm(slice, candidate + k);
    if (d >= NAV_OPEN_MM) continue;
    const float off = k * SLICE_DEG * PI / 180.0f;
    const float sideways = d * sinf(fabsf(off));
    if (sideways < ROBOT_HALF_WIDTH_MM) free_mm = min(free_mm, max(0.0f, d * cosf(off) - ROBOT_HALF_WIDTH_MM));
  }
  return free_mm;
}

// Score every direction and pick the best. Returns false if none has room.
bool chooseDirection() {
  const uint16_t *slice = lidar::slices();
  const float heading = pose::headingDeg();
  const float from_start = pose::distanceFromStart();

  // "Away from the start" matters most near the start and less once well clear.
  const float away_bearing = wrap(pose::bearingToStartDeg() + 180.0f);
  const float away_weight = from_start < 0.3f ? 0.0f  // too close to the start to have a direction yet
                            : NAV_W_AWAY * constrain(1.0f - from_start / 8.0f, 0.35f, 1.0f);
  const bool threatened = threat_ms != 0 && millis() - threat_ms < NAV_THREAT_MEMORY_MS;
  const float previous = have_target ? wrap(target_room_deg - heading) : 0.0f;

  float best_score = -1e9f, best_bearing = 0, best_free = 0;
  bool found = false;
  for (int i = 0; i < SLICES; i++) {
    const float free_mm = freeAlong(slice, i);
    if (free_mm < NAV_MIN_FREE_MM) continue;  // not enough room to go that way at all
    const float bearing = wrap(i * SLICE_DEG);
    const float room_deg = heading + bearing;

    float score = NAV_W_ROOM * min(free_mm, 3000.0f) / 3000.0f;
    score += away_weight * cosf((bearing - away_bearing) * PI / 180.0f);
    score -= NAV_W_TURN * fabsf(bearing) / 180.0f;
    if (have_target) score += NAV_W_KEEP * cosf((bearing - previous) * PI / 180.0f);
    const int seen = visitsAhead(room_deg, 1.0f) + visitsAhead(room_deg, 2.0f);
    score -= NAV_W_VISITED * seen / (seen + 2.0f);
    if (threatened) score -= NAV_W_THREAT * cosf((room_deg - threat_room_deg) * PI / 180.0f);

    if (score > best_score) {
      best_score = score;
      best_bearing = bearing;
      best_free = free_mm;
      found = true;
    }
  }
  if (!found) return false;
  target_room_deg = wrap(heading + best_bearing);
  target_free_mm = best_free;
  have_target = true;
  return true;
}

// Steer towards the chosen heading, at a speed that suits the room ahead.
void driveToTarget() {
  const float error = wrap(target_room_deg - pose::headingDeg());  // + = need to turn clockwise

  // Facing well away from where it wants to go: turn on the spot first. Once a
  // turn has begun it keeps going the same way until it is nearly round. A
  // target almost directly behind is as near one way as the other, and choosing
  // afresh each time would make it rock back and forth.
  if (spin_direction != 0 && fabsf(error) < NAV_SPIN_ABOVE_DEG * 0.6f) spin_direction = 0;
  if (spin_direction == 0 && fabsf(error) > NAV_SPIN_ABOVE_DEG) spin_direction = error > 0 ? 1.0f : -1.0f;
  if (spin_direction != 0) {
    drive::command(TURN_SPEED * spin_direction, -TURN_SPEED * spin_direction);
    return;
  }

  // Speed: slow with little room, fastest with NAV_FAST_ROOM_MM or more, and
  // eased off while the robot is still turning onto its heading.
  const float room = constrain((target_free_mm - NAV_MIN_FREE_MM) / (NAV_FAST_ROOM_MM - NAV_MIN_FREE_MM), 0.0f, 1.0f);
  float speed = MIN_RUN_SPEED + (MAX_SPEED - MIN_RUN_SPEED) * room;
  speed *= 1.0f - 0.6f * fabsf(error) / NAV_SPIN_ABOVE_DEG;

  const float steer = constrain(NAV_STEER_PER_DEG * error, -NAV_STEER_MAX, NAV_STEER_MAX);
  // Keep the faster wheel inside the cap by lowering both, so the turn is kept.
  const float top = speed + fabsf(steer);
  if (top > MAX_SPEED) speed -= top - MAX_SPEED;
  drive::command(speed + steer, speed - steer);
}

// While resting the robot is not moving, so anything that gets closer between
// scans is something moving towards it. Returns true and sets the threat if so.
bool somethingApproaching() {
  const uint16_t *slice = lidar::slices();
  int closer = 0;
  float sum_sin = 0, sum_cos = 0;
  for (int i = 0; i < SLICES; i++) {
    const uint16_t now_mm = slice[i], was_mm = rest_baseline[i];
    if (now_mm == 0 || now_mm > NAV_APPROACH_RANGE_MM) continue;
    // Nothing was there before, or it is now clearly nearer.
    if (was_mm == 0 || now_mm + NAV_APPROACH_STEP_MM < was_mm) {
      closer++;
      const float rad = i * SLICE_DEG * PI / 180.0f;
      sum_sin += sinf(rad);
      sum_cos += cosf(rad);
    }
  }
  if (closer < 2) return false;  // one slice alone is usually noise
  threat_room_deg = wrap(pose::headingDeg() + atan2f(sum_sin, sum_cos) * 180.0f / PI);
  threat_ms = millis();
  return true;
}

}  // namespace

void begin() {
  stall_count = 0;
  blind_leg = 0;
  chase_start_ms = millis();
  have_target = false;
  no_way_since_ms = 0;
  threat_ms = 0;
  rest_allowed_ms = 0;
  farthest_m = 0;
  rest_baseline_set = false;
  last_rotation = lidar::rotationNumber();
  memset(visits, 0, sizeof(visits));
  last_cell_x = last_cell_y = -1;
  go(Step::WaitForLidar);
}

int stalls() { return stall_count; }

const char *activity() {
  switch (step) {
    case Step::WaitForLidar: return "waiting for lidar";
    case Step::Run:          return "run";
    case Step::Rest:         return "rest";
    case Step::BackOut:      return "back out";
    case Step::TurnAway:     return "turn away";
    case Step::Blind:        return "blind";
  }
  return "?";
}

bool target(float &bearing_deg) {
  if (!have_target) return false;
  bearing_deg = wrap(target_room_deg - pose::headingDeg());
  return true;
}

bool threat(float &bearing_deg) {
  if (threat_ms == 0 || millis() - threat_ms > NAV_THREAT_MEMORY_MS) return false;
  bearing_deg = wrap(threat_room_deg - pose::headingDeg());
  return true;
}

void update() {
  const uint32_t now = millis();
  const uint32_t in_step_ms = now - step_start_ms;
  rememberWhereWeAre();

  // A stall interrupts whatever was happening.
  if (drive::takeStall()) {
    stall_count++;
    // Turn towards the more open side afterwards.
    const uint16_t *slice = lidar::slices();
    escape_direction = freeAlong(slice, SLICES / 4) >= freeAlong(slice, 3 * SLICES / 4) ? 1.0f : -1.0f;
    go(Step::BackOut);
    return;
  }

  const bool new_rotation = lidar::rotationNumber() != last_rotation;
  if (new_rotation) last_rotation = lidar::rotationNumber();

  switch (step) {
    case Step::WaitForLidar:
      drive::command(0, 0);
      if (lidar::scanning()) go(Step::Run);
      // No scans well after the warm-up: carry on without the LiDAR.
      else if (now - chase_start_ms > LIDAR_WARMUP_MS + 2000) go(Step::Blind);
      break;

    case Step::Run: {
      if (!lidar::scanning()) {
        go(Step::Blind);
        break;
      }
      // Far enough from the start, and not just set off again: stop and wait.
      // In a small room the rest distance may be out of reach. Then, once it
      // has had time to explore, about as far as it has managed to get will do.
      const float from_start = pose::distanceFromStart();
      farthest_m = max(farthest_m, from_start);
      const bool far_enough = from_start >= NAV_REST_DISTANCE_M;
      const bool as_far_as_it_gets = now - chase_start_ms > NAV_SETTLE_AFTER_MS &&
                                     from_start >= NAV_SETTLE_MIN_M && from_start >= 0.9f * farthest_m;
      if ((far_enough || as_far_as_it_gets) && now >= rest_allowed_ms) {
        drive::brake();
        rest_baseline_set = false;
        go(Step::Rest);
        break;
      }
      if (new_rotation || !have_target) {
        if (chooseDirection()) {
          no_way_since_ms = 0;
        } else {
          // Boxed in. Turn on the spot to look for a way out; if that goes on,
          // treat it like a stall and back out.
          have_target = false;
          if (no_way_since_ms == 0) no_way_since_ms = now;
          if (now - no_way_since_ms > 2500) {
            no_way_since_ms = 0;
            go(Step::BackOut);
            break;
          }
        }
      }
      if (have_target) driveToTarget();
      else drive::command(TURN_SPEED * escape_direction, -TURN_SPEED * escape_direction);
      break;
    }

    case Step::Rest:
      drive::brake();
      if (!lidar::scanning()) break;  // cannot watch without the LiDAR; stay put
      if (!rest_baseline_set) {
        // Let the robot settle, then remember what the room looks like from here.
        if (in_step_ms > 700 && new_rotation) {
          memcpy(rest_baseline, lidar::slices(), sizeof(rest_baseline));
          rest_baseline_set = true;
        }
      } else if (new_rotation && somethingApproaching()) {
        rest_allowed_ms = now + NAV_MIN_RUN_MS;  // run for a while before resting again
        go(Step::Run);
      }
      break;

    case Step::BackOut:
      drive::command(-TURN_SPEED, -TURN_SPEED);
      if (in_step_ms > 500) go(Step::TurnAway);
      break;

    case Step::TurnAway:
      drive::command(TURN_SPEED * escape_direction, -TURN_SPEED * escape_direction);
      if (in_step_ms > 600) go(lidar::scanning() ? Step::Run : Step::Blind);
      break;

    case Step::Blind:
      // Without the LiDAR the stall check is the only obstacle sense, so go
      // slowly: 1.5 s forward, 0.6 s turn, alternating the turn direction.
      if (lidar::scanning()) {
        go(Step::Run);
        break;
      }
      if (in_step_ms < 1500) {
        drive::command(MIN_RUN_SPEED, MIN_RUN_SPEED);
      } else if (in_step_ms < 2100) {
        const float direction = (blind_leg % 2 == 0) ? 1.0f : -1.0f;
        drive::command(TURN_SPEED * direction, -TURN_SPEED * direction);
      } else {
        blind_leg++;
        go(Step::Blind);
      }
      break;
  }
}

}  // namespace chase
