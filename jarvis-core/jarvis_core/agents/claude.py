"""Answers general questions with Claude.

Only text is sent: the user's words and the earlier turns of the same
conversation. No audio, and nothing about the home. Claude is given no tools, so
it cannot control or read any device.
"""

from __future__ import annotations

import logging
from typing import Any

import anthropic

from ..models import Reply, Request, Turn

_LOGGER = logging.getLogger(__name__)

# Lets the API hand a request Claude's safety checks decline to another model
# instead of failing outright.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Room for the model's thinking as well as a short spoken answer.
MAX_TOKENS = 4000
# A voice reply that takes longer than this is worse than an apology.
TIMEOUT_SECONDS = 30.0

SORRY_UNREACHABLE = "Sorry, I could not reach Claude just now."
SORRY_NOT_SET_UP = "Sorry, my connection to Claude is not set up correctly."
SORRY_BUSY = "Sorry, Claude is busy right now. Try again in a moment."
SORRY_DECLINED = "Sorry, I can't help with that."
SORRY_EMPTY = "Sorry, I did not get an answer."

# A reply that ends with one of these is a question back to the user.
QUESTION_ENDINGS = ("?", "？")


def ends_with_question(text: str) -> bool:
    return text.rstrip().endswith(QUESTION_ENDINGS)


class ClaudeAgent:
    name = "claude"

    def __init__(self, *, model: str, effort: str, prompt: str, client: Any | None = None) -> None:
        self._model = model
        self._effort = effort
        self._prompt = prompt
        # The client reads its credentials from the environment (ANTHROPIC_API_KEY,
        # loaded from .env). Tests pass a stand-in.
        self._client = client or anthropic.AsyncAnthropic(timeout=TIMEOUT_SECONDS, max_retries=1)

    async def answer(self, request: Request, history: list[Turn]) -> Reply:
        messages = [{"role": turn.role, "content": turn.text} for turn in history]
        messages.append({"role": "user", "content": request.text})
        try:
            response = await self._client.beta.messages.create(
                model=self._model,
                max_tokens=MAX_TOKENS,
                system=self._prompt,
                output_config={"effort": self._effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
                messages=messages,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError):
            _LOGGER.error("Claude rejected the request: check ANTHROPIC_API_KEY and JARVIS_MODEL")
            return self._sorry(SORRY_NOT_SET_UP)
        except anthropic.RateLimitError:
            _LOGGER.warning("Claude rate limit reached")
            return self._sorry(SORRY_BUSY)
        except anthropic.APIStatusError as error:
            _LOGGER.error("Claude returned an error (status %s)", error.status_code)
            return self._sorry(SORRY_NOT_SET_UP if error.status_code < 500 else SORRY_BUSY)
        except anthropic.APIConnectionError:
            # Includes timeouts: no internet, or no answer in time.
            _LOGGER.warning("Could not reach Claude")
            return self._sorry(SORRY_UNREACHABLE)
        except anthropic.AnthropicError as error:
            # For example, no credentials were found at all.
            _LOGGER.error("Claude client problem: %s", type(error).__name__)
            return self._sorry(SORRY_NOT_SET_UP)

        if response.stop_reason == "refusal":
            return self._sorry(SORRY_DECLINED)
        speech = " ".join(block.text.strip() for block in response.content if block.type == "text").strip()
        if not speech:
            return self._sorry(SORRY_EMPTY)
        return Reply(speech, continue_conversation=ends_with_question(speech), handled_by=self.name)

    def _sorry(self, speech: str) -> Reply:
        return Reply(speech, handled_by=f"{self.name} (failed)")
