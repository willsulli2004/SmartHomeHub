"""Generate the demo sounds used by packages/demo.yaml.

    demo_reply.wav          two rising notes: the hub's answer to "Hey Jarvis" in demo mode
    demo_greeting.wav       a short rising jingle
    demo_announcement.wav   a three-note chime, like a public announcement
    demo_music.wav          about eight seconds of music, to show off the speaker

The greeting and the announcement are stand-ins made of notes. To have the hub
speak instead, replace those two files with recordings in the Piper voice: see
firmware/satellite/sounds/README.md.

Everything here is made by this script from sine waves, so there is nothing to
download and nothing to license. The tune is a plain C, G, A minor, F chord
pattern written for this project.

Run from the repo folder (standard library only, nothing to install):

    .\\.venv\\Scripts\\python.exe firmware/satellite/sounds/make_demo.py

Loudness: the files peak at PEAK of digital full scale. The speaker level cap
(hard rule 3) does not depend on these files; it is enforced by the media
player's volume_max in packages/audio.yaml, which scales every sound.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 48_000  # matches the speaker, so the firmware does not resample
PEAK = 0.8

FOLDER = Path(__file__).parent

# Note names to pitches in Hz.
NOTES = {
    "C3": 130.81, "F3": 174.61, "G3": 196.00, "A3": 220.00,
    "C4": 261.63, "D4": 293.66, "E4": 329.63, "F4": 349.23, "G4": 392.00, "A4": 440.00, "B4": 493.88,
    "C5": 523.25, "D5": 587.33, "E5": 659.25, "F5": 698.46, "G5": 783.99, "A5": 880.00,
    "C6": 1046.50, "E6": 1318.51, "G6": 1567.98,
}  # fmt: skip

# A voice is a list of (note name or None for a rest, start in seconds, length in seconds).
Voice = list[tuple[str | None, float, float]]


def add_note(samples: list[float], pitch_hz: float, start_s: float, seconds: float, level: float) -> None:
    """Mix one bell-like note into samples: a quick attack and a slow fade, with two overtones."""
    first = round(start_s * SAMPLE_RATE)
    count = round(seconds * SAMPLE_RATE)
    attack = round(0.006 * SAMPLE_RATE)
    release = round(0.03 * SAMPLE_RATE)
    for n in range(count):
        if first + n >= len(samples):
            break
        t = n / SAMPLE_RATE
        envelope = min(1.0, n / attack, (count - 1 - n) / release) * math.exp(-2.2 * t / seconds)
        wave_value = (
            math.sin(2 * math.pi * pitch_hz * t)
            + 0.35 * math.sin(2 * math.pi * 2 * pitch_hz * t)
            + 0.12 * math.sin(2 * math.pi * 3 * pitch_hz * t)
        )
        samples[first + n] += level * envelope * wave_value


def render(voices: list[tuple[Voice, float]], seconds: float) -> list[float]:
    """Mix the voices (each with its own level) and scale the result to PEAK."""
    samples = [0.0] * round(seconds * SAMPLE_RATE)
    for voice, level in voices:
        for name, start_s, length_s in voice:
            if name is not None:
                add_note(samples, NOTES[name], start_s, length_s, level)
    loudest = max(abs(s) for s in samples) or 1.0
    return [PEAK * s / loudest for s in samples]


def sequence(names: list[str | None], step_s: float, length_s: float, start_s: float = 0.0) -> Voice:
    """Notes one after another, step_s apart."""
    return [(name, start_s + i * step_s, length_s) for i, name in enumerate(names)]


def music() -> list[float]:
    """Four bars: a broken-chord melody over a bass note, ending on a held chord."""
    step = 0.22
    bars = [
        (["C4", "E4", "G4", "C5", "E5", "C5", "G4", "E4"], "C3"),
        (["B4", "D5", "G5", "D5", "B4", "G4", "D4", "G4"], "G3"),
        (["A4", "C5", "E5", "A5", "E5", "C5", "A4", "E4"], "A3"),
        (["F4", "A4", "C5", "F5", "C5", "A4", "F4", "C5"], "F3"),
    ]
    melody: Voice = []
    bass: Voice = []
    for bar, (names, bass_note) in enumerate(bars):
        start = bar * 8 * step
        melody += sequence(names, step, step * 1.8, start)
        bass.append((bass_note, start, 8 * step))
    end = 4 * 8 * step
    ending: Voice = [(name, end, 1.4) for name in ("C4", "E4", "G4", "C5")]
    return render([(melody, 1.0), (bass, 0.7), (ending, 0.8)], end + 1.5)


def reply() -> list[float]:
    return render([(sequence(["E5", "A5"], 0.13, 0.30), 1.0)], 0.50)


def greeting() -> list[float]:
    return render([(sequence(["C5", "E5", "G5", "C6"], 0.14, 0.45), 1.0)], 1.0)


def announcement() -> list[float]:
    return render([(sequence(["G5", "E5", "C5"], 0.38, 0.9), 1.0)], 1.8)


def write(name: str, samples: list[float]) -> None:
    path = FOLDER / name
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(b"".join(struct.pack("<h", round(s * 32767)) for s in samples))
    print(f"Wrote {path} ({len(samples) / SAMPLE_RATE:.2f} s, {path.stat().st_size} bytes)")


def main() -> None:
    write("demo_reply.wav", reply())
    write("demo_greeting.wav", greeting())
    write("demo_announcement.wav", announcement())
    write("demo_music.wav", music())


if __name__ == "__main__":
    main()
