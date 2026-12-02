# M09 — Plugin SDK: conversations
Status: in review   Branch: `milestone/M09-plugin-sdk`   PR: https://github.com/willsulli2004/SmartHomeHub/pull/16

## Goal
A feature becomes a folder dropped into Jarvis Core: written in plain Python, tested by typing or
from `pytest`, with no change to Home Assistant or the hub. This half covers conversation: speaking,
asking, hearing the answer over many turns, remembering, and chance. The second half, M9b, connects
plugins to the home.

Will's decisions when confirming the plan (December 1st, 2026): two milestones; dummy plugins only,
built to exercise everything; and a guide another agent can build plugins from. Real plugins are
games and other long back-and-forth conversations, for later.

## Where it stands
Will's results on December 1st, 2026: all eleven tests pass, four in the console on the PC and seven
by voice with the container updated. That includes a full guessing game by voice with every answer
taken without the wake word, "stop" ending it, a plugin failing on purpose without disturbing the
hub, hot reload, and saved data surviving a restart. No code change was needed.

Will confirmed that no number or word was misheard in the game by voice, so the helpers that
understand spoken answers are unchanged.

## What was built
**The platform** (`jarvis-core/jarvis_core/`):
- `sdk.py` — new. What a plugin is given: `say`, `ask`, `ask_number`, `ask_yes_no`, `ask_choice`,
  a saved dictionary (`store`), seeded chance (`random`), a logger; and helpers for understanding
  short spoken answers. The only part of the platform a plugin imports.
- `plugin_loader.py` — new. Finds plugin folders and refuses any that is not fit to load, with a
  reason written for the plugin's author.
- `plugin_manager.py` — new. Matches trigger phrases, runs a plugin's conversation across turns,
  reloads plugins when their files change, saves their data, and ends a plugin that crashes, hangs
  or ignores "stop".
- `testing.py` — new. `PluginTester`: drive a plugin's conversation from `pytest`.
- `router.py` — changed. A waiting handler may say it has nothing to continue, and the request then
  carries on as a fresh one.
- `__main__.py`, `console.py` — changed. Plugins load in the service and the console; a new
  `plugins` command lists them and says why any was left out.
- `settings.py`, `server.py`, `handlers/__init__.py` — changed. Two settings for where plugins and
  their data live; conversations in progress are ended cleanly when the service stops.
- `handlers/follow_up_test.py` — removed. It is now a plugin.

**The dummy plugins** (`jarvis-core/plugins/`, new), each with its own tests:
- `demo_follow_up/` — "test follow up": one question and its answer.
- `demo_echo/` — "test repeat ...": words carried in the trigger, several things said in one turn,
  saved data. "test repeat crash" fails on purpose.
- `demo_guessing_game/` — "play the guessing game": a choice, a loop of guesses, rounds, a best
  score, and a tidy end on "stop". The shape real games will have.

**Tests** (`jarvis-core/tests/`): `test_plugins.py` and `test_sdk.py` are new; the M8 tests now use a
hand-written stand-in where they used the old test conversation.

**Docs and project files:**
- `docs/plugin-guide.md` — new. The complete guide to writing a plugin, self-contained.
- `jarvis-core/README.md`, `docs/setup/jarvis-core.md`, `docs/setup/home-assistant.md` — plugins,
  the container's update steps, and the new name in the section 16.4 check.
- `jarvis-core/requirements.txt`, `.env.example`, `deploy/jarvis-core.service`, `.gitignore`.
- `docs/MILESTONES.md` — M8 `merged`; M9 split into M9 and M9b.
- `docs/milestones/M08-jarvis-core.md` — status `merged`.
- `CLAUDE.md` — plugins, and the rule that the guide stays in step with the SDK.

No Home Assistant configuration, integration or firmware changed.

### What a plugin looks like

    jarvis-core/plugins/demo_follow_up/
        plugin.toml             name, description, trigger phrases
        plugin.py               async def run(jarvis, request)
        test_demo_follow_up.py

```python
async def run(jarvis, request):
    number = await jarvis.ask_number("Pick a number between one and ten.", low=1, high=10)
    if number is None:
        await jarvis.say("I did not catch a number, so I will stop there.")
        return
    await jarvis.say(f"You picked {number_words(number)}.")
```

Each `ask` ends the turn with the microphone open; the next thing said becomes its value.

### Guard rails
| Risk | What the platform does |
|---|---|
| A broad trigger swallows "turn on the lights" | The loader tests every trigger against 44 everyday requests and refuses the plugin |
| A trigger of one word, or only a slot | Refused: two words must always be said |
| Two plugins with the same trigger | The second is refused |
| A plugin crashes | The hub says sorry; the conversation ends; other plugins are unaffected |
| A plugin hangs | Cut off after 20 seconds |
| A game will not let you leave | "stop", "cancel", "never mind" and similar, said alone, always end it |
| A question is never answered | Dropped after five minutes |
| An edit breaks a plugin | Only that plugin disappears, and the reason is logged |

## How it connects to the rest of the project
- **Routing is unchanged:** plugins, then Home Assistant's commands, then Claude. To the router, the
  plugin manager is one handler standing in for every plugin.
- **The Home Assistant integration is unchanged.** It already carries "keep the microphone open".
- **Trigger phrases use `hassil`,** the matcher inside Home Assistant, so they are written the same
  way as the alarm phrases from M5.
- **Privacy:** plugins run on the mini PC. Nothing a plugin hears or saves goes to Claude.
- **For M9b:** more calls on the same `jarvis` object (home, media, schedule, events).
- **For M10 and M11:** alarms and the music game are built as plugins with this SDK.
- **For other agents:** `docs/plugin-guide.md` is the contract they build against.

## How to deploy
Nothing in Home Assistant changes, so no backup is needed. Only the container is updated.

**On the PC** (optional, to try it first), PowerShell in the repo folder:

    git fetch
    git checkout milestone/M09-plugin-sdk
    .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
    cd jarvis-core
    ..\.venv\Scripts\python.exe -m jarvis_core console --no-claude

**On the container** (Proxmox → the `jarvis-core` container → Console):

    git -C /opt/SmartHomeHub fetch && git -C /opt/SmartHomeHub checkout milestone/M09-plugin-sdk && git -C /opt/SmartHomeHub pull

then steps 2 and 3 of "Updating" in `docs/setup/jarvis-core.md`. Step 2 installs the one new
library; step 3 refreshes the systemd unit, which now gives plugins a place to save data.

**Pass: the status ends "listening on port 8770", and a line above it reads "Loaded 3 plugin(s)".**

After the PR is merged: `git -C /opt/SmartHomeHub checkout main`, then the three "Updating" steps.

**Roll back:** `git -C /opt/SmartHomeHub checkout main` (while main is still M8) and steps 2 and 3
again.

## How to test
Claude cannot hear the hub. Pass criteria are in bold.

**In the console on the PC**

1. **The plugins load.** `..\.venv\Scripts\python.exe -m jarvis_core plugins`. **Pass: three lines
   starting `ok`.**
2. **A game by typing.** `play the guessing game`, `easy`, guesses until right, `yes`, a guess,
   `stop`. **Pass: higher/lower hints, "You got it in ... guesses", a second round, and on `stop`
   the number is revealed with "Thanks for playing."**
3. **Hot reload.** With the console open, edit `plugins/demo_follow_up/plugin.py` in PyCharm: change
   "You picked" to "You chose", save. Type `test follow up`, `seven`. **Pass: "You chose seven."
   without restarting.** Undo the edit.
4. **A broken edit.** In the same file delete the colon after `async def run(jarvis, request)`, save,
   type `test follow up`. **Pass: the console prints "LEFT OUT demo_follow_up" with a reason, and
   `play the guessing game` still works.** Undo the edit; **pass: `test follow up` works again.**

**By voice, with the container updated**

5. **Nothing broke.** A light command, a one-minute timer, a question to Claude. **Pass: as before.**
6. **Follow-up.** "Hey Jarvis, test follow up", then "seven". **Pass: "You picked seven."**
7. **Words in the trigger.** "Hey Jarvis, test repeat the quick brown fox." **Pass: it repeats the
   phrase and says "repeat number one"; saying it again gives "number two".**
8. **The game.** "Hey Jarvis, play the guessing game." Play a full round by voice, answer "yes" to
   play again, then say "stop" mid-round. **Pass: the ring turns blue for every answer without the
   wake word; numbers are understood; "stop" ends it with the number revealed.** Note any number or
   word it mishears.
9. **A plugin that fails.** "Hey Jarvis, test repeat crash." **Pass: "Sorry, something went wrong
   with that", and test 6 still works straight after.**
10. **Saved data survives.** Restart the service (`systemctl restart jarvis-core`), then repeat
    test 7. **Pass: the count carries on from where it was.**
11. **Walking away.** Start the game, then say nothing. **Pass: the ring goes back to idle by itself,
    and a later light command works normally.**

Checks Claude ran:
- `pytest`: 471 passed (138 new): the platform, the three plugins, and the helpers that understand
  spoken numbers, yes/no and choices.
- The three plugins were played in the console.
- A second agent was given only `docs/plugin-guide.md` and asked to build a plugin from it. See
  "The guide, tried out" below.
- Not run by Claude: anything by voice, and the container update. Will's tests covered both.

### The guide, tried out
To check the guide is enough by itself, a fresh agent was given the guide, told not to read the
platform's code, and asked for a capital-cities quiz: a chosen number of questions, random
countries without repeats, a score, a remembered best, and stopping at any point. It finished the
plugin with 24 passing tests and every item of the guide's checklist met. The plugin was thrown
away afterwards (dummy plugins only); its report was the point. It found:

| Found | Fixed by |
|---|---|
| "Please stop" did not stop a plugin, though "stop it" did | The platform now ignores polite words around a stop phrase |
| "Play the quiz, please" did not start a plugin | A request that does not match is tried again without polite words at either end |
| "2.5" was heard as 2 and "minus one" as 1 | Decimals and negatives are no longer numbers |
| The guide gave the wrong wording for one reprompt | A table of every reprompt |
| The guide named the helpers but not what they return | A table of each helper's result, with the sound-alike rule |
| The console saves to real data and the guide did not say | Said, with how to reset it |
| How a seed fixes chance was only implied | Stated exactly |
| The guide's example was the plugin it was asked to build | The examples now use a made-up game, and say they are only examples |
| Smaller gaps: where to run the checklist's commands, what a test may import, what happens on an unanswered question | Each stated |

The corrected guide has not been tried by a second fresh agent.

## Deviations from the plan
- **Split in two, with dummy plugins only** (Will's decisions, above). The "good night" example was
  dropped: Will pointed out it is an automation, not a plugin.
- **Hot reload checks for changes when a request arrives,** not continuously in the background. The
  effect is the same and nothing extra runs.
- **A `plugins` command was added,** so a person or agent can check a plugin loads without starting
  the service.
- **"Stop" is enforced by the platform,** not left to each plugin. It was not in the plan; a game
  with no way out would be worse than no game.
- **Polite words are ignored** around trigger phrases and stop phrases. Not in the plan; found by
  the guide trial.

## Known limitations / follow-ups
- **Spoken answers have had one session of testing,** which passed. Numbers above ten, and words the
  recogniser spells unusually, are still thinly tried.
- **Plugins cannot touch the home, play sound, speak unasked or use Claude.** M9b adds the first
  three.
- **The everyday-request list is fixed** (44 phrases). A trigger could still collide with a Home
  Assistant command that is not on it; plugins win when that happens.
- **Saved data is one small file per plugin,** shared by all conversations. It suits scores and
  settings, not large data.
- **A plugin's settings cannot be changed from the app.** A plugin can keep a preference in its
  store, set by voice.
- **Plugins are trusted code.** A plugin runs inside the service with its permissions. Only plugins
  from this repo are loaded; an agent-written plugin should be read before it is merged.
- **Hot reload only helps where files are edited:** the PC. The container changes on update.
- **English only.** Triggers and the built-in phrases ("Okay, stopped.") are English.
- **One conversation per satellite at a time** is assumed; two hubs talking to the same plugin at
  once share its saved data.
