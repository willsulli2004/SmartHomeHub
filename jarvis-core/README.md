# Jarvis Core

The hub's own conversation agent. Every request, spoken or typed, comes here first, and Jarvis Core
decides who answers:

1. a handler that asked a question and is waiting for the answer
2. a handler whose trigger matches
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
jarvis> Pick a number between one and ten.    [follow_up_test]
...> seven
jarvis> You picked seven.    [follow_up_test]
you> why is the sky blue
        (no handler took it; Home Assistant's commands are skipped in the console)
jarvis> Sunlight scatters off the air, and blue scatters most.    [claude]
```

The name in brackets is the part that answered. `/new` starts a new conversation, `/quit` leaves.
Add `--no-claude` to use a stand-in for Claude, which needs no key and no internet.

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

**Changing how Jarvis answers.** The instructions are in `jarvis_core/prompts/voice.txt`: answer
length, tone, what to say when it cannot help. Edit the file, or copy it elsewhere and point
`JARVIS_PROMPT_FILE` at the copy, then restart.

**If replies feel slow,** try `JARVIS_MODEL=claude-haiku-5-5`, a smaller and quicker model.

## How it is put together
| File | Job |
|---|---|
| `router.py` | The order above. `first()` is steps 1 and 2; `fallback()` is step 4 |
| `sessions.py` | Remembers unfinished conversations for a few minutes |
| `handlers/` | Things that answer before Home Assistant. One for now: `follow_up_test.py` |
| `agents/` | Things that answer what nothing else took. One for now: `claude.py` |
| `server.py` | The two HTTP addresses the integration calls |
| `console.py` | The typing console |
| `settings.py` | Reads `.env` |

**Adding an agent later.** An agent is a class with a `name` and an `answer(request, history)`
method (`agents/__init__.py`). `Router._choose_agent` is the one place that picks which agent takes
a request; today it always returns Claude.

**Handlers become plugins in M9.** The `Handler` shape in `handlers/__init__.py` is what a plugin
will fill: `matches()` for its trigger, and `handle()` which can set `session.owner` to receive the
next turn.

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

They use stand-ins for Claude and never touch the network beyond this PC.
