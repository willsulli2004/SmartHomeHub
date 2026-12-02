"""Generate jarvis_test_tune.wav, the clip Jarvis Core's sound test plays.

A rising and falling run of eight notes, about four seconds long. It is made
here from sine waves, so nothing is downloaded and there is nothing to license.

Run from the repo folder (standard library only, nothing to install):

    .\\.venv\\Scripts\\python.exe homeassistant/media/make_test_tune.py

The file then has to be uploaded once to Home Assistant's media folder; the
steps are in docs/setup/home-assistant.md, section 17.

Loudness: the file peaks at PEAK of digital full scale. The speaker level cap
(hard rule 3) does not depend on this file; the hub's media player enforces it.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 48_000  # matches the hub's speaker
PEAK = 0.8
NOTE_SECONDS = 0.42
RING_SECONDS = 0.75   # each note rings on a little under the next

# C major, up and back down to the fifth, ending on the home note.
NOTES_HZ = [261.63, 329.63, 392.00, 523.25, 659.25, 523.25, 392.00, 523.25]


def main() -> None:
    total = round((NOTE_SECONDS * len(NOTES_HZ) + RING_SECONDS) * SAMPLE_RATE)
    samples = [0.0] * total
    attack = round(0.006 * SAMPLE_RATE)
    for index, pitch in enumerate(NOTES_HZ):
        first = round(index * NOTE_SECONDS * SAMPLE_RATE)
        count = round(RING_SECONDS * SAMPLE_RATE)
        for n in range(count):
            t = n / SAMPLE_RATE
            envelope = min(1.0, n / attack) * math.exp(-4.0 * t / RING_SECONDS)
            value = math.sin(2 * math.pi * pitch * t) + 0.3 * math.sin(2 * math.pi * 2 * pitch * t)
            samples[first + n] += envelope * value
    loudest = max(abs(sample) for sample in samples)
    path = Path(__file__).parent / "jarvis_test_tune.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(b"".join(struct.pack("<h", round(PEAK * s / loudest * 32767)) for s in samples))
    print(f"Wrote {path} ({total / SAMPLE_RATE:.2f} s, {path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
