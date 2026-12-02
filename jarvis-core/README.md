# Jarvis Core

The hub's own conversation agent. Every request, spoken or typed, comes here first, and Jarvis Core
decides who answers:

1. a plugin that asked a question and is waiting for the answer
2. a plugin whose trigger phrase matches
3. Home Assistant's built-in commands: lights, timers, alarms
4. an agent: Claude

Steps 1, 2 and 4 run in this service. Step 3 runs inside Home Assistant, in the small integration at
`homeassistant/custom_components/jarvis_core/`, so that a timer still rings on the satellite that
asked for it. If this service is stopped, the integration carries on with step 3 alone: device
commands, timers and alarms keep working, and only questions go unanswered.

**Privacy.** Only text is sent to Claude: the words of a question nothing else recognised, and the
earlier turns of the same conversation. No audio, and nothing about the home. Claude is given no
tools, so it cannot control or read any device.

## Set up on the PC
PowerShell, in the repo folder. The two libraries are already in `.venv` if you ran
`pip install -r requirements-dev.txt`.

1. Copy the settings file:

       Copy-Item jarvis-core\.env.example jarvis-core\.env

2. Open `jarvis-core\.env` in PyCharm and fill in two lines:
   - `JARVIS_TOKEN`: a long random password. The comment in the file has a command that makes one.
   - `ANTHROPIC_API_KEY`: your Claude API key (the one from section 13.3 of the Home Assistant
     guide works).

   The file is gitignored. Never paste its contents anywhere.

## Try it by typing
No hub and no Home Assistant needed:

    cd jarvis-core
    ..\.venv\Scripts\python.exe -m jarvis_core console

```text
you> test follow up
jarvis> Pick a number between one and ten.    [plugin:demo_follow_up]
...> seven
jarvis> You picked seven.    [plugin:demo_follow_up]
you> why is the sky blue
        (no plugin took it; Home Assistant's commands are skipped in the console)
jarvis> Sunlight scatters off the air, and blue scatters most.    [claude]
```

The name in brackets is the part that answered. `/plugins` lists the plugins, `/new` starts a new
conversation, `/quit` leaves. Add `--no-claude` to use a stand-in for Claude, which needs no key and
no internet.

## Plugins
A plugin is a folder in `plugins/` holding a `plugin.toml` (what starts it) and a `plugin.py` (the
conversation, written top to bottom). **[docs/plugin-guide.md](../docs/plugin-guide.md) is the
complete guide** to writing one, and is written so it can be handed to another person or an AI
agent on its own.

Eight test plugins ship with the service. Say, or type:

| Phrase | Plugin | What it exercises |
|---|---|---|
| "test follow up" | `demo_follow_up` | one question and its answer |
| "test repeat" + anything | `demo_echo` | words carried in the trigger, saved data |
| "play the guessing game" | `demo_guessing_game` | a game: choices, many turns, rounds, a best score |
| "test repeat crash" | `demo_echo` | a plugin that fails on purpose; the hub apologises and carries on |
| "test the switch" | `demo_home` | reading and changing the home (a test switch only) |
| "test a forbidden call" | `demo_home` | a plugin refused something its manifest does not list |
| "test the sound" | `demo_sound` | say, play a clip, then ask |
| "test ask me later" | `demo_ask_later` | the hub asks a question unasked, ten seconds later |
| "test fire an event", "test event count" | `demo_events` | firing and hearing events; counts alarms silently |
| "test schedule count" | `demo_schedule` | a schedule that runs once a minute, silently |

Saying just "stop" or "cancel" as an answer ends any plugin.

Check which plugins load, and why any was left out:

    ..\.venv\Scripts\python.exe -m jarvis_core plugins

Plugins reload when their files are saved; nothing needs restarting. That is most useful with the
console on the PC. On the container, plugins change when the service is updated.

## Run the service

    cd jarvis-core
    ..\.venv\Scripts\python.exe -m jarvis_core

It prints one line when it is listening, then one line per request saying who answered. What was
said is never logged. Stop it with Ctrl+C.

Connecting Home Assistant to it is section 16 of
[docs/setup/home-assistant.md](../docs/setup/home-assistant.md). Running it permanently in its own
container is [docs/setup/jarvis-core.md](../docs/setup/jarvis-core.md).

## Settings
All in `.env`; restart the service after a change.

| Setting | Default | What it does |
|---|---|---|
| `JARVIS_TOKEN` | none, required | The password shared with the Home Assistant integration |
| `ANTHROPIC_API_KEY` | none | The key Claude is called with |
| `JARVIS_BIND`, `JARVIS_PORT` | `0.0.0.0`, `8770` | Where the service listens |
| `JARVIS_MODEL` | `claude-opus-5-5` | Which Claude model answers |
| `JARVIS_EFFORT` | `low` | How hard it thinks first: `low`, `medium` or `high`. Lower is quicker |
| `JARVIS_PROMPT_FILE` | the built-in file | The instructions Claude is given |
| `JARVIS_SESSION_MINUTES` | `5` | How long an unfinished conversation is remembered |
| `HA_URL`, `HA_TOKEN` | none | Home Assistant's address and an access token, so plugins can reach the home. Without them, plugins that only talk still work |
| `JARVIS_SATELLITE` | none | The hub that speaks when a schedule or event makes a plugin talk |
| `JARVIS_PLUGINS_DIR` | `plugins/` beside the service | Where the plugins are |
| `JARVIS_DATA_DIR` | `data/` where it is started | Where each plugin's saved data is kept |

**Changing how Jarvis answers.** The instructions are in `jarvis_core/prompts/voice.txt`: answer
length, tone, what to say when it cannot help. Edit the file, or copy it elsewhere and point
`JARVIS_PROMPT_FILE` at the copy, then restart.

**If replies feel slow,** try `JARVIS_MODEL=claude-haiku-5-5`, a smaller and quicker model.

## How it is put together
| File | Job |
|---|---|
| `router.py` | The order above. `first()` is steps 1 and 2; `fallback()` is step 4 |
| `sessions.py` | Remembers unfinished conversations for a few minutes |
| `sdk.py` | What a plugin is given: `say`, `ask` and the rest. The only part plugins import |
| `plugin_loader.py` | Finds plugin folders and refuses any that are not fit to load |
| `plugin_manager.py` | Matches triggers, runs a plugin across turns and on its own, events, schedules, reloads, saved data |
| `home.py` | The link to Home Assistant: services, states and events |
| `testing.py` | `PluginTester`, for testing a plugin from pytest |
| `plugins/` | The plugins themselves (beside the package, not inside it) |
| `agents/` | Things that answer what nothing else took. One for now: `claude.py` |
| `server.py` | The two HTTP addresses the integration calls |
| `console.py` | The typing console |
| `settings.py` | Reads `.env` |

**Adding an agent later.** An agent is a class with a `name` and an `answer(request, history)`
method (`agents/__init__.py`). `Router._choose_agent` is the one place that picks which agent takes
a request; today it always returns Claude.

**How a plugin runs across turns.** A plugin's `run()` is started as a task. Each `ask` ends the
turn with the microphone open and leaves the task waiting; the next thing said becomes the value
of that `ask`. To the router, the plugin manager is a single handler standing in for every plugin.

**How a plugin speaks on its own.** After `play` or `wait`, or when started by an event or
schedule, nobody is waiting for a reply. What the plugin says goes through Home Assistant's
`assist_satellite.announce`, and a question through `assist_satellite.start_conversation` with a
marker. Home Assistant hands the marker back with the spoken answer, which is how the answer finds
the plugin that asked.

**The console never touches the real home.** It gives plugins a stand-in and prints what they do.

## The HTTP interface
Every request carries `Authorization: Bearer <JARVIS_TOKEN>`.

| Request | Answer |
|---|---|
| `GET /v1/health` | `{"ok": true, "version": "0.1.0"}` |
| `POST /v1/converse` with `{"text", "conversation_id", "language", "device_id", "stage"}` | `{"action": "reply", "speech", "continue_conversation", "handled_by"}` or `{"action": "home_assistant"}` |

`stage` is `first` (steps 1 and 2) or `fallback` (step 4). `home_assistant` means "no handler wanted
it; try your own commands".

## Tests
From the repo folder:

    .\.venv\Scripts\python.exe -m pytest jarvis-core

They use stand-ins for Claude and never touch the network beyond this PC. Each plugin's own tests
sit in its folder and run with the rest.
