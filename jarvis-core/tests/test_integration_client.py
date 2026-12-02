"""The Home Assistant integration's HTTP client, against the real service.

Only client.py is exercised: it is the part of the integration that needs no
Home Assistant. The rest (the form, the agent entity) can only run inside Home
Assistant and is tested on the live instance.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from fakes import RecordingAgent

from jarvis_core.handlers.follow_up_test import FollowUpTest
from jarvis_core.router import Router
from jarvis_core.server import build_app
from jarvis_core.sessions import SessionStore

INTEGRATION = Path(__file__).parents[2] / "homeassistant" / "custom_components" / "jarvis_core"

_spec = importlib.util.spec_from_file_location("jarvis_core_ha_client", INTEGRATION / "client.py")
ha_client = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ha_client  # dataclasses look the module up by name
_spec.loader.exec_module(ha_client)

TOKEN = "test-token"


def run(steps, *, token: str = TOKEN, app: web.Application | None = None):
    async def go():
        router = Router([FollowUpTest()], RecordingAgent("Because of scattering."), SessionStore())
        async with TestServer(app or build_app(router, TOKEN)) as server, aiohttp.ClientSession() as session:
            return await steps(ha_client.JarvisCoreClient(session, str(server.make_url("")), token))

    return asyncio.run(go())


def converse(client, text, stage="first"):
    return client.converse(text=text, conversation_id="c", language="en", device_id=None, stage=stage, timeout=5)


def test_health_returns_the_version():
    assert run(lambda client: client.health())


def test_a_wrong_token_is_reported_as_such():
    with pytest.raises(ha_client.JarvisCoreAuthError):
        run(lambda client: client.health(), token="wrong")


def test_pass_to_home_assistant_is_none():
    assert run(lambda client: converse(client, "turn on the lights")) is None


def test_a_reply_and_its_follow_up():
    async def steps(client):
        return await converse(client, "test follow up"), await converse(client, "nine")

    first, second = run(steps)
    assert first.speech == "Pick a number between one and ten." and first.continue_conversation is True
    assert second.speech == "You picked nine." and second.continue_conversation is False


def test_the_fallback_stage():
    reply = run(lambda client: converse(client, "why is the sky blue", "fallback"))
    assert reply.speech == "Because of scattering." and reply.handled_by == "recording"


def test_a_service_that_is_not_running_raises_the_integrations_own_error():
    async def go():
        async with aiohttp.ClientSession() as session:
            # Port 9 on this machine: nothing listens there.
            client = ha_client.JarvisCoreClient(session, "http://127.0.0.1:9", TOKEN)
            await client.health(timeout=2)

    with pytest.raises(ha_client.JarvisCoreError):
        asyncio.run(go())


@pytest.mark.parametrize("body", ['{"action": "reply"}', '{"action": "dance"}', "[1, 2]", "not json"])
def test_a_nonsense_answer_raises_instead_of_being_spoken(body):
    async def handler(request):
        return web.Response(text=body, content_type="application/json")

    app = web.Application()
    app.router.add_post("/v1/converse", handler)
    with pytest.raises(ha_client.JarvisCoreError):
        run(lambda client: converse(client, "hello"), app=app)


def test_a_slow_service_times_out():
    async def handler(request):
        await asyncio.sleep(2)
        return web.json_response({"action": "home_assistant"})

    app = web.Application()
    app.router.add_post("/v1/converse", handler)

    async def steps(client):
        return await client.converse(
            text="hello", conversation_id="c", language="en", device_id=None, stage="first", timeout=0.2
        )

    with pytest.raises(ha_client.JarvisCoreError):
        run(steps, app=app)


def test_the_integration_files_are_complete_and_consistent():
    manifest = json.loads((INTEGRATION / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["domain"] == "jarvis_core" and manifest["config_flow"] is True
    assert manifest["requirements"] == []  # nothing for Home Assistant to install
    strings = json.loads((INTEGRATION / "strings.json").read_text(encoding="utf-8"))
    english = json.loads((INTEGRATION / "translations" / "en.json").read_text(encoding="utf-8"))
    assert strings == english
    flow = (INTEGRATION / "config_flow.py").read_text(encoding="utf-8")
    for key in strings["config"]["error"]:
        assert f'"{key}"' in flow, key
