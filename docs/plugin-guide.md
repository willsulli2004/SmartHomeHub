# Writing a Jarvis plugin

This guide is everything needed to build a plugin for the Smart Home Hub: a person or an AI agent
should be able to follow it without reading the platform's code. If you are an agent that has been
handed this file, your whole job is in sections 2 to 12, and section 13 is the checklist that says
you are done.

## 1. What a plugin is

The hub is a voice assistant. Someone says "Hey Jarvis" and then a request. A **plugin** is a small
Python program that holds a spoken conversation: it says things, asks questions, and hears the
answers, for as many turns as it likes. Along the way it can play sounds and read or change things
in the home. Games, quizzes and guided routines are plugins.

A plugin starts in one of three ways:

| Started by | Function in `plugin.py` | Example |
|---|---|---|
| a **trigger phrase** someone says | `run(jarvis, request)` | "play the guessing game" |
| an **event** in the home | `on_event(jarvis, event)` | an alarm starts ringing |
| a **schedule** | `on_schedule(jarvis, job)` | every day at half past seven |

Most plugins only have `run`. A plugin may have any one, two or all three.

A plugin is **not** the place for a one-line command ("turn on the lights"); Home Assistant already
does those. Write a plugin when the hub needs to talk back and forth.

Everything is speech. There is no screen. The user hears what the plugin says through a small
speaker, read by a speech synthesiser, and answers by voice through a speech recogniser that makes
mistakes.

## 2. The files

A plugin is one folder inside `jarvis-core/plugins/`. The folder's name is the plugin's name.

    jarvis-core/plugins/
        my_plugin/
            plugin.toml          what it is, what starts it, what it may touch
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
    "play [the] word chain game",
    "(start|begin) [a] word chain[s] [game]",
]
```

The names and phrases in this guide's examples are only examples. Choose your own.

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Must equal the folder name |
| `description` | yes | One sentence, shown when plugins are listed |
| `triggers` | if the plugin has `run` | A list of one or more phrases that start `run` |
| `version` | no | Defaults to `"0.1.0"` |
| `enabled` | no | `false` switches the plugin off without deleting it |
| `[home]` | if it touches the home | What it may read, call, fire and listen for: section 7 |
| `[[schedule]]` | if it has `on_schedule` | When `on_schedule` runs: section 8 |

In a TOML file the plain keys (`name`, `triggers` and so on) must come **before** any `[home]` or
`[[schedule]]` table.

Each way of starting needs both halves, and the loader refuses a plugin with only one: `triggers`
with `run`; `[home] listen` with `on_event`; `[[schedule]]` with `on_schedule`.

### Trigger phrases

A trigger is a template. The request must match it from the first word to the last; case and
punctuation are ignored.

| Write | Means | Example | Matches |
|---|---|---|---|
| plain words | those words | `play the quiz` | "play the quiz" |
| `[word]` | optional | `play [the] quiz` | "play quiz", "play the quiz" |
| `(a\|b)` | one of | `(play\|start) the quiz` | "play the quiz", "start the quiz" |
| `[a\|b]` | optionally one of | `play [the\|a] quiz` | "play quiz", "play the quiz", "play a quiz" |
| `word[s]` | optional letters | `chain[s]` | "chain", "chains" |
| `{slot}` | any words, handed to the plugin | `quiz me on {topic}` | "quiz me on french history" |

Rules the loader enforces. A plugin that breaks one is not loaded:

1. **At least two words that are always said.** Words inside `[ ]` and `{ }` do not count.
   `play {game}` has one and is refused; `play the {game} game` has three.
2. **It must not match an everyday request.** Plugins are tried *before* Home Assistant, so a broad
   trigger would steal "turn on the lights" or "set a timer for five minutes". The loader tests
   every trigger against a list of such requests and refuses a plugin that matches any.
3. **No two plugins may share a trigger.**

Guidance beyond the rules:

- **Start with a verb and name the thing:** "play the guessing game", "start the word chain
  game". Two or three distinctive words are enough.
- **Do not add "please" or "hey Jarvis" yourself.** If a request does not match as said, the
  platform tries it again without polite words at either end ("hey Jarvis", "please", "can
  you", "could you", "for me", "thanks"). Other extra words still prevent a match.
- **Give two or three phrasings,** the ways someone would actually ask.
- **Think about how it is heard.** The recogniser writes what it hears: "follow up" may arrive as
  "followup", so the demo's trigger is `test [the] follow[ ]up`. Avoid rare words and names it will
  misspell.
- **Apostrophes are part of a word.** `let's` in a trigger does not match "lets", which is how it
  is often heard; write `(let's|lets)`. Likewise two words that may be heard as one need
  `sound[ ]quiz`.
- **A `{slot}` swallows everything,** so keep fixed words on both sides of it where you can, and
  never put two slots side by side.

## 4. `plugin.py`

The file defines one or more of these three functions, exactly as written:

```python
async def run(jarvis, request):        # a trigger phrase was said
    ...

async def on_event(jarvis, event):     # an event the plugin listens for fired
    ...

async def on_schedule(jarvis, job):    # one of the plugin's schedules is due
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

Every `jarvis.` call that speaks, listens, plays, waits or touches the home is `await`ed.
Forgetting `await` is the most common mistake: the line then does nothing.

### What you may import

- Python's standard library.
- From the platform, only `jarvis_core.sdk`: `Stopped`, `HomeError`, `NotAllowed`, `number_words`,
  `parse_number`, `parse_yes_no`, `best_choice`.

Nothing else from `jarvis_core`, and no third-party library unless the person who asked for the
plugin has approved adding it to the project.

Do not use: `print` or `input`; the `random` module (use `jarvis.random`); `datetime.now()`,
`date.today()` or `time.time()` (use `jarvis.now()`); `time.sleep` (it freezes the whole hub; use
`await jarvis.wait(seconds)`); threads or subprocesses; files of your own (use
`jarvis.store`); the network (use `jarvis.home` for the home; nothing else is reachable).

## 5. The `jarvis` object: talking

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
  you `ask` (the hub speaks, then listens) or when the function returns (the hub speaks, and it is
  over). `play` and `wait` also end a turn: section 6.
- So `say("Correct.")` followed by `ask("Next question: ...")` is heard as one utterance: "Correct.
  Next question: ..."
- If `run` returns having said nothing in that turn, the hub says "Okay."

The three `ask_...` helpers do the tedious part. If the answer is not understood they ask again, up
to `retries` more times, with a short reprompt, and if it is still not understood they return
`None`. The reprompts:

| Helper | Asks again with |
|---|---|
| `ask_number` with both `low` and `high` | "I need a number from one to ten." This one line is used whether the answer was not a number or was out of range |
| `ask_number` otherwise | "I did not catch a number. Try again." |
| `ask_number(..., reprompt="...")` | your text instead, in both cases |
| `ask_yes_no` | "Was that a yes or a no?" |
| `ask_choice` | "Please say easy or hard." (your choices, joined with "or") |

**Always handle `None`**: say something and either carry on with a default or end. Never loop
forever on an answer you cannot understand.

`ask_choice` matches loosely on purpose: "the hard one" and "hart" both pick `"hard"`. Keep choices
short, distinct, and not sounding alike.

With plain `ask` you get the raw text and do your own matching. It arrives as the recogniser wrote
it: mixed case, with punctuation, numbers sometimes as digits and sometimes as words, and with
mishearings. It can be an empty string. Compare loosely.

The helpers behind the `ask_...` calls can be used on any text:

| Helper | Returns |
|---|---|
| `parse_number(text)` | The first whole number in the text, or `None`. Digits of any size; words from zero to one hundred. "three or four" is 3. A single-word answer of "to", "too", "for", "won", "ate" or "oh" counts as 2, 2, 4, 1, 8 or 0, because that is how the recogniser writes those numbers; inside a longer sentence those words are ignored. Decimals and negatives give `None` |
| `parse_yes_no(text)` | `True`, `False`, or `None` if the text holds neither a yes word nor a no word, or holds both |
| `best_choice(text, choices)` | One of `choices` exactly as written, or `None`. A choice wins if all its words are in the text ("I think Rome" picks "Rome"), or if the text or one word of it is a close spelling ("eazy" picks "easy"). Use it for open answers too: `best_choice(answer, ["Paris"])` is `"Paris"` or `None` |
| `number_words(n)` | The number as words for 0 to 100 ("forty two"); outside that range, the digits as a string |

### Stopping

The user can always leave. If the whole answer to any question is one of these, then `ask` (and the
`ask_...` helpers) raises `Stopped` instead of returning: **"stop"**, **"stop it"**, **"stop the
game"**, **"end the game"**, **"cancel"**, **"quit"**, **"exit"**, **"never mind"**, **"that's
enough"**, **"I'm done"**. Polite words at either end are ignored, so "please stop" and "stop,
thanks" count. A longer answer that merely contains one ("don't stop the music") is an ordinary
answer.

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
  spot with "Okay, stopped.", and whatever goodbye it had said is lost. You cannot switch stopping
  off.

Do not use those words as valid answers in your own questions.

### Remembering things

`jarvis.store` is a dictionary that belongs to your plugin alone. It is saved to disk after every
turn, and when `on_event` or `on_schedule` returns, and is still there after a restart.

```python
plays = jarvis.store.get("plays", 0) + 1
jarvis.store["plays"] = plays
```

- Use it for high scores, counts, preferences, where someone got to.
- Only JSON types: strings, numbers, booleans, `None`, lists, and dictionaries with string keys.
- It is shared by everything your plugin does: every conversation, on every hub in the house, and
  its `on_event` and `on_schedule`. That is how an event can leave a note for a later conversation.
- Keep it small. It is not a database.
- Ordinary variables inside a function are how you remember things *during* one conversation.

### Chance

`jarvis.random` is a `random.Random`. Use it for every random choice (`jarvis.random.randint(1, 10)`,
`jarvis.random.choice(items)`, `jarvis.random.sample(items, 3)`). Tests fix its seed, so a game
plays out the same way every time they run. The `random` module would make your tests flaky.

### Logging

`jarvis.log` is a standard logger: `jarvis.log.info("round finished")`. **Never log what the user
said,** and never put it in an exception message. The log is for what the plugin did.

### The date and time

`jarvis.now()` returns the date and time now, as a `datetime` in the home's time zone. Use it for
every "today", "this evening" or "a week ago": `jarvis.now().date().isoformat()` is a good thing to
keep in `jarvis.store`. Tests set it (section 11); the `datetime` module's own clock cannot be set
and would make date-dependent tests fail on other days. It is not awaited.

### Also there

`jarvis.name` is your plugin's name.

## 6. Sound, waiting, and speaking without being asked

| Call | What it does |
|---|---|
| `await jarvis.play(media)` | Plays a sound or music clip on the hub and returns when it has finished playing |
| `await jarvis.wait(seconds)` | Does nothing for that long (at most an hour), then carries on |

`media` is a Home Assistant media id. A file the owner has put in Home Assistant's media folder is
`"media-source://media_source/local/<file name>"`, for example
`"media-source://media_source/local/jarvis_test_tune.wav"`. Ask whoever requested the plugin which
media exist; do not invent ids. Sound goes through the hub's own volume limit; a plugin cannot make
it louder.

The order you write is the order it is heard:

```python
await jarvis.say("Here is the first one.")
await jarvis.play(CLIP)
answer = await jarvis.ask("What song was that?")
```

is heard as: "Here is the first one." (the clip) "What song was that?", and then the hub listens.

### In a conversation, and on its own

There is one thing to understand about how this works, because it explains every rule below.

- A plugin started by a trigger is **in a conversation**: someone is waiting for a reply.
- The first time it calls `play` or `wait`, the reply is given at once (whatever was said so far),
  the conversation ends, and the plugin carries on **on its own**. From then on, what it says is
  spoken by the hub unasked.
- If it then calls `ask`, the hub asks the question unasked and listens. When the answer comes, the
  plugin is back in a conversation, exactly as before.
- `on_event` and `on_schedule` start on their own, since nobody spoke.

You do not have to track which state you are in: `say`, `ask`, `play` and `wait` work in both. But
it has consequences:

1. **Say something before the first `play` or `wait`.** It becomes the reply to the request. With
   nothing said, the reply is "Okay."
2. **The 20-second limit applies only in a conversation** (section 10). On its own a plugin may take
   as long as it likes, which is what lets it play a long clip or wait ten minutes.
3. **After a `wait`, or at the start of `on_event` and `on_schedule`, the hub plays a short
   attention chime** before speaking, because the listener was not expecting it. Straight after a
   reply or a clip there is no chime.
4. **Speaking unasked interrupts the room.** Do it rarely and briefly. Never from a schedule that
   runs often.
5. **If the user does not answer a question the hub asked unasked,** the plugin simply never
   continues (as with any unanswered question).
6. **All of this needs the link to Home Assistant, and the platform checks it at the right
   moment.** The first `play` or `wait` checks the home *before* leaving the conversation. If the
   home is down it raises `HomeError` (section 7) while the plugin can still be heard: catch it,
   `say` what went wrong, and return. `say` and `ask` inside a conversation never need the home.
7. **Once on its own, `say` never raises.** If the hub cannot be reached at that point, the words
   are lost and the failure is logged; the plugin is not told. `play`, `wait` and `ask` on their
   own do raise `HomeError`, but there is then nobody to tell. So do not write an apology after a
   failure that happens on its own; it will not be heard. A media id that does not exist fails
   this way: the reply has been given, `play` raises, and the rest is silence.

### Putting things back

If a plugin changes something for the length of a game (dims a lamp, say), undo it in a `finally`:

```python
async def run(jarvis, request):
    await jarvis.home.call("light.turn_off", LAMP)
    try:
        await play_the_game(jarvis)
    finally:
        await jarvis.home.call("light.turn_on", LAMP)
```

The `finally` runs however the game ends: normally, on `Stopped`, on an error, and when the user
walks away from a question and the plugin is dropped five minutes later. In that last case the
function is cancelled where it waits, so do only quick tidying there, and do not `ask`.

## 7. The home

`jarvis.home` reads and changes things in Home Assistant.

| Call | What it does | Returns |
|---|---|---|
| `await jarvis.home.state(entity_id)` | Reads one entity | a state object, or `None` if there is no such entity |
| `await jarvis.home.is_on(entity_id)` | Shorthand | `True` if the entity exists and its state is `"on"` |
| `await jarvis.home.call(service, entity_id=None, **options)` | Calls a service | nothing |
| `await jarvis.home.fire(event_type, data=None)` | Fires an event for other plugins and automations | nothing |

```python
light = await jarvis.home.state("light.desk")
if light is not None and light.is_on:
    await jarvis.home.call("light.turn_off", "light.desk")
await jarvis.home.call("light.turn_on", ["light.desk", "light.shelf"], brightness_pct=40)
```

- A state object has `entity_id`, `state` (always a string: `"on"`, `"off"`, `"21.5"`,
  `"unavailable"`), `attributes` (a dictionary) and `is_on`.
- `service` is written `"domain.service"`. `entity_id` is one id or a list. Other keyword arguments
  are the service's own options.
- Ask whoever requested the plugin for the exact entity ids and services. Do not guess them.

### Permission: the `[home]` table

A plugin may only touch what its `plugin.toml` lists. Anything else raises `NotAllowed`, and the
loader shows the list to the person installing the plugin.

```toml
[home]
entities = ["light.desk", "sensor.outside_*"]
call = ["light.turn_on", "light.turn_off"]
fire = ["quiz_finished"]
listen = ["hub_alarm_started"]
```

| Key | Lists | Used by |
|---|---|---|
| `entities` | Entities the plugin may read **and** act on. `*` and `?` are wildcards | `state`, `is_on`, and the `entity_id` of `call` |
| `call` | Services it may call, as `"domain.service"`. Wildcards allowed | `call` |
| `fire` | Event types it may fire. Wildcards allowed | `fire` |
| `listen` | Event types that start `on_event`. Exact names only | section 8 |

Ask for as little as the plugin needs: named entities, not `light.*`; never `*`. A call needs both
its service in `call` and every target in `entities`.

### When the home fails

Every `jarvis.home` call, and `play`, `wait` and speaking unasked, can raise `HomeError`: Home
Assistant is unreachable, refused, or rejected the call. `NotAllowed` is a kind of `HomeError`.

```python
from jarvis_core.sdk import HomeError

try:
    await jarvis.home.call("light.turn_on", "light.desk")
except HomeError:
    await jarvis.say("I could not reach the lights.")
    return
```

Catch it where the plugin can say something useful. Uncaught, it ends the plugin with "Sorry,
something went wrong with that."

Nothing a plugin reads from the home leaves the house.

## 8. Starting without being spoken to

### Events

An event is something that happened in the home, with a name and some data. To react to one, list
its exact name under `[home] listen` and define `on_event`:

```toml
[home]
listen = ["hub_alarm_started"]
```

```python
async def on_event(jarvis, event):
    jarvis.store["alarms"] = jarvis.store.get("alarms", 0) + 1
```

`event.type` is the name and `event.data` is a dictionary. `on_event` is called once per event, for
every event type in the list; check `event.type` if you listen for more than one.

Events the hub itself fires:

| Event | When | Data |
|---|---|---|
| `hub_alarm_started` | an alarm begins to ring | `alarm_id` |
| `hub_alarm_stopped` | an alarm stops | `alarm_id`, `reason` (`"caught"`, `"user"` or `"timeout"`) |

Other event names come from whoever requested the plugin. A plugin can also invent and fire its own
(`jarvis.home.fire`), for another plugin or an automation to hear; give such events a distinctive
name starting with the plugin's name.

### Schedules

```toml
[[schedule]]
name = "morning"
at = "07:30"

[[schedule]]
name = "check"
every = "15m"
```

```python
async def on_schedule(jarvis, job):
    if job.name == "morning":
        ...
```

| Key | Meaning |
|---|---|
| `name` | Lower-case letters, digits, underscores. Passed to the function as `job.name` |
| `at` | A 24-hour time, `"HH:MM"`, in the home's time zone. Runs once a day |
| `every` | A number and a unit: `"90s"`, `"15m"`, `"2h"`. At least 30 seconds. The first run is one whole interval after the service starts |

Exactly one of `at` or `every` per schedule.

- **Missed runs are skipped.** If the service was not running at an `at` time, that day's run does
  not happen; when the service starts after the time has passed, it waits for tomorrow. `every`
  starts counting afresh.
- **A schedule never overlaps itself.** If its last run has not finished (it asked a question and
  is still waiting, say), the next one is skipped.
- **`on_schedule` is not told the time.** `job` has only `name`. Use `jarvis.now()`.

### Rules for both

- There is no `request`: nobody said anything.
- The plugin is on its own from the start (section 6). What it says is spoken unasked, after a
  chime, by the house's default hub.
- **Most events and schedules should say nothing.** Record something in `jarvis.store`, change
  something in the home, and return. Speak only when the listener would want to be interrupted.
- **Do not speak while an alarm or timer is ringing.** On `hub_alarm_started`, stay silent. A
  schedule that speaks should first check the entity `input_boolean.hub_alarm_ringing`, which is
  `"on"` while an alarm rings (list it under `[home] entities`), and stay silent if it is.
- An error in `on_event` or `on_schedule` is logged; if the plugin had started speaking, the hub
  says "Sorry, something went wrong with that."

## 9. The `request` object

Passed to `run` only.

| Attribute | Meaning |
|---|---|
| `request.text` | The words that started the plugin |
| `request.slots` | A dictionary of the words that filled each `{slot}` in the trigger that matched, as the recogniser wrote them but with punctuation removed; compare them in lower case. Use `request.slots.get("topic", "")`, because a slot only exists if the trigger that matched had it |
| `request.language` | The language code, normally `"en"` |
| `request.device_id` | Which hub it came from, or `None` in tests and the console |

A plugin with several triggers tells them apart by `request.text` or by which slots are present.

## 10. Writing for the ear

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
- **Be quick.** In a conversation, each turn has 20 seconds before the hub gives up on the plugin;
  aim to answer at once.
- **Say when it is over.** End with a closing line, not silence.
- **Say what a sound is before playing it,** and keep clips short unless the clip is the point.

## 11. Testing

Every plugin has tests, in `test_<name>.py` inside its folder. They drive the real loader, trigger
matcher and runner, with no hub, no Home Assistant and no network. The home is a stand-in that
remembers what the plugin did to it, and time passes at once: a `wait(600)` returns immediately.

```python
from jarvis_core.testing import PluginTester

PLUGIN = PluginTester("my_plugin")


def test_a_whole_conversation():
    talk = PLUGIN.conversation()
    assert talk.say("play the word chain game") == "Word chain. Easy or hard?"
    assert talk.listening
    assert talk.say("easy").startswith("I will start.")
    ...
    assert talk.say("stop") == "You made a chain of two. Thanks for playing."
    assert talk.finished
```

### Starting and answering

| Call | Meaning |
|---|---|
| `PluginTester("name")` | Loads the plugin from `jarvis-core/plugins/name`. A path to any plugin folder also works. Raises `PluginError` with the reason if the plugin cannot be loaded |
| `PLUGIN.conversation(seed=0, store=None, home=None, now=None)` | A fresh start. `jarvis.random` is exactly `random.Random(seed)`, with nothing drawn from it beforehand. `store={...}` sets the saved data beforehand (`store={}` for none); without it, the data left by earlier conversations from the same tester is used. `home={...}` sets the entities in the stand-in home (below). `now=datetime(...)` is what `jarvis.now()` returns; without it, noon on 1 January 2030 |
| `talk.now = datetime(...)` | Changes what `jarvis.now()` returns from here on |
| `talk.say(text)` | Says `text` to the hub. The first `say` must match a trigger, or it raises `AssertionError`; so does a `say` after it is over |
| `talk.event(type, data=None)` | Fires an event at the plugin, starting `on_event`. Raises `AssertionError` if the plugin does not listen for it |
| `talk.schedule(name)` | Runs the schedule as if it had come due, starting `on_schedule` |
| `talk.tick(now)` | Tells the scheduler what time it is (a `datetime`), to test *when* a schedule fires, and sets `talk.now` to match. The first tick only starts the clock. The service counts as running between ticks, however far apart they are, so a tick after an `at` time fires that day's run; to test a missed run, make the *first* tick later than the `at` time |
| `talk.abandon()` | Walks away: the question the plugin asked is never answered, as after five minutes of silence on the hub. The function is ended and its `finally` blocks run |
| `later(now, minutes=5)` | Imported from `jarvis_core.testing` beside `PluginTester`: `now` plus a time difference, for readable `tick` tests |
| `PLUGIN.matches(text)` | Whether `text` would start the plugin |
| `PLUGIN.schedules`, `PLUGIN.listens_for` | The schedule names and event types the plugin declares |

`say`, `event`, `schedule` and `tick` all **return everything the hub then says**, as one string:
the reply and anything spoken unasked afterwards, up to the moment the hub listens for an answer or
goes quiet. It is `""` if the hub says nothing. To answer a question, `say` again, whether the
question was a reply or was asked unasked.

### Looking at what happened

| Attribute | Meaning |
|---|---|
| `talk.listening` | `True` if the plugin asked a question and is waiting |
| `talk.finished` | `True` if, after the last call, the plugin is neither waiting for an answer nor still running. `event`, `schedule` and `tick` can be called again afterwards; only `say` cannot |
| `talk.failed` | `True` if a plugin function ended in an error or a timeout during the last call, whether in a conversation or on its own |
| `talk.store` | The plugin's saved data now |
| `talk.calls` | Every service called, in order: a list of `(service, data)`, for example `[("light.turn_on", {"entity_id": "light.desk"})]` |
| `talk.state(entity_id)` | An entity's state in the stand-in home, or `None` |
| `talk.played` | Every media id played, in order |
| `talk.fired` | Every event fired, in order: a list of `(type, data)` |
| `talk.heard` | What came out of the hub **unasked**, in order: `("say", text)`, `("play", media)` and `("chime", "")`. Replies inside a conversation are not in it; a reply is always heard in full before anything in `heard` that follows it. Use it to check the order of speech and sound |
| `talk.transcript` | A list of `(what happened, what the hub said)` pairs |
| `talk.home.unreachable = True` | Makes every home call fail from then on, to test `HomeError` handling |

### The stand-in home

`home={"light.desk": "on", "sensor.temp": ("21.5", {"unit": "C"})}` gives it entities: a state, or a
state and attributes. Entities you do not list do not exist: `state()` returns `None` for them, and
a call that targets one is recorded in `talk.calls` but changes nothing. `turn_on`, `turn_off` and
`toggle` on an entity that exists change its state to `"on"` or `"off"`; every other service is
only recorded. An event the plugin fires is delivered straight back to
its own `on_event` if it listens for that event.

```python
def test_it_turns_the_light_off():
    talk = PLUGIN.conversation(home={"light.desk": "on"})
    assert talk.say("dim the desk for the game") == "Lights down."
    assert talk.state("light.desk") == "off"
    assert talk.calls == [("light.turn_off", {"entity_id": "light.desk"})]
```

### What to test, at least

1. **The whole happy path,** start to finish, with exact speech.
2. **Every trigger phrasing** starts the plugin, and a near-miss does not (`PLUGIN.matches`).
3. **Stopping** at the first question and in the middle.
4. **An answer that is not understood,** twice in a row.
5. **Saved data:** what is written, and that a second conversation sees it.
6. **Each branch** of the conversation.

And if the plugin uses them:

7. **The home:** the exact `talk.calls`, the resulting `talk.state`, a missing entity (`None`), and
   `talk.home.unreachable = True`.
8. **Sound:** `talk.played`, and with `talk.heard` that speech and sound come in the right order.
9. **Events:** each event type it listens for, with `talk.event`, including the ones that should
   stay silent (`== ""`).
10. **Schedules:** each one with `talk.schedule`, and at least one check with `talk.tick` that it
    fires when intended.
11. **Dates:** anything that depends on the day, with `now=` and `talk.now`.
12. **Walking away:** if the plugin changed the home, `talk.abandon()` at a question and check it
    was put back.

When the outcome depends on chance, either pass a `seed` and work out what it will produce the same
way the plugin does (see `demo_guessing_game`'s tests), or set up `store` so the path is fixed.

A test cannot import `plugin.py` by name. If a test needs the plugin's own data, such as its list
of questions, repeat the data in the test file.

Run them, from the repository's top folder:

    .\.venv\Scripts\python.exe -m pytest jarvis-core/plugins/my_plugin

On Linux or macOS the interpreter is `.venv/bin/python`. `jarvis_core.testing` is importable under
`pytest` run this way; a script of your own would need `jarvis-core` on its `PYTHONPATH`.

## 12. Trying it out

**Check that it loads.** From `jarvis-core/`:

    ..\.venv\Scripts\python.exe -m jarvis_core plugins

Each plugin is listed as `ok` with its triggers, events, schedules and what it may use in the home,
or `LEFT OUT` with the reason. The command's exit code is 1 if any plugin was left out.

**Talk to it by typing.** From `jarvis-core/`:

    ..\.venv\Scripts\python.exe -m jarvis_core console --no-claude

```text
you> test the sound
jarvis> Here is the test tune.    [plugin:demo_sound]
        (the hub plays media-source://media_source/local/jarvis_test_tune.wav)
jarvis> Did you hear a tune?    [spoken by the hub unasked]
...> yes
jarvis> Good. Sound works.    [plugin:demo_sound]
```

The `...>` prompt means the plugin is waiting for an answer.

| Console command | Does |
|---|---|
| `/plugins` | Lists the plugins |
| `/event NAME` | Fires an event at the plugins that listen for it |
| `/schedule PLUGIN NAME` | Runs one of a plugin's schedules now |
| `/set ENTITY STATE` | Sets an entity's state in the pretend home, for example `/set light.desk on` |
| `/new` | Starts a new conversation |
| `/quit` | Leaves |

The console never touches the real home. Plugins get a stand-in: every entity exists and starts
"off" (use `/set` to change one), service calls and events are printed, sound is described instead
of played, and a `wait` really waits. `/event` and `/schedule` print which plugins ran, since a
plugin that reacts silently shows nothing else. Schedules run on the computer's clock while the
console is open, and `jarvis.now()` is the computer's clock.

Unlike the tests, the console uses real saved data, in `jarvis-core/data/<name>.json` (a folder git
ignores). A game played there counts towards the plugin's saved scores on that machine. Other
plugins write there too when an event reaches them. Files in `jarvis-core/data/` are the one thing
outside your plugin's folder you may delete; delete yours to start clean.

**Edit while it runs.** Save `plugin.py` or `plugin.toml` and the next request uses the new version;
there is nothing to restart. Anything already in progress finishes on the old version. If an edit
breaks the plugin, the console prints why and the other plugins carry on.

## 13. Checklist: when is a plugin done

- [ ] The folder, `name` and test file name agree, and nothing outside the folder was touched.
- [ ] `python -m jarvis_core plugins`, run from `jarvis-core/` as in section 12, lists it as `ok`.
- [ ] `python -m pytest jarvis-core/plugins/<name>`, run from the top folder as in section 11,
      passes, and covers the points listed there.
- [ ] `python -m pytest` from the top folder still passes in full.
- [ ] Every `ask...` result that can be `None` is handled.
- [ ] The user can stop at every question, and stopping leaves saved data sensible.
- [ ] No loop can run forever: each has a limit or an exit.
- [ ] Every line of speech follows section 10.
- [ ] Only allowed imports; no `print`, `random` module, `time.sleep`, files or network.
- [ ] Nothing the user said is logged.
- [ ] `[home]` lists only what the plugin needs, by name where possible.
- [ ] Every call that can raise `HomeError` is handled where the plugin can say something useful.
- [ ] Anything spoken unasked is rare, brief, and never over a ringing alarm.
- [ ] It was played through once in the console.

In your report, list what the plugin asks for in `[home]` and any media ids, entity ids or event
names it relies on, so the person installing it can check they exist.

## 14. What happens when things go wrong

| Situation | What the user hears | What happens |
|---|---|---|
| A function raises an error in a conversation | "Sorry, something went wrong with that." | The conversation ends; the error is in the service's log; other plugins are unaffected |
| A function raises an error while on its own | the same, spoken by the hub | The same |
| A turn of a conversation takes more than 20 seconds | "Sorry, that took too long." | The plugin is cancelled |
| The user never answers a question | nothing | After five minutes the plugin is dropped. `ask` never returns in that case, so code after it does not run |
| The plugin cannot be loaded | nothing; its trigger simply does nothing | It is listed as `LEFT OUT` with the reason |
| Something in `jarvis.store` is not a JSON type | the reply is spoken normally | Nothing is saved, and the log says so |
| The plugin touches something not in `[home]` | whatever the plugin says on `NotAllowed`, else the apology | `NotAllowed` is raised; nothing is done to the home |
| Home Assistant is unreachable | whatever the plugin says on `HomeError`, else the apology | `HomeError` is raised |
| A media id does not exist | the reply so far, then silence | Home Assistant rejects it and `HomeError` is raised from `play`, by which time the plugin is on its own and cannot be heard |
| The hub cannot be reached while a plugin speaks on its own | nothing | The words are lost and the failure is logged; `say` does not raise |

## 15. What plugins cannot do

- **Ask Claude anything.** Plugins are plain Python. Questions nothing else handles go to Claude by
  another route; a plugin is not part of it.
- **Use the internet,** or anything outside the home.
- **Choose which hub speaks unasked.** In a conversation it is the hub that was spoken to; from an
  event or schedule it is the house's default hub.
- **Play sound and listen at the same time,** or be interrupted mid-clip by the wake word in a way
  the plugin can see. `play` returns when the clip ends.
- **Show anything.** There is no screen.
- **Run something missed while the service was off.**
- **Know whether something spoken unasked was actually heard.**
- **Be told when one entity changes.** A plugin reads states when it runs; to react to a change,
  someone must fire an event for it.

Do not try to work around these.

## 16. Examples to read

All in `jarvis-core/plugins/`. They are test plugins, deliberately plain, and between them use every
feature.

| Plugin | Shows |
|---|---|
| `demo_follow_up` | The smallest useful plugin: one `ask_number`, handling `None` |
| `demo_echo` | A `{slot}`, several `say` calls in one turn, `jarvis.store` |
| `demo_guessing_game` | The shape of a game: `ask_choice`, a loop of guesses, `jarvis.random`, a best score in the store, "play again?", and a tidy end on `Stopped` |
| `demo_sound` | Say, `play`, then ask: the order a music game needs. Handling `HomeError` from `play` |
| `demo_ask_later` | `wait`, then the hub asks a question unasked and hears the answer |
| `demo_home` | `[home]` permissions, `state`, `call`, `is_on`, a missing entity, `NotAllowed` and `HomeError` |
| `demo_events` | `fire`, `[home] listen`, `on_event`, one event that speaks and one that stays silent, two triggers told apart by `request.text` |
| `demo_schedule` | `[[schedule]]` and `on_schedule`, silent, leaving a count in the store for a later conversation |

`demo_guessing_game` is the one to copy from when building a game, and `demo_sound` shows how to
add clips to it. Each plugin's tests show how to test what it does.
