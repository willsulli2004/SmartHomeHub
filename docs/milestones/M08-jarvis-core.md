# M08 — Jarvis Core
Status: in review   Branch: `milestone/M08-jarvis-core`   PR: https://github.com/willsulli2004/SmartHomeHub/pull/15

## Goal
The hub's own conversation agent. Every request goes to Jarvis Core first, and it decides who answers:
its own handlers, Home Assistant's built-in commands, or Claude. Later milestones add plugins and more
agents here without touching Home Assistant again.

## Where it stands
Will's results on December 1st, 2026, with Jarvis Core running on the Windows PC: all twelve tests
pass. That is the first real call to Claude and the first run of the integration inside Home
Assistant (2026.11.3); neither needed a code change.

Three things got in the way during set-up, all in the guide and none in the code:
- **The health page did not load** because the service was not running; section 16.1 had not said
  to start it first. It now does.
- **Windows had the home Wi-Fi marked Public,** so the firewall rule, which is for Private
  networks, did not apply. Will switched it to Private. The phone still could not load the page;
  Home Assistant could, which is what matters. Why the phone could not was not found.
- **"Invalid handler specified" when adding the integration:** Home Assistant could not find
  `config_flow.py` although it was there, and found it after a restart. Section 16.2 now says so.

Not reported: how long a spoken answer takes with Claude Opus 5.5, so the default model is
unchanged. The container has not been set up; Jarvis Core answers only while the PC is on.

## What was built
**The service** (`jarvis-core/`, new):
- `jarvis_core/router.py` — the routing order. `first()` tries a handler that is waiting for an
  answer, then a handler whose trigger matches; `fallback()` asks an agent.
- `jarvis_core/sessions.py` — remembers each unfinished conversation for five minutes: who is waiting
  for an answer, and the last few turns an agent answered.
- `jarvis_core/handlers/` — the shape a handler has (M9's plugins will fill it), and one handler,
  `follow_up_test.py`: "test follow up" → "Pick a number between one and ten." → "You picked seven."
- `jarvis_core/agents/` — the shape an agent has, and one agent, `claude.py`, which answers with the
  Claude API. Every failure (no internet, bad key, rate limit, a declined request) is spoken as a
  short apology instead of raised.
- `jarvis_core/prompts/voice.txt` — Claude's instructions: the M4 prompt, moved here.
- `jarvis_core/server.py` — two HTTP addresses, `/v1/health` and `/v1/converse`, behind a shared token.
- `jarvis_core/console.py` — the typing console, with a stand-in for Claude (`--no-claude`).
- `jarvis_core/settings.py`, `__main__.py`, `models.py` — settings from `.env`, start-up, data types.
- `.env.example`, `requirements.txt`, `README.md`, `conftest.py`.
- `deploy/jarvis-core.service` — the systemd unit for its container.
- `tests/` — 79 checks: the routing order and sessions, the follow-up conversation, what is sent to
  Claude and every failure, the HTTP interface, the console, the settings, and the integration's
  HTTP client against the real service.

**The Home Assistant integration** (`homeassistant/custom_components/jarvis_core/`, new):
- `conversation.py` — the conversation agent. Asks Jarvis Core; if it passes, runs Home Assistant's
  own agent; if that does not recognise the request, asks Jarvis Core for Claude's answer. Falls back
  to Home Assistant alone when Jarvis Core cannot be reached.
- `client.py` — the HTTP calls to the service. No Home Assistant code, so the repo's tests run it.
- `config_flow.py` — the set-up form: address and token, checked against the running service.
- `__init__.py`, `const.py`, `manifest.json`, `strings.json`, `translations/en.json`.

**Docs and project files:**
- `docs/setup/home-assistant.md` — new section 16: firewall, installing the integration, switching
  the assistant over, checking it, going back.
- `docs/setup/jarvis-core.md` — new. Running the service in its own Proxmox container.
- `docs/MILESTONES.md` — M7 set to `merged`, M8 to `in review` with an "as built" note, and a new
  section, "Where Phase B is heading", recording Will's goal of a self-managing home.
- `docs/milestones/M07-report-and-wrap-up.md` — status `merged`.
- `CLAUDE.md` — Phase B has begun; who calls Claude and what it may be given; the console command;
  the new folders.
- `requirements-dev.txt`, `pytest.ini`, `homeassistant/README.md` — the two new libraries, the new
  tests, the new folder.

No satellite or robot firmware changed.

### How a request travels

| You say | Step that answers | Leaves the home? |
|---|---|---|
| "test follow up", then "seven" | 1 and 2: Jarvis Core's handler | no |
| "turn on the lights", "set a timer", "set an alarm for seven" | 3: Home Assistant, as before | no |
| "why is the sky blue" | 4: Claude, called by Jarvis Core | the text of the question |

For the third row, Jarvis Core is asked twice: once at the start ("not mine"), and again after Home
Assistant says it does not recognise the sentence.

## How it connects to the rest of the project
- **The satellite, Whisper and Piper are unchanged.** Only the "who answers" step of the Jewel
  pipeline changes.
- **Timers and alarms (M4, M5) are untouched.** Home Assistant's own agent still runs them, called
  from inside Home Assistant with the satellite's identity, so a timer rings on the hub that asked.
- **Claude (M4) moves.** It was called by Home Assistant's Anthropic integration; now Jarvis Core
  calls it. The prompt came across unchanged. The Anthropic integration stays installed as the way
  back.
- **Privacy is unchanged:** text only, no tools, nothing about the home.
- **For M9:** a plugin is a handler loaded from a folder. The `Handler` shape, the session's `owner`
  and `state`, and `continue_conversation` are what the SDK's `ask` will be built on.
- **For later agents:** `agents/` and `Router._choose_agent`.

## How to deploy
PowerShell, in the repo folder, unless a step says otherwise.

1. **Back up.** Take a full Home Assistant backup. No firmware changes, so there is no tag to check.
2. **Get the branch and the libraries:**

       git fetch
       git checkout milestone/M08-jarvis-core
       .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

3. **Set up and try Jarvis Core on the PC:** `jarvis-core/README.md`, "Set up on the PC" and "Try it
   by typing".
4. **Run the service** (README, "Run the service") and leave its window open.
5. **Connect Home Assistant:** section 16 of `docs/setup/home-assistant.md`.

**Roll back:** section 16.6. Set Jewel's conversation agent back to Claude conversation and turn
"Prefer handling commands locally" back on.

The container (`docs/setup/jarvis-core.md`) is for after the tests pass.

## How to test
Claude cannot hear the hub. Pass criteria are in bold.

**On the PC, no Home Assistant**

1. **Console without Claude.** `python -m jarvis_core console --no-claude`, type `test follow up`,
   then `seven`. **Pass: it asks for a number and says "You picked seven."**
2. **Console with Claude.** Without `--no-claude`, type `why is the sky blue`. **Pass: a one or two
   sentence answer marked `[claude]`.** Note roughly how long it takes.
3. **A follow-up to Claude.** Type `ask me to name a city, then tell me which country it is in`.
   **Pass: its reply ends in a question, the prompt changes to `...>`, and after you type a city it
   names the country.**

**With Home Assistant** (after section 16; keep the Jarvis Core window visible)

4. **The four typed checks** in section 16.4. **Pass: each row as written.**
5. **Device command by voice.** "Hey Jarvis, turn on the desk lights." **Pass: as before M8.**
6. **Timer.** "Hey Jarvis, set a timer for one minute." **Pass: it rings on the hub and a turn of the
   knob stops it.**
7. **Alarm.** "Hey Jarvis, set an alarm for" a time two minutes ahead. **Pass: confirmed aloud, it
   appears on the Alarms dashboard, and it rings.**
8. **Question by voice.** "Hey Jarvis, why is the sky blue?" **Pass: a short spoken answer.**
9. **Follow-up by voice.** "Hey Jarvis, test follow up." **Pass: it asks for a number, the ring goes
   blue again without the wake word, and it repeats the number you say.**
10. **Service stopped.** Press Ctrl+C in the Jarvis Core window. Repeat 5 and 6. **Pass: both still
    work.** Ask a question. **Pass: "Sorry, I couldn't understand that", with no long silence
    first.** Start the service again and repeat 8. **Pass: answered, with no restart of Home
    Assistant.**
11. **No internet.** With the service running, unplug the router's internet. Repeat 5. **Pass: it
    works.** Ask a question. **Pass: "Sorry, I could not reach Claude just now."**
12. **Going back.** Follow section 16.6, ask a question, then switch to Jarvis Core again. **Pass:
    answered both ways.**

Checks Claude ran:
- `pytest`: 333 passed (79 new).
- The console was run with `--no-claude`: the follow-up conversation and the hand-over to the agent
  both work.
- The integration's HTTP client was run against the real service code, including a stopped service,
  a slow one, a wrong token and nonsense answers.
- The parameters sent to Claude were checked against the installed Anthropic library's own list.
- Home Assistant's agent interface was read from its source at version 2026.11.3, the version Will
  runs.
- Not run by Claude: any real call to Claude (Claude has no key), and the integration inside Home
  Assistant. Will's tests covered both.

## Deviations from the plan
- **Jarvis Core calls Claude itself** (Will's decision when confirming). The plan recommended leaving
  that with Home Assistant. It adds the `anthropic` library and an API key in `.env`.
- **Step 3 is not inside the service.** The service says "Home Assistant's turn" and the integration
  runs Home Assistant's agent. Running it from the service would lose which satellite asked, and
  with it timers ringing on that satellite.
- **A shared token was added** between the integration and the service. It was not in the plan; an
  open port that reaches a paid API should not answer anyone on the network.
- **The prompt is a file in the service,** not a setting in the app. It was in the app (the Anthropic
  integration) in M4. See limitations.
- **The model is Claude Opus 5.5 at low effort.** M4 used whatever the Anthropic integration was set
  to. Both are settings in `.env`.
- **A container guide and systemd unit were written now,** though the container is for after testing.

## Known limitations / follow-ups
- **A question costs two round trips and a second or two more than before,** because Home Assistant
  is tried between them. Model speed is the larger part; `JARVIS_MODEL` and `JARVIS_EFFORT` tune it.
- **Speed and cost are unmeasured.** Claude Opus 5.5 costs more per question than a smaller model.
  `claude-haiku-5-5` is the quick, cheap alternative if replies feel slow.
- **On the PC, the service only works while the PC is on,** and the PC's address can change. The
  container fixes both.
- **The token and questions travel unencrypted on the home network** (plain HTTP), like MQTT does.
- **The prompt, model and effort are not in the app,** against the project's rule that tunable
  settings live there. They are a file and two `.env` lines, and need a service restart.
- **Jarvis Core's handlers win over Home Assistant's commands.** A trigger that is too broad would
  swallow a command. The test trigger is narrow; M9 needs a rule for plugins.
- **When Home Assistant does not recognise a sentence, its "couldn't understand" is written to the
  conversation's debug log** before Claude's answer. Only Claude's answer is spoken.
- **Conversations are forgotten when the service restarts,** and after five idle minutes.
- **Claude's refusals fall back to another model** where the API allows it (the library's
  server-side fallback, on by default here); a request still declined is answered "Sorry, I can't
  help with that."
- **The test conversation ships in the service** until M9 replaces it.
- **The container guide has not been run.**
