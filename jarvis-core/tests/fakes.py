"""Stand-ins used by the tests: no network, no API key."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from jarvis_core.models import Reply, Request, Turn


class RecordingAgent:
    """An agent that answers with a fixed line and remembers what it was asked."""

    name = "recording"

    def __init__(self, speech: str = "Forty two.", *, fail: bool = False) -> None:
        self.speech = speech
        self.fail = fail
        self.calls: list[tuple[Request, list[Turn]]] = []

    async def answer(self, request: Request, history: list[Turn]) -> Reply:
        self.calls.append((request, history))
        if self.fail:
            return Reply("Sorry.", handled_by=f"{self.name} (failed)")
        return Reply(self.speech, handled_by=self.name)


def text_response(text: str, stop_reason: str = "end_turn") -> SimpleNamespace:
    """Shaped like the part of an Anthropic response the agent reads."""
    blocks = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(stop_reason=stop_reason, content=blocks)


class FakeAnthropic:
    """Stands in for anthropic.AsyncAnthropic: records the request, returns or raises."""

    def __init__(self, result: Any) -> None:
        self._result = result
        self.requests: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


NUMBER_WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


class NumberHandler:
    """A hand-written handler for the router's tests: asks for a number, repeats it."""

    name = "number_handler"

    def matches(self, request: Request) -> bool:
        return "ask me a number" in request.text.lower()

    async def handle(self, request: Request, session) -> Reply:
        if session.owner != self.name:
            session.owner = self.name
            session.state = {"tries": 0}
            return Reply("Pick a number.", continue_conversation=True, handled_by=self.name)
        word = request.text.lower().strip(" .")
        if word in NUMBER_WORDS or word.isdigit():
            session.owner = None
            return Reply(f"You picked {word}.", handled_by=self.name)
        session.state["tries"] += 1
        if session.state["tries"] >= 2:
            session.owner = None
            return Reply("I will stop there.", handled_by=self.name)
        return Reply("I did not catch a number.", continue_conversation=True, handled_by=self.name)
