# Satellite sounds

Sounds in this folder are built into the firmware, so they play with no network.

| File | Used for |
|---|---|
| `timer_ring.wav` | The ring when a timer finishes. Four short beeps. |
| `alarm_ring.wav` | The ring when an alarm goes off. Three quick two-pitch beeps. |
| `make_ring.py` | Generates both files. Standard-library Python, nothing to install. |
| `demo_reply.wav` | Demo page: the hub's answer to "Hey Jarvis" in demo mode. Two rising notes. |
| `demo_greeting.wav` | Demo page: Play Greeting. A rising four-note jingle, standing in for a spoken greeting. |
| `demo_announcement.wav` | Demo page: Play Announcement. A three-note chime, standing in for a spoken announcement. |
| `demo_music.wav` | Demo page: Play Music. About eight seconds of music made by the script. |
| `make_demo.py` | Generates the four demo files. Standard-library Python, nothing to install. |

## Using your own sound
1. Put your file in this folder. WAV, FLAC or MP3 all work. Keep it short (a few seconds): the
   firmware repeats it, and the pause between repeats is when the hub can hear "stop".
2. In `firmware/satellite/packages/alarm.yaml`, change one line at the top:

       timer_sound_file: sounds/your-file.wav

   or, for the alarm:

       alarm_sound_file: sounds/your-file.wav

3. Optionally change `ring_gap` a few lines below, the silence between repeats.
4. Compile and flash as usual.

A sound is part of the firmware, so changing it needs a flash. The ringing volumes, colours and the
timer's timeout do not: they are settings on the Satellite Hub device page in Home Assistant.

The file's own loudness does not affect the speaker level cap. The cap is enforced by the media
player (`volume_max` in `packages/audio.yaml`), which scales every sound.

## The demo sounds
The four `demo_` files are chosen at the top of `firmware/satellite/packages/demo.yaml`, one line
each, the same way as the rings above. They are played once, so they can be longer; `demo_music.wav`
is 0.8 MB and the firmware has room for several times that.

**Making the hub speak.** The greeting and the announcement are note patterns because the Piper
voice runs in Home Assistant, not on the hub. To use the real voice, record a line at home and
save it here under the same name (or change the line in `demo.yaml`), then compile and flash:

| File | Suggested line |
|---|---|
| `demo_greeting.wav` | "Hello, I'm Jarvis, Will's smart home hub." |
| `demo_announcement.wav` | "Good morning. It's seven o'clock. Time to get up." |
| `demo_reply.wav` | "Yes?" |

Any WAV, FLAC or MP3 works. One way to get a Piper recording: in Home Assistant open Media, then
Text-to-speech, pick Piper, type the line and play it in the browser, and save the audio the
browser fetched (its developer tools, Network tab, the entry whose address contains `tts_proxy`).
Claude has not tried this route; it cannot reach the live Home Assistant.

To regenerate the note-pattern versions:

    .\.venv\Scripts\python.exe firmware/satellite/sounds/make_demo.py

## Changing the built-in beeps
To change the built-in beeps instead, edit the patterns at the top of `make_ring.py` and run it again:

    .\.venv\Scripts\python.exe firmware/satellite/sounds/make_ring.py
