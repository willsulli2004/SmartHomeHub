"""What a plugin is given to work with.

A plugin's functions each receive a Jarvis object: `run(jarvis, request)` when
its trigger phrase is heard, `on_event(jarvis, event)` when an event it listens
for fires, and `on_schedule(jarvis, job)` when one of its schedules is due.
Everything a plugin may do goes through that object; a plugin imports nothing
else from jarvis_core except the names in this file.

The full guide is docs/plugin-guide.md.
"""

from __future__ import annotations

import difflib
import fnmatch
import logging
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

__all__ = [
    "Event",
    "HomeError",
    "Jarvis",
    "Job",
    "NotAllowed",
    "PluginRequest",
    "State",
    "Stopped",
    "best_choice",
    "number_words",
    "parse_number",
    "parse_yes_no",
]


class Stopped(Exception):
    """Raised inside `ask` when the user says "stop", "cancel" or similar.

    A plugin may catch it to say goodbye (for example a final score) and must
    then return. A plugin that does not catch it is ended with "Okay, stopped."
    """


class HomeError(Exception):
    """Home Assistant could not be reached, refused, or failed to do what was asked.

    Also raised when a plugin needs the hub's speaker outside a conversation
    and no hub is configured.
    """


class NotAllowed(HomeError):
    """The plugin tried something its plugin.toml does not list under [home]."""


@dataclass(frozen=True)
class PluginRequest:
    """What the user said to start the plugin."""

    text: str
    # The words that filled each {slot} of the trigger that matched.
    slots: dict[str, str] = field(default_factory=dict)
    language: str = "en"
    # The satellite it came from, if any.
    device_id: str | None = None


@dataclass(frozen=True)
class Event:
    """An event from Home Assistant that the plugin listens for."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Job:
    """One of the plugin's schedules, now due."""

    name: str


@dataclass(frozen=True)
class State:
    """What Home Assistant knows about one entity."""

    entity_id: str
    state: str
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def is_on(self) -> bool:
        return self.state == "on"


@dataclass(frozen=True)
class Permissions:
    """What a plugin's manifest lets it do in the home. Patterns may use * and ?."""

    entities: tuple[str, ...] = ()  # entities it may read and act on
    call: tuple[str, ...] = ()      # services it may call, as "domain.service"
    fire: tuple[str, ...] = ()      # events it may fire
    listen: tuple[str, ...] = ()    # events that start its on_event

    @staticmethod
    def allows(patterns: tuple[str, ...], name: str) -> bool:
        return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)


# ---- understanding short answers -------------------------------------------------

_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
          "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
          "nineteen"]  # fmt: skip
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90}  # fmt: skip
# Speech-to-text sometimes writes the sound-alike instead of the number. These
# are only trusted when they are the whole answer.
_SOUND_ALIKES = {"won": 1, "to": 2, "too": 2, "for": 4, "ate": 8, "oh": 0}

_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "correct", "right", "affirmative",
        "absolutely", "definitely", "please", "true"}  # fmt: skip
_NO = {"no", "nope", "nah", "negative", "never", "wrong", "incorrect", "false", "not"}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+", text.lower().replace("-", " "))


def number_words(number: int) -> str:
    """A whole number from 0 to 100 as words, for speech: 42 -> "forty two".

    Numbers outside that range come back as digits.
    """
    if 0 <= number < 20:
        return _UNITS[number]
    if 20 <= number < 100:
        tens = next(word for word, value in _TENS.items() if value == number - number % 10)
        return tens if number % 10 == 0 else f"{tens} {_UNITS[number % 10]}"
    if number == 100:
        return "one hundred"
    return str(number)


def parse_number(text: str) -> int | None:
    """The first whole number in `text`, as digits or words, or None.

    Understood: digits of any size ("7", "I'll say 42", "250"), and words from
    zero to one hundred ("seven", "twenty one", "a hundred"). When the answer
    is a single word, the sound-alikes "to", "too", "for", "won", "ate" and "oh"
    count as 2, 2, 4, 1, 8 and 0, because speech-to-text writes them that way.
    A decimal ("2.5") or a negative ("minus one") is not a whole number: None.
    """
    lowered = text.lower()
    if re.search(r"\d[.,]\d", lowered) or re.search(r"(^|\s)(minus|negative)\s|-\s*\d", lowered):
        return None
    words = _words(text)
    if "hundred" in words:
        return 100  # "a hundred", "one hundred": the "one" must not be read as 1
    for index, word in enumerate(words):
        if word.isdigit():
            return int(word)
        if word in _UNITS:
            return _UNITS.index(word)
        if word in _TENS:
            following = words[index + 1] if index + 1 < len(words) else ""
            ones = _UNITS.index(following) if following in _UNITS[1:10] else 0
            return _TENS[word] + ones
    if len(words) == 1 and words[0] in _SOUND_ALIKES:
        return _SOUND_ALIKES[words[0]]
    return None


def parse_yes_no(text: str) -> bool | None:
    """True for a yes ("yes", "yeah", "sure", "okay", "please"...), False for a no
    ("no", "nope", "not now"...), None if the answer holds neither or both."""
    words = set(_words(text))
    yes, no = bool(words & _YES), bool(words & _NO)
    if yes == no:
        return None
    return yes


def best_choice(text: str, choices: list[str]) -> str | None:
    """Which of `choices` the user most likely said, or None.

    Returns the choice exactly as written in `choices`. A choice whose words all
    appear in the answer wins ("the hard one" -> "hard"); otherwise a close
    spelling of the whole answer or of one word in it is accepted ("eazy" ->
    "easy"), because speech-to-text mishears names. Short words need to be
    nearly exact. None if nothing is close.
    """
    said = _words(text)
    said_text = " ".join(said)
    for choice in choices:
        wanted = _words(choice)
        if wanted and all(word in said for word in wanted):
            return choice
    by_normal = {" ".join(_words(choice)): choice for choice in choices}
    close = difflib.get_close_matches(said_text, list(by_normal), n=1, cutoff=0.75)
    if close:
        return by_normal[close[0]]
    for word in said:
        close = difflib.get_close_matches(word, list(by_normal), n=1, cutoff=0.8)
        if close:
            return by_normal[close[0]]
    return None


# ---- the object a plugin talks through --------------------------------------------


class _Channel(Protocol):
    """How a Jarvis object reaches the hub. Implemented by the plugin manager."""

    def say(self, text: str) -> None: ...
    async def ask(self) -> str: ...
    async def play(self, media: str) -> None: ...
    async def wait(self, seconds: float) -> None: ...


class _Backend(Protocol):
    """How a PluginHome reaches Home Assistant. Implemented by home.py and the test fake."""

    async def call(self, domain: str, service: str, data: dict[str, Any], *, timeout: float = 30.0) -> None: ...
    async def state(self, entity_id: str) -> State | None: ...
    async def fire(self, event_type: str, data: dict[str, Any]) -> None: ...


class PluginHome:
    """A plugin's view of the home: `jarvis.home`.

    Only what the plugin's manifest lists under [home] is allowed; anything
    else raises NotAllowed. If Home Assistant cannot be reached, or refuses,
    HomeError is raised.
    """

    def __init__(self, permissions: Permissions, backend: _Backend | None) -> None:
        self._permissions = permissions
        self._backend = backend

    def _need_backend(self) -> _Backend:
        if self._backend is None:
            raise HomeError("Jarvis Core is not connected to Home Assistant")
        return self._backend

    def _check_entities(self, entity_ids: list[str]) -> None:
        for entity_id in entity_ids:
            if not Permissions.allows(self._permissions.entities, entity_id):
                raise NotAllowed(f"plugin.toml does not list the entity {entity_id!r} under [home] entities")

    async def call(self, service: str, entity_id: str | list[str] | None = None, **data: Any) -> None:
        """Call a Home Assistant service, for example

            await jarvis.home.call("light.turn_on", "light.desk", brightness_pct=40)

        `service` is "domain.service". `entity_id` is one entity or a list.
        Extra keyword arguments are the service's own options.
        """
        domain, _, name = service.partition(".")
        if not domain or not name:
            raise ValueError(f"a service is written 'domain.service', not {service!r}")
        if not Permissions.allows(self._permissions.call, service):
            raise NotAllowed(f"plugin.toml does not list the service {service!r} under [home] call")
        if entity_id is not None:
            ids = [entity_id] if isinstance(entity_id, str) else list(entity_id)
            self._check_entities(ids)
            data = {**data, "entity_id": ids if len(ids) != 1 else ids[0]}
        await self._need_backend().call(domain, name, dict(data))

    async def state(self, entity_id: str) -> State | None:
        """What Home Assistant knows about an entity, or None if there is no such entity."""
        self._check_entities([entity_id])
        return await self._need_backend().state(entity_id)

    async def is_on(self, entity_id: str) -> bool:
        """True if the entity exists and its state is "on"."""
        state = await self.state(entity_id)
        return state is not None and state.is_on

    async def fire(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        """Fire a Home Assistant event, for other plugins and automations to react to."""
        if not Permissions.allows(self._permissions.fire, event_type):
            raise NotAllowed(f"plugin.toml does not list the event {event_type!r} under [home] fire")
        await self._need_backend().fire(event_type, dict(data or {}))


class Jarvis:
    """A plugin's handle on the hub.

    Attributes a plugin may use:
        name    the plugin's name
        log     a logger; never log what the user said
        random  a random.Random. Use it instead of the random module, so tests
                can fix the outcome
        store   a dict that is saved to disk and survives restarts. JSON types
                only: str, int, float, bool, None, list, dict
        home    the home: services, states and events (see PluginHome)
    """

    def __init__(
        self,
        name: str,
        store: dict[str, Any],
        rng: random.Random,
        channel: _Channel,
        home: PluginHome,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._clock = clock
        self.name = name
        self.log = logging.getLogger(f"jarvis_core.plugin.{name}")
        self.random = rng
        self.store = store
        self.home = home
        self._channel = channel

    def now(self) -> datetime:
        """The date and time now, in the home's time zone. Use this, not the
        datetime module's own clock, so that tests can set the time."""
        return self._clock()

    async def say(self, text: str) -> None:
        """Say something. Several `say` calls in a row are spoken together, in order."""
        text = str(text).strip()
        if text:
            self._channel.say(text)

    async def ask(self, text: str) -> str:
        """Say `text`, open the microphone, and return what the user says next.

        Raises Stopped if the user says "stop", "cancel" or similar.
        """
        await self.say(text)
        return await self._channel.ask()

    async def play(self, media: str) -> None:
        """Play a sound or music clip on the hub, and return when it has finished.

        `media` is a Home Assistant media id, for example
        "media-source://media_source/local/tune.wav", or a URL the hub can reach.
        Anything said before it is spoken first.
        """
        await self._channel.play(str(media))

    async def wait(self, seconds: float) -> None:
        """Do nothing for a while (up to an hour), then carry on.

        Anything said before it is spoken first. Afterwards the plugin is no
        longer in a conversation: what it says next is spoken by the hub unasked.
        """
        await self._channel.wait(float(seconds))

    async def ask_number(
        self,
        text: str,
        low: int | None = None,
        high: int | None = None,
        *,
        retries: int = 1,
        reprompt: str | None = None,
    ) -> int | None:
        """Ask for a whole number, optionally between `low` and `high` inclusive.

        Asks again up to `retries` times if the answer is not a number in range,
        saying `reprompt` instead of `text`. The same reprompt is used whether
        the answer was not a number or was out of range. By default it is "I
        need a number from <low> to <high>." when both are given, otherwise "I
        did not catch a number. Try again." Returns None if it still was not
        understood.
        """
        if reprompt is None:
            if low is not None and high is not None:
                reprompt = f"I need a number from {number_words(low)} to {number_words(high)}."
            else:
                reprompt = "I did not catch a number. Try again."
        question = text
        for _ in range(retries + 1):
            number = parse_number(await self.ask(question))
            if number is not None and (low is None or number >= low) and (high is None or number <= high):
                return number
            question = reprompt
        return None

    async def ask_yes_no(self, text: str, *, retries: int = 1) -> bool | None:
        """Ask a yes or no question. Returns None if neither was understood."""
        question = text
        for _ in range(retries + 1):
            answer = parse_yes_no(await self.ask(question))
            if answer is not None:
                return answer
            question = "Was that a yes or a no?"
        return None

    async def ask_choice(self, text: str, choices: list[str], *, retries: int = 1) -> str | None:
        """Ask the user to pick one of `choices`. Returns the choice as written in
        `choices`, or None if no choice was understood."""
        question = text
        for _ in range(retries + 1):
            choice = best_choice(await self.ask(question), choices)
            if choice is not None:
                return choice
            question = "Please say " + _spoken_list(choices) + "."
        return None


def _spoken_list(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " or " + items[-1]
