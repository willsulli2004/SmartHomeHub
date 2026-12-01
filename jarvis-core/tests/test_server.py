"""The HTTP interface, the console and the settings."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer
from fakes import RecordingAgent

from jarvis_core import console
from jarvis_core.__main__ import build_router
from jarvis_core.handlers.follow_up_test import FollowUpTest
from jarvis_core.router import Router
from jarvis_core.server import build_app
from jarvis_core.sessions import SessionStore
from jarvis_core.settings import DEFAULT_PROMPT_FILE, Settings, load_env_file

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def new_router(agent=None) -> Router:
    return Router([FollowUpTest()], agent or RecordingAgent(), SessionStore())


def call(steps, router: Router | None = None):
    """Run `steps(client)` against the app on a throwaway local port."""

    async def run():
        async with TestClient(TestServer(build_app(router or new_router(), TOKEN))) as client:
            return await steps(client)

    return asyncio.run(run())


def converse(client, **body):
    return client.post("/v1/converse", json=body, headers=AUTH)


# ---- the token ---------------------------------------------------------------

@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}])
def test_requests_without_the_token_are_refused(headers):
    async def steps(client):
        health = await client.get("/v1/health", headers=headers)
        talk = await client.post("/v1/converse", json={"text": "hi", "conversation_id": "c"}, headers=headers)
        return health.status, talk.status

    assert call(steps) == (401, 401)


def test_health():
    async def steps(client):
        response = await client.get("/v1/health", headers=AUTH)
        return response.status, await response.json()

    status, body = call(steps)
    assert status == 200 and body["ok"] is True and body["version"]


# ---- converse ----------------------------------------------------------------

def test_an_ordinary_request_is_handed_to_home_assistant():
    async def steps(client):
        return await (await converse(client, text="turn on the lights", conversation_id="c")).json()

    assert call(steps) == {"action": "home_assistant"}


def test_a_whole_follow_up_conversation_over_http():
    async def steps(client):
        first = await (await converse(client, text="test follow up", conversation_id="c")).json()
        second = await (await converse(client, text="seven", conversation_id="c")).json()
        return first, second

    first, second = call(steps)
    assert first == {
        "action": "reply",
        "speech": "Pick a number between one and ten.",
        "continue_conversation": True,
        "handled_by": "follow_up_test",
    }
    assert second["speech"] == "You picked seven." and second["continue_conversation"] is False


def test_the_fallback_stage_asks_the_agent():
    agent = RecordingAgent("Because of scattering.")

    async def steps(client):
        return await (await converse(client, text="why is the sky blue", conversation_id="c", stage="fallback")).json()

    body = call(steps, new_router(agent))
    assert body["action"] == "reply" and body["speech"] == "Because of scattering."
    assert agent.calls[0][0].text == "why is the sky blue"


@pytest.mark.parametrize(
    "body",
    [{}, {"text": "hi"}, {"text": "", "conversation_id": "c"}, {"text": 5, "conversation_id": "c"},
     {"text": "hi", "conversation_id": "c", "stage": "sideways"}],
)  # fmt: skip
def test_bad_requests_are_rejected(body):
    async def steps(client):
        return (await client.post("/v1/converse", json=body, headers=AUTH)).status

    assert call(steps) == 400


def test_a_body_that_is_not_json_is_rejected():
    async def steps(client):
        return (await client.post("/v1/converse", data=b"not json", headers=AUTH)).status

    assert call(steps) == 400


def test_very_long_text_is_cut_not_refused():
    agent = RecordingAgent()

    async def steps(client):
        return (await converse(client, text="a" * 5000, conversation_id="c", stage="fallback")).status

    assert call(steps, new_router(agent)) == 200
    assert len(agent.calls[0][0].text) == 2000


# ---- the console -------------------------------------------------------------

def test_console_turns():
    router = new_router(console.EchoAgent())
    reply, skipped = asyncio.run(console.one_turn(router, "test follow up", "c"))
    assert reply.continue_conversation and not skipped
    reply, skipped = asyncio.run(console.one_turn(router, "four", "c"))
    assert reply.speech == "You picked four." and not skipped
    reply, skipped = asyncio.run(console.one_turn(router, "what is the capital of France", "c"))
    assert skipped and "capital of France" in reply.speech


# ---- settings ----------------------------------------------------------------

JARVIS_KEYS = ["JARVIS_TOKEN", "JARVIS_BIND", "JARVIS_PORT", "JARVIS_MODEL", "JARVIS_EFFORT",
               "JARVIS_PROMPT_FILE", "JARVIS_SESSION_MINUTES"]  # fmt: skip


@pytest.fixture
def clean_env(monkeypatch):
    for key in JARVIS_KEYS:
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def test_defaults(clean_env):
    clean_env.setenv("JARVIS_TOKEN", "t")
    settings = Settings.from_env()
    assert (settings.port, settings.model, settings.effort) == (8770, "claude-opus-5-5", "low")
    assert settings.prompt_file == DEFAULT_PROMPT_FILE and settings.prompt_file.is_file()


def test_the_service_will_not_start_without_a_token(clean_env):
    with pytest.raises(SystemExit, match="JARVIS_TOKEN"):
        Settings.from_env()
    assert Settings.from_env(need_token=False).token == ""


def test_env_file_is_read_and_the_environment_wins(clean_env, tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("# a comment\nJARVIS_TOKEN='from-file'\nJARVIS_PORT=9000\nJARVIS_PROMPT_FILE=\n", encoding="utf-8")
    clean_env.setenv("JARVIS_PORT", "9100")
    load_env_file(env)
    settings = Settings.from_env()
    assert settings.token == "from-file" and settings.port == 9100
    assert settings.prompt_file == DEFAULT_PROMPT_FILE  # an empty value means the built-in file


def test_the_built_in_prompt_says_claude_cannot_control_the_home(clean_env):
    text = DEFAULT_PROMPT_FILE.read_text(encoding="utf-8")
    assert "cannot control devices" in text


def test_build_router_with_a_given_agent_needs_no_api_key(clean_env):
    router = build_router(Settings.from_env(need_token=False), console.EchoAgent())
    assert asyncio.run(router.first(console.Request(text="test follow up", conversation_id="c"))) is not None
