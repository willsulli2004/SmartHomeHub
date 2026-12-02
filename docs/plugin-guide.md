# Writing a Jarvis plugin

This guide is everything needed to build a plugin for the Smart Home Hub: a person or an AI agent
should be able to follow it without reading the platform's code. If you are an agent that has been
handed this file, your whole job is in sections 2 to 9, and section 10 is the checklist that says you
are done.

## 1. What a plugin is

The hub is a voice assistant. Someone says "Hey Jarvis" and then a request. A **plugin** is a small
Python program that takes over when the request matches one of its **trigger phrases**, and then
holds a spoken conversation: it says things, asks questions, and hears the answers, for as many
turns as it likes. Games, quizzes and guided routines are plugins.

A plugin is **not** the place for a one-line command ("turn on the lights"); Home Assistant already
does those. Write a plugin when the hub needs to talk back and forth.

Everything is speech. There is no screen. The user hears what the plugin says through a small
speaker, read by a speech synthesiser, and answers by voice through a speech recogniser that makes
mistakes.

## 2. The files

A plugin is one folder inside `jarvis-core/plugins/`. The folder's name is the plugin's name.

    jarvis-core/plugins/
        my_plugin/
            plugin.toml          what it is and what starts it
            plugin.py            what it does
            test_my_plugin.py    its tests

Rules for the name: lower-case letters, digits and underscores; starts with a letter; 2 to 40
characters. The folder name, the `name` in `plugin.toml`, and the test file's name
(`test_<name>.py`) must all agree. The test file's name must be unique across all plugins, which
this rule guarantees.

Do not create, change or delete anything outside your plugin's folder.

## 3. `plugin.toml`

```toml
name = "my_plugin"
description = "One sentence saying what the plugin does."
version = "0.1.0"
triggers = [
    "play [the] capital cities quiz",
    "quiz me on capital[s] [cities]",
]
```

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Must equal the folder name |
| `description` | yes | One sentence, shown when plugins are listed |
| `triggers` | yes | A list of one or more phrases that start the plugin |
| `version` | no | Defaults to `"0.1.0"` |
| `enabled` | no | `false` switches the plugin off without deleting it |

### Trigger phrases

A trigger is a template. The request must match it from the first word to the last; case and
punctuation are ignored.

| Write | Means | Example | Matches |
|---|---|---|---|
| plain words | those words | `play the quiz` | "play the quiz" |
| `[word]` | optional | `play [the] quiz` | "play quiz", "play the quiz" |
| `(a\|b)` | one of | `(play\|start) the quiz` | "play the quiz", "start the quiz" |
| `[a\|b]` | optionally one of | `play [the\|a] quiz` | "play quiz", "play the quiz", "play a quiz" |
| `word[s]` | optional letters | `capital[s]` | "capital", "capitals" |
| `{slot}` | any words, handed to the plugin | `quiz me on {topic}` | "quiz me on french history" |

Rules the loader enforces. A plugin that breaks one is not loaded:

1. **At least two words that are always said.** Words inside `[ ]` and `{ }` do not count.
   `play {game}` has one and is refused; `play the {game} game` has three.
2. **It must not match an everyday request.** Plugins are tried *before* Home Assistant, so a broad
   trigger would steal "turn on the lights" or "set a timer for five minutes". The loader tests
   every trigger against a list of such requests and refuses a plugin that matches any.
3. **No two plugins may share a trigger.**

Guidance beyond the rules:

- **Start with a verb and name the thing:** "play the guessing game", "start the capital cities
  quiz". Two or three distinctive words are enough.
- **Give two or three phrasings,** the ways someone would actually ask.
- **Think about how it is heard.** The recogniser writes what it hears: "follow up" may arrive as
  "followup", so the demo's trigger is `test [the] follow[ ]up`. Avoid rare words and names it will
  misspell.
- **A `{slot}` swallows everything,** so keep fixed words on both sides of it where you can, and
  never put two slots side by side.

## 4. `plugin.py`

The file must define exactly this:

```python
async def run(jarvis, request):
    ...
```

`run` is called once each time a trigger is heard. The conversation lasts until `run` returns. Read
top to bottom, it is the script of the conversation:

```python
from jarvis_core.sdk import number_words


async def run(jarvis, request):
    number = await jarvis.ask_number("Pick a number between one and ten.", low=1, high=10)
    if number is None:
        await jarvis.say("I did not catch a number, so I will stop there.")
        return
    await jarvis.say(f"You picked {number_words(number)}.")
```

Every `jarvis.` call that speaks or listens is `await`ed. Forgetting `await` is the most common
mistake: the line then does nothing.

### What you may import

- Python's standard library.
- From the platform, only `jarvis_core.sdk`: `Stopped`, `number_words`, `parse_number`,
  `parse_yes_no`, `best_choice`.

Nothing else from `jarvis_core`, and no third-party library unless the person who asked for the
plugin has approved adding it to the project.

Do not use: `print` or `input`; the `random` module (use `jarvis.random`); `time.sleep` (it freezes
the whole hub; use `await asyncio.sleep(...)` if you truly need a pause, and keep it under a couple
of seconds); threads or subprocesses; files of your own (use `jarvis.store`); the network.

## 5. The `jarvis` object

### Speaking and listening

| Call | What it does | Returns |
|---|---|---|
| `await jarvis.say(text)` | Says `text`. Does not wait for an answer. | nothing |
| `await jarvis.ask(text)` | Says `text`, opens the microphone, waits for the user. | what they said, as text |
| `await jarvis.ask_number(text, low=None, high=None, retries=1, reprompt=None)` | Asks for a whole number, optionally within `low` to `high`. | an `int`, or `None` |
| `await jarvis.ask_yes_no(text, retries=1)` | Asks a yes/no question. | `True`, `False`, or `None` |
| `await jarvis.ask_choice(text, choices, retries=1)` | Asks the user to pick from a list of strings. | one of `choices` exactly as you wrote it, or `None` |

How a turn works:

- Everything you `say` is collected and spoken **together** when the turn ends. A turn ends when
  you `ask` (the hub speaks, then listens) or when `run` returns (the hub speaks, and the
  conversation is over).
- So `say("Correct.")` followed by `ask("Next question: ...")` is heard as one utterance: "Correct.
  Next question: ..."
- If `run` returns having said nothing in that turn, the hub says "Okay."

The three `ask_...` helpers do the tedious part. If the answer is not understood they ask again, up
to `retries` more times, with a short reprompt ("I did not catch a number. Try again." / "Was that a
yes or a no?" / "Please say easy or hard."). If it is still not understood they return `None`.
**Always handle `None`**: say something and either carry on with a default or end. Never loop
forever on an answer you cannot understand.

`ask_choice` matches loosely on purpose: "the hard one" and "hart" both pick `"hard"`. Keep choices
short, distinct, and not sounding alike.

With plain `ask` you get the raw text and do your own matching. It arrives as the recogniser wrote
it: mixed case, with punctuation, numbers sometimes as digits and sometimes as words, and with
mishearings. Compare loosely. The helpers `parse_number(text)`, `parse_yes_no(text)` and
`best_choice(text, choices)` are the same ones the `ask_...` calls use.

### Stopping

The user can always leave. If they answer any question with just **"stop"**, **"cancel"**,
**"quit"**, **"exit"**, **"never mind"**, **"that's enough"** or **"I'm done"**, then `ask` (and the
`ask_...` helpers) raises `Stopped` instead of returning.

- If you do nothing about it, the plugin ends and the hub says "Okay, stopped." That is fine.
- To say goodbye, such as a final score, catch it, `say` your goodbye, and return:

  ```python
  from jarvis_core.sdk import Stopped

  async def run(jarvis, request):
      score = 0
      try:
          while True:
              ...  # questions
      except Stopped:
          pass
      await jarvis.say(f"You scored {score}. Thanks for playing.")
  ```

- After `Stopped` you may `say` but must not `ask` again. A plugin that asks anyway is ended on the
  spot. You cannot switch stopping off.

Do not use those words as valid answers in your own questions.

### Remembering things

`jarvis.store` is a dictionary that belongs to your plugin alone. It is saved to disk after every
turn and is still there after a restart.

```python
plays = jarvis.store.get("plays", 0) + 1
jarvis.store["plays"] = plays
```

- Use it for high scores, counts, preferences, where someone got to.
- Only JSON types: strings, numbers, booleans, `None`, lists, and dictionaries with string keys.
- It is shared by every conversation with your plugin, on every hub in the house.
- Keep it small. It is not a database.
- Ordinary variables inside `run` are how you remember things *during* one conversation.

### Chance

`jarvis.random` is a `random.Random`. Use it for every random choice (`jarvis.random.randint(1, 10)`,
`jarvis.random.choice(items)`, `jarvis.random.shuffle(items)`). Tests fix its seed, so a game plays
out the same way every time they run. The `random` module would make your tests flaky.

### Logging

`jarvis.log` is a standard logger: `jarvis.log.info("round finished")`. **Never log what the user
said,** and never put it in an exception message. The log is for what the plugin did.

### Also there

`jarvis.name` is your plugin's name.

## 6. The `request` object

| Attribute | Meaning |
|---|---|
| `request.text` | The words that started the plugin |
| `request.slots` | A dictionary of the words that filled each `{slot}` in the trigger that matched, as the recogniser wrote them but with punctuation removed; compare them in lower case. Use `request.slots.get("topic", "")`, because a slot only exists if the trigger that matched had it |
| `request.language` | The language code, normally `"en"` |
| `request.device_id` | Which hub it came from, or `None` in tests and the console |

## 7. Writing for the ear

These decide whether a plugin is pleasant or maddening.

- **Short.** One or two sentences a turn. The user cannot skim.
- **End every question so it is obvious what to say back.** "Easy or hard?" beats "What difficulty
  would you like?"
- **One question per turn.** The microphone opens once.
- **No lists longer than three or four items.** Nobody remembers more by ear.
- **Plain text only.** No markdown, emoji, symbols, URLs or abbreviations. Write "percent", not "%".
- **Numbers as words** where it reads naturally: `number_words(42)` gives "forty two" (0 to 100).
- **Confirm what you heard** when it matters: "You picked seven."
- **Expect mishearings.** Offer answers that sound different from one another. Accept more than one
  way of saying the same thing.
- **Be quick.** Each turn of `run` has 20 seconds before the hub gives up on the plugin; aim to
  answer at once.
- **Say when it is over.** End with a closing line, not silence.

## 8. Testing

Every plugin has tests, in `test_<name>.py` inside its folder. They drive the real loader, trigger
matcher and conversation runner, with no hub, no Home Assistant and no network.

```python
from jarvis_core.testing import PluginTester

PLUGIN = PluginTester("my_plugin")


def test_a_whole_conversation():
    talk = PLUGIN.conversation()
    assert talk.say("play the capital cities quiz") == "Capital cities. Easy or hard?"
    assert talk.listening
    assert talk.say("easy").startswith("What is the capital of")
    ...
    assert talk.say("stop") == "You scored two. Thanks for playing."
    assert talk.finished
```

| Call | Meaning |
|---|---|
| `PluginTester("name")` | Loads the plugin from `jarvis-core/plugins/name`. A path to any plugin folder also works. Raises `PluginError` with the reason if the plugin cannot be loaded |
| `PLUGIN.conversation(seed=0, store=None)` | A fresh conversation. `seed` fixes `jarvis.random`. `store={...}` sets the saved data beforehand; without it, the data left by earlier conversations from the same tester is used |
| `talk.say(text)` | Says `text` to the hub and returns everything the hub says back. The first `say` must match a trigger |
| `talk.listening` | `True` if the plugin asked a question and is waiting |
| `talk.finished` | `True` if the conversation is over |
| `talk.failed` | `True` if the plugin crashed or was too slow |
| `talk.store` | The plugin's saved data now |
| `talk.transcript` | A list of `(what was said, what the hub said)` pairs |
| `PLUGIN.matches(text)` | Whether `text` would start the plugin |

The tester keeps saved data in a temporary folder, never the real one.

What to test, at least:

1. **The whole happy path,** start to finish, with exact speech.
2. **Every trigger phrasing** starts the plugin, and a near-miss does not (`PLUGIN.matches`).
3. **Stopping** at the first question and in the middle.
4. **An answer that is not understood,** twice in a row.
5. **Saved data:** what is written, and that a second conversation sees it.
6. **Each branch** of the conversation.

When the outcome depends on chance, either pass a `seed` and work out what it will produce the same
way the plugin does (see `demo_guessing_game`'s tests), or set up `store` so the path is fixed.

Run them, from the repository's top folder:

    .\.venv\Scripts\python.exe -m pytest jarvis-core/plugins/my_plugin

On Linux or macOS the interpreter is `.venv/bin/python`.

## 9. Trying it out

**Check that it loads.** From `jarvis-core/`:

    ..\.venv\Scripts\python.exe -m jarvis_core plugins

Each plugin is listed as `ok` with its triggers, or `LEFT OUT` with the reason. The command's exit
code is 1 if any plugin was left out.

**Talk to it by typing.** From `jarvis-core/`:

    ..\.venv\Scripts\python.exe -m jarvis_core console --no-claude

```text
you> play the guessing game
jarvis> Guessing game. Easy or hard?    [plugin:demo_guessing_game]
...> easy
jarvis> I am thinking of a number from one to ten. What is your guess?    [plugin:demo_guessing_game]
```

The `...>` prompt means the plugin is waiting for an answer. `/plugins` lists the plugins.

**Edit while it runs.** Save `plugin.py` or `plugin.toml` and the next request uses the new version;
there is nothing to restart. A conversation already in progress finishes on the old version. If an
edit breaks the plugin, the console prints why and the other plugins carry on.

## 10. Checklist: when is a plugin done

- [ ] The folder, `name` and test file name agree, and nothing outside the folder was touched.
- [ ] `python -m jarvis_core plugins` lists it as `ok`.
- [ ] `python -m pytest jarvis-core/plugins/<name>` passes, and covers the six points in section 8.
- [ ] `python -m pytest` from the top folder still passes in full.
- [ ] Every `ask...` result that can be `None` is handled.
- [ ] The user can stop at every question, and stopping leaves saved data sensible.
- [ ] No loop can run forever: each has a limit or an exit.
- [ ] Every line of speech follows section 7.
- [ ] Only allowed imports; no `print`, `random` module, `time.sleep`, files or network.
- [ ] Nothing the user said is logged.
- [ ] It was played through once in the console.

## 11. What happens when things go wrong

| Situation | What the user hears | What happens |
|---|---|---|
| `run` raises an error | "Sorry, something went wrong with that." | The conversation ends; the error is in the service's log; other plugins are unaffected |
| A turn takes more than 20 seconds | "Sorry, that took too long." | The plugin is cancelled |
| The user never answers a question | nothing | After five minutes the conversation is dropped |
| The plugin cannot be loaded | nothing; its trigger simply does nothing | It is listed as `LEFT OUT` with the reason |
| Something in `jarvis.store` is not a JSON type | the reply is spoken normally | Nothing is saved, and the log says so |

## 12. What plugins cannot do yet

This is the first version of the platform. A plugin can talk, listen, remember and roll dice. It
**cannot yet**:

- control or read anything in the home (lights, sensors, whether an alarm is set)
- play music or sound effects
- speak without being asked first, or do something at a set time
- react to events such as an alarm going off
- ask Claude anything

The first four arrive in the next milestone (M9b) as more calls on `jarvis`. Until this section says
otherwise, do not try to work around them.

## 13. Three examples to read

All in `jarvis-core/plugins/`. They are test plugins, deliberately plain, and between them use every
feature.

| Plugin | Shows |
|---|---|
| `demo_follow_up` | The smallest useful plugin: one `ask_number`, handling `None` |
| `demo_echo` | A `{slot}`, several `say` calls in one turn, `jarvis.store` |
| `demo_guessing_game` | The shape of a game: `ask_choice`, a loop of guesses, `jarvis.random`, a best score in the store, "play again?", and a tidy end on `Stopped` |

`demo_guessing_game` is the one to copy from when building a game. Its tests show how to test a
game whose outcome depends on chance.
