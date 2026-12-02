"""A test conversation that asks a follow-up question.

    "test follow up"  ->  "Pick a number between one and ten."
    "seven"           ->  "You picked seven."

It exists to prove that a handler can ask a question, keep the microphone open
and receive the answer. It is removed in M9, when real plugins arrive.
"""

from __future__ import annotations

import re

from ..models import Reply, Request, Session

NUMBER_WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
# Speech-to-text sometimes writes the sound-alikes instead of the number.
SOUND_ALIKES = {"won": 1, "to": 2, "too": 2, "for": 4, "ate": 8}

TRIGGER = re.compile(r"\btest (the )?follow[- ]?up\b", re.IGNORECASE)


def parse_number(text: str) -> int | None:
    """The number from one to ten in `text`, or None."""
    words = re.findall(r"[a-z]+|\d+", text.lower())
    for word in words:
        if word.isdigit():
            return int(word) if 1 <= int(word) <= 10 else None
        if word in NUMBER_WORDS:
            return NUMBER_WORDS.index(word) + 1
    # Only trust a sound-alike when it is the whole answer.
    if len(words) == 1 and words[0] in SOUND_ALIKES:
        return SOUND_ALIKES[words[0]]
    return None


class FollowUpTest:
    name = "follow_up_test"

    def matches(self, request: Request) -> bool:
        return TRIGGER.search(request.text) is not None

    async def handle(self, request: Request, session: Session) -> Reply:
        if session.owner != self.name:
            # First turn: ask, and wait for the answer.
            session.owner = self.name
            session.state = {"tries": 0}
            return Reply("Pick a number between one and ten.", continue_conversation=True, handled_by=self.name)

        number = parse_number(request.text)
        if number is not None:
            session.owner = None
            session.state = {}
            return Reply(f"You picked {NUMBER_WORDS[number - 1]}.", handled_by=self.name)

        session.state["tries"] = session.state.get("tries", 0) + 1
        if session.state["tries"] >= 2:
            session.owner = None
            session.state = {}
            return Reply("I still did not catch a number, so I will stop there.", handled_by=self.name)
        return Reply(
            "I did not catch a number. Pick one between one and ten.",
            continue_conversation=True,
            handled_by=self.name,
        )
