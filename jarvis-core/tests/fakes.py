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
