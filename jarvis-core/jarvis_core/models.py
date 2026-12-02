"""The small data types passed around inside Jarvis Core."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Request:
    """One thing the user said (or typed)."""

    text: str
    conversation_id: str          # the same for every turn of one conversation
    language: str = "en"
    device_id: str | None = None  # the satellite it came from, if any


@dataclass(frozen=True)
class Reply:
    """What to say back."""

    speech: str
    # True: keep the microphone open for the user's answer.
    continue_conversation: bool = False
    # Which part of Jarvis Core answered; shown in logs and the console.
    handled_by: str = ""


@dataclass
class Turn:
    """One line of a conversation, kept so a follow-up question has context."""

    role: str  # "user" or "assistant"
    text: str


@dataclass
class Session:
    """What Jarvis Core remembers about one conversation between turns."""

    conversation_id: str
    last_used: float
    # The handler that asked a question and is waiting for the answer, if any.
    owner: str | None = None
    # The owner's own notes: whatever it needs to pick up where it left off.
    state: dict[str, Any] = field(default_factory=dict)
    # Recent turns answered by an agent.
    history: list[Turn] = field(default_factory=list)
