"""The real Home Assistant client, against a small stand-in server on this machine.

The stand-in speaks the parts of Home Assistant's HTTP and WebSocket API the
client uses, as read from Home Assistant 2026.11.3's source.
"""

from __future__ import annotations

import asyncio

import pytest
from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestServer

from jarvis_core import home as home_module
from jarvis_core.home import HomeAssistant
from jarvis_core.sdk import HomeError, State

TOKEN = "test-long-lived-token"


class PretendHomeAssistant:
    def __init__(self) -> None:
        self.states = {"light.desk": {"entity_id": "light.desk", "state": "on", "attributes": {"brightness": 128}}}
        self.service_calls: list[tuple[str, dict]] = []
        self.fired: list[tuple[str, dict]] = []
        self.subscriptions: list[list[str]] = []   # one list per connection
        self.sockets: list[web.WebSocketResponse] = []
        self.refuse_token = False
        self.deny_events = False
        self.service_status = 200
        self.app = web.Application()
        self.app.router.add_get("/api/config", self.config)
        self.app.router.add_get("/api/states/{entity_id}", self.state)
        self.app.router.add_post("/api/services/{domain}/{service}", self.service)
        self.app.router.add_post("/api/events/{event_type}", self.event)
        self.app.router.add_get("/api/websocket", self.websocket)

    def _allowed(self, request: web.Request) -> bool:
        return not self.refuse_token and request.headers.get("Authorization") == f"Bearer {TOKEN}"

    async def config(self, request):
        if not self._allowed(request):
            return web.Response(status=401)
        return web.json_response({"time_zone": "America/Los_Angeles", "version": "2026.11.3"})

    async def state(self, request):
        if not self._allowed(request):
            return web.Response(status=401)
        found = self.states.get(request.match_info["entity_id"])
        if found is None:
            return web.json_response({"message": "Entity not found."}, status=404)
        return web.json_response(found)

    async def service(self, request):
        if not self._allowed(request):
            return web.Response(status=401)
        if self.service_status != 200:
            return web.Response(status=self.service_status, text="Validation error: no such light")
        name = f"{request.match_info['domain']}.{request.match_info['service']}"
        self.service_calls.append((name, await request.json()))
        return web.json_response([])

    async def event(self, request):
        if not self._allowed(request):
            return web.Response(status=401)
        self.fired.append((request.match_info["event_type"], await request.json()))
        return web.json_response({"message": "Event fired."})

    async def websocket(self, request):
        socket = web.WebSocketResponse()
        await socket.prepare(request)
        await socket.send_json({"type": "auth_required", "ha_version": "2026.11.3"})
        auth = await socket.receive_json()
        if self.refuse_token or auth != {"type": "auth", "access_token": TOKEN}:
            await socket.send_json({"type": "auth_invalid", "message": "Invalid access token"})
            await socket.close()
            return socket
        await socket.send_json({"type": "auth_ok", "ha_version": "2026.11.3"})
        subscribed: list[str] = []
        self.subscriptions.append(subscribed)
        self.sockets.append(socket)
        async for message in socket:
            if message.type != WSMsgType.TEXT:
                break
            body = message.json()
            if body["type"] == "subscribe_events":
                if self.deny_events:
                    await socket.send_json(
                        {"id": body["id"], "type": "result", "success": False, "error": {"code": "unauthorized", "message": "Unauthorized"}}
                    )
                else:
                    subscribed.append(body["event_type"])
                    await socket.send_json({"id": body["id"], "type": "result", "success": True, "result": None})
        return socket

    async def send_event(self, event_type: str, data: dict) -> None:
        await self.sockets[-1].send_json(
            {"id": 1, "type": "event", "event": {"event_type": event_type, "data": data, "origin": "LOCAL"}}
        )


async def until(condition, seconds: float = 3.0) -> None:
    for _ in range(int(seconds / 0.01)):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting")


def run(steps, *, listen: set[str] | None = None, token: str = TOKEN, configure=None):
    async def go():
        pretend = PretendHomeAssistant()
        if configure:
            configure(pretend)
        received: list[tuple[str, dict]] = []

        async def on_event(event_type, data):
            received.append((event_type, data))

        async with TestServer(pretend.app) as server:
            client = HomeAssistant(str(server.make_url("")), token)
            await client.listen(listen or set())
            await client.start(on_event)
            try:
                return await steps(client, pretend, received)
            finally:
                await client.close()

    return asyncio.run(go())


@pytest.fixture(autouse=True)
def quick_reconnect(monkeypatch):
    monkeypatch.setattr(home_module, "RECONNECT_SECONDS", 0.05)


# ---- HTTP ---------------------------------------------------------------------------------

def test_reading_a_state():
    async def steps(client, pretend, _):
        return await client.state("light.desk"), await client.state("light.nowhere")

    found, missing = run(steps)
    assert found == State("light.desk", "on", {"brightness": 128}) and found.is_on
    assert missing is None


def test_calling_a_service_sends_the_data_as_the_body():
    async def steps(client, pretend, _):
        await client.call("light", "turn_on", {"entity_id": "light.desk", "brightness_pct": 40})
        return pretend.service_calls

    assert run(steps) == [("light.turn_on", {"entity_id": "light.desk", "brightness_pct": 40})]


def test_firing_an_event():
    async def steps(client, pretend, _):
        await client.fire("jarvis_test_event", {"n": 1})
        return pretend.fired

    assert run(steps) == [("jarvis_test_event", {"n": 1})]


def test_the_time_zone_is_learned_at_start():
    async def steps(client, pretend, _):
        return client.time_zone

    assert run(steps) == "America/Los_Angeles"


@pytest.mark.parametrize("status", [400, 500])
def test_a_service_home_assistant_rejects_is_a_home_error_with_its_reason(status):
    def configure(pretend):
        pretend.service_status = status

    async def steps(client, pretend, _):
        await client.call("light", "turn_on", {"entity_id": "light.nope"})

    with pytest.raises(HomeError, match=f"answered {status}: Validation error"):
        run(steps, configure=configure)


def test_a_refused_token_is_a_home_error_that_does_not_show_the_token():
    def configure(pretend):
        pretend.refuse_token = True

    async def steps(client, pretend, _):
        await client.state("light.desk")

    with pytest.raises(HomeError) as caught:
        run(steps, configure=configure)
    assert "refused the access token" in str(caught.value) and TOKEN not in str(caught.value)


def test_a_home_assistant_that_is_not_there_is_a_home_error():
    async def go():
        client = HomeAssistant("http://127.0.0.1:9", TOKEN)  # nothing listens on port 9
        await client.start(lambda *_: asyncio.sleep(0))
        try:
            await client.state("light.desk")
        finally:
            await client.close()

    with pytest.raises(HomeError, match="could not reach Home Assistant"):
        asyncio.run(go())


def test_a_slow_home_assistant_times_out():
    async def go():
        async def slow(request):
            await asyncio.sleep(2)
            return web.json_response([])

        app = web.Application()
        app.router.add_post("/api/services/{domain}/{service}", slow)
        async with TestServer(app) as server:
            client = HomeAssistant(str(server.make_url("")), TOKEN)
            await client.start(lambda *_: asyncio.sleep(0))
            try:
                await client.call("light", "turn_on", {}, timeout=0.2)
            finally:
                await client.close()

    with pytest.raises(HomeError, match="did not answer in time"):
        asyncio.run(go())


# ---- events ----------------------------------------------------------------------------------

def test_it_signs_in_subscribes_and_passes_events_on():
    async def steps(client, pretend, received):
        await until(lambda: client.connected and pretend.subscriptions and len(pretend.subscriptions[-1]) == 2)
        await pretend.send_event("hub_alarm_started", {"alarm_id": "a1"})
        await until(lambda: received)
        return pretend.subscriptions[-1], received

    subscribed, received = run(steps, listen={"hub_alarm_started", "jarvis_test_event"})
    assert sorted(subscribed) == ["hub_alarm_started", "jarvis_test_event"]
    assert received == [("hub_alarm_started", {"alarm_id": "a1"})]


def test_changing_what_it_listens_for_takes_effect_without_a_restart():
    async def steps(client, pretend, received):
        await until(lambda: client.connected and pretend.subscriptions[-1] == ["first_event"])
        await client.listen({"second_event"})
        await until(lambda: len(pretend.subscriptions) == 2 and pretend.subscriptions[-1] == ["second_event"])
        await pretend.send_event("second_event", {})
        await until(lambda: received)
        return received

    assert run(steps, listen={"first_event"}) == [("second_event", {})]


def test_it_reconnects_after_home_assistant_drops_the_connection():
    async def steps(client, pretend, received):
        await until(lambda: client.connected and pretend.sockets)
        await pretend.sockets[-1].close()          # as when Home Assistant restarts
        await until(lambda: len(pretend.sockets) == 2 and pretend.subscriptions[-1] == ["hub_alarm_started"])
        await pretend.send_event("hub_alarm_started", {"after": "restart"})
        await until(lambda: received)
        return received

    assert run(steps, listen={"hub_alarm_started"}) == [("hub_alarm_started", {"after": "restart"})]


def test_a_refused_token_never_counts_as_connected():
    def configure(pretend):
        pretend.refuse_token = True

    async def steps(client, pretend, received):
        await asyncio.sleep(0.3)
        return client.connected

    assert run(steps, listen={"x_event"}, configure=configure) is False


def test_being_refused_events_is_logged_with_the_reason(caplog):
    def configure(pretend):
        pretend.deny_events = True

    async def steps(client, pretend, received):
        await until(lambda: "administrator" in caplog.text)

    run(steps, listen={"hub_alarm_started"}, configure=configure)
    assert TOKEN not in caplog.text


def test_one_slow_plugin_does_not_hold_up_later_events():
    async def go():
        pretend = PretendHomeAssistant()
        order: list[str] = []

        async def on_event(event_type, data):
            if data.get("slow"):
                await asyncio.sleep(0.3)
            order.append(data["name"])

        async with TestServer(pretend.app) as server:
            client = HomeAssistant(str(server.make_url("")), TOKEN)
            await client.listen({"x_event"})
            await client.start(on_event)
            try:
                await until(lambda: client.connected and pretend.sockets)
                await pretend.send_event("x_event", {"name": "first", "slow": True})
                await pretend.send_event("x_event", {"name": "second"})
                await until(lambda: len(order) == 2)
                return order
            finally:
                await client.close()

    assert asyncio.run(go()) == ["second", "first"]
