"""The Claude agent, against a stand-in for the Anthropic client."""

from __future__ import annotations

import asyncio

import anthropic
import httpx2
import pytest
from fakes import FakeAnthropic, text_response

from jarvis_core.agents import claude
from jarvis_core.agents.claude import ClaudeAgent, ends_with_question
from jarvis_core.models import Request, Turn

REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(cls, status: int):
    return cls("nope", response=httpx2.Response(status, request=REQUEST), body=None)


def answer(result, history=None, text="why is the sky blue"):
    client = FakeAnthropic(result)
    agent = ClaudeAgent(model="claude-opus-5-5", effort="low", prompt="Be brief.", client=client)
    reply = asyncio.run(agent.answer(Request(text=text, conversation_id="c"), history or []))
    return reply, client


def test_answers_with_the_text_and_ignores_thinking_blocks():
    reply, _ = answer(text_response("Sunlight scatters off the air."))
    assert reply.speech == "Sunlight scatters off the air."
    assert reply.handled_by == "claude" and reply.continue_conversation is False


def test_what_is_sent():
    history = [Turn("user", "who wrote Hamlet"), Turn("assistant", "Shakespeare.")]
    _, client = answer(text_response("In 1564."), history, "when was he born")
    sent = client.requests[0]
    assert sent["model"] == "claude-opus-5-5"
    assert sent["system"] == "Be brief."
    assert sent["output_config"] == {"effort": "low"}
    assert sent["messages"] == [
        {"role": "user", "content": "who wrote Hamlet"},
        {"role": "assistant", "content": "Shakespeare."},
        {"role": "user", "content": "when was he born"},
    ]
    # Text only: no tools, so Claude cannot touch or read any device.
    assert "tools" not in sent
    # Thinking cannot be switched off on this model and budgets are rejected.
    assert "thinking" not in sent and "temperature" not in sent
    assert sent["fallbacks"] == "default" and sent["betas"] == [claude.FALLBACK_BETA]


def test_a_question_back_keeps_the_conversation_open():
    reply, _ = answer(text_response("Do you mean Paris in France or in Texas?"))
    assert reply.continue_conversation is True


@pytest.mark.parametrize(("text", "expected"), [("Yes?", True), ("Yes? ", True), ("No.", False), ("", False)])
def test_ends_with_question(text, expected):
    assert ends_with_question(text) is expected


def test_a_refusal_is_spoken_as_an_apology():
    reply, _ = answer(text_response("", stop_reason="refusal"))
    assert reply.speech == claude.SORRY_DECLINED and reply.handled_by.endswith("(failed)")


def test_an_empty_answer_is_an_apology():
    reply, _ = answer(text_response("   "))
    assert reply.speech == claude.SORRY_EMPTY


@pytest.mark.parametrize(
    ("error", "speech"),
    [
        (status_error(anthropic.AuthenticationError, 401), claude.SORRY_NOT_SET_UP),
        (status_error(anthropic.NotFoundError, 404), claude.SORRY_NOT_SET_UP),
        (status_error(anthropic.BadRequestError, 400), claude.SORRY_NOT_SET_UP),
        (status_error(anthropic.RateLimitError, 429), claude.SORRY_BUSY),
        (status_error(anthropic.InternalServerError, 500), claude.SORRY_BUSY),
        (anthropic.APIConnectionError(request=REQUEST), claude.SORRY_UNREACHABLE),
        (anthropic.APITimeoutError(REQUEST), claude.SORRY_UNREACHABLE),
        (anthropic.AnthropicError("no credentials"), claude.SORRY_NOT_SET_UP),
    ],
)
def test_every_failure_is_spoken_not_raised(error, speech):
    reply, _ = answer(error)
    assert reply.speech == speech
    assert reply.continue_conversation is False and reply.handled_by.endswith("(failed)")


def test_the_real_client_accepts_the_parameters_used():
    """Guards against the SDK renaming a parameter: no request is sent."""
    import inspect

    real = anthropic.AsyncAnthropic(api_key="placeholder-not-a-key")
    accepted = inspect.signature(real.beta.messages.create).parameters
    _, client = answer(text_response("ok"))
    assert set(client.requests[0]) <= set(accepted)
