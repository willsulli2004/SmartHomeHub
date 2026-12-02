"""The routing order and sessions, with a hand-written handler standing in for plugins."""

from __future__ import annotations

import asyncio

import pytest
from fakes import NumberHandler, RecordingAgent

from jarvis_core.models import Reply, Request, Session
from jarvis_core.router import Router
from jarvis_core.sessions import MAX_HISTORY_TURNS, SessionStore


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(agent: RecordingAgent | None = None, handlers=None, clock: Clock | None = None):
    agent = agent or RecordingAgent()
    sessions = SessionStore(ttl_seconds=300, clock=clock or Clock())
    return Router(handlers if handlers is not None else [NumberHandler()], agent, sessions), agent, sessions


def ask(router: Router, text: str, conversation: str = "c1") -> Reply | None:
    return asyncio.run(router.first(Request(text=text, conversation_id=conversation)))


def fall_back(router: Router, text: str, conversation: str = "c1") -> Reply:
    return asyncio.run(router.fallback(Request(text=text, conversation_id=conversation)))


# ---- the order -------------------------------------------------------------

def test_an_ordinary_request_is_passed_to_home_assistant():
    router, agent, _ = make()
    assert ask(router, "turn on the kitchen lights") is None
    assert agent.calls == []  # the agent is only asked in the fallback stage


def test_a_trigger_is_taken_before_home_assistant():
    router, _, _ = make()
    reply = ask(router, "Ask me a number.")
    assert reply is not None and reply.handled_by == "number_handler"


def test_a_waiting_handler_gets_the_next_turn_even_if_it_looks_like_a_command():
    router, _, _ = make()
    ask(router, "ask me a number")
    reply = ask(router, "turn on the lights")
    assert reply is not None and reply.handled_by == "number_handler"


def test_fallback_asks_the_agent():
    router, agent, _ = make()
    reply = fall_back(router, "why is the sky blue")
    assert reply.speech == "Forty two." and len(agent.calls) == 1


# ---- the follow-up conversation --------------------------------------------

def test_follow_up_asks_then_repeats_the_number():
    router, _, _ = make()
    first = ask(router, "hey ask me a number")
    assert first.speech == "Pick a number."
    assert first.continue_conversation is True
    second = ask(router, "Seven.")
    assert second.speech == "You picked seven."
    assert second.continue_conversation is False


def test_after_the_answer_the_conversation_is_over():
    router, _, _ = make()
    ask(router, "ask me a number")
    ask(router, "3")
    assert ask(router, "turn on the lights") is None


def test_follow_up_asks_again_once_then_gives_up():
    router, _, _ = make()
    ask(router, "ask me a number")
    again = ask(router, "banana")
    assert again.continue_conversation is True and "did not catch" in again.speech
    gave_up = ask(router, "banana")
    assert gave_up.continue_conversation is False
    assert ask(router, "five") is None  # no longer waiting


def test_two_conversations_do_not_mix():
    router, _, _ = make()
    ask(router, "ask me a number", "a")
    assert ask(router, "seven", "b") is None
    assert ask(router, "seven", "a").speech == "You picked seven."


def test_a_question_left_unanswered_is_forgotten_after_the_timeout():
    clock = Clock()
    router, _, _ = make(clock=clock)
    ask(router, "ask me a number")
    clock.now += 301
    assert ask(router, "seven") is None


# ---- handlers that misbehave ------------------------------------------------

class Broken:
    name = "broken"

    def matches(self, request: Request) -> bool:
        return "break" in request.text

    async def handle(self, request: Request, session: Session) -> Reply:
        session.owner = self.name
        raise RuntimeError("boom")


class AsksWithoutWaiting:
    name = "asks"

    def matches(self, request: Request) -> bool:
        return True

    async def handle(self, request: Request, session: Session) -> Reply:
        return Reply("Really?", continue_conversation=True, handled_by=self.name)


def test_a_handler_that_crashes_apologises_and_lets_go():
    router, _, _ = make(handlers=[Broken()])
    reply = ask(router, "break it")
    assert reply.speech.startswith("Sorry") and reply.continue_conversation is False
    assert ask(router, "hello") is None


def test_the_microphone_is_not_held_open_for_a_handler_that_is_not_waiting():
    router, _, _ = make(handlers=[AsksWithoutWaiting()])
    assert ask(router, "anything").continue_conversation is False


class ForgetsItWasWaiting:
    """Like the plugin manager when a plugin's question has timed out."""

    name = "forgetful"

    def matches(self, request: Request) -> bool:
        return "start" in request.text

    async def handle(self, request: Request, session: Session) -> Reply | None:
        if "start" in request.text:
            session.owner = self.name
            return Reply("Well?", continue_conversation=True, handled_by=self.name)
        session.owner = None
        return None


def test_a_handler_with_nothing_to_continue_lets_the_request_go_on():
    router, _, _ = make(handlers=[ForgetsItWasWaiting()])
    assert ask(router, "start").continue_conversation is True
    assert ask(router, "turn on the lights") is None
    assert ask(router, "start").speech == "Well?"


def test_a_session_whose_handler_no_longer_exists_starts_afresh():
    router, _, sessions = make()
    sessions.get("c1").owner = "removed_plugin"
    assert ask(router, "turn on the lights") is None


# ---- what the agent is told -------------------------------------------------

def test_the_agent_sees_earlier_turns_of_the_same_conversation_only():
    router, agent, _ = make()
    fall_back(router, "who wrote Hamlet", "a")
    fall_back(router, "when was he born", "a")
    fall_back(router, "what is two plus two", "b")
    assert [t.text for t in agent.calls[1][1]] == ["who wrote Hamlet", "Forty two."]
    assert agent.calls[2][1] == []


def test_a_failed_answer_is_not_remembered():
    router, agent, sessions = make(agent=RecordingAgent(fail=True))
    fall_back(router, "who wrote Hamlet")
    assert sessions.get("c1").history == []


def test_history_is_capped_and_still_starts_with_the_user():
    router, _, sessions = make()
    for i in range(20):
        fall_back(router, f"question {i}")
    history = sessions.get("c1").history
    assert len(history) <= MAX_HISTORY_TURNS
    assert history[0].role == "user" and history[-1].role == "assistant"


def test_expired_sessions_are_dropped():
    clock = Clock()
    _, _, sessions = make(clock=clock)
    sessions.get("a")
    sessions.get("b")
    clock.now += 200
    sessions.get("b")
    clock.now += 200
    assert len(sessions) == 1
