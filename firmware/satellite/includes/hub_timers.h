#pragma once

// Turns the voice assistant's timer list into a JSON string, so the satellite can
// tell Home Assistant which timers are running (packages/voice.yaml sends it in
// the esphome.hub_timers_changed event).
//
// The result is a list, one entry per timer:
//
//   [{"id":"...","name":"pizza","seconds_left":540,"total_seconds":600,"active":true}]
//
//   active   true while the timer is counting down, false while it is paused
//
// `gone_id` is the timer that was just cancelled or just finished. The voice
// assistant still has it in its list while it tells us, so it is left out here.

#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

#include "esphome/components/voice_assistant/voice_assistant.h"

namespace hub_timers {

// More timers than this are not reported. It keeps the event a sensible size.
static const size_t MAX_TIMERS = 8;

// Adds `text` to `out` as the inside of a JSON string.
inline void append_escaped(std::string &out, const std::string &text) {
  for (const char c : text) {
    if (c == '"' || c == '\\') {
      out += '\\';
      out += c;
    } else if (static_cast<uint8_t>(c) < 0x20) {
      out += ' ';  // control characters have no place in a timer name
    } else {
      out += c;
    }
  }
}

inline std::string to_json(const std::vector<esphome::voice_assistant::Timer> &timers,
                           const std::string &gone_id) {
  std::string out = "[";
  size_t count = 0;
  for (const auto &timer : timers) {
    if (!gone_id.empty() && timer.id == gone_id)
      continue;
    if (count == MAX_TIMERS)
      break;
    if (count++ > 0)
      out += ',';
    out += "{\"id\":\"";
    append_escaped(out, timer.id);
    out += "\",\"name\":\"";
    append_escaped(out, timer.name);
    char numbers[80];
    snprintf(numbers, sizeof(numbers), "\",\"seconds_left\":%u,\"total_seconds\":%u,\"active\":%s}",
             static_cast<unsigned>(timer.seconds_left), static_cast<unsigned>(timer.total_seconds),
             timer.is_active ? "true" : "false");
    out += numbers;
  }
  out += ']';
  return out;
}

}  // namespace hub_timers
