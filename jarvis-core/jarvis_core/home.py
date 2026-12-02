"""Jarvis Core's connection to Home Assistant.

Two channels, both using the address and access token from the settings file:

    HTTP        calling services, reading states, firing events
    WebSocket   receiving the events plugins listen for

Nothing about the home is sent anywhere else. The token is never logged.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp

from .sdk import HomeError, State

_LOGGER = logging.getLogger(__name__)

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]

RECONNECT_SECONDS = 5.0


class HomeAssistant:
    def __init__(self, url: str, token: str) -> None:
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._token = token
        self._session: aiohttp.ClientSession | None = None
        self._listener: asyncio.Task | None = None
        self._socket: aiohttp.ClientWebSocketResponse | None = None
        self._event_types: set[str] = set()
        self._callback: EventCallback | None = None
        self.connected = False  # the event channel is up
        self.time_zone: str | None = None

    # ---- life cycle -----------------------------------------------------------

    async def start(self, callback: EventCallback) -> None:
        """Open the connection and keep the event channel alive until `close`."""
        self._callback = callback
        self._session = aiohttp.ClientSession()
        self._listener = asyncio.get_running_loop().create_task(self._listen_forever(), name="home-assistant-events")
        try:
            config = await self._request("GET", "/api/config", timeout=10)
            if isinstance(config, dict):
                self.time_zone = config.get("time_zone")
        except HomeError as error:
            _LOGGER.warning("Home Assistant is not answering yet (%s); plugins that need it will say so", error)

    async def close(self) -> None:
        if self._listener is not None:
            self._listener.cancel()
            await asyncio.gather(self._listener, return_exceptions=True)
        if self._session is not None:
            await self._session.close()

    async def listen(self, event_types: set[str]) -> None:
        """Change which events are forwarded. Takes effect at once."""
        if event_types == self._event_types:
            return
        self._event_types = set(event_types)
        if self._socket is not None and not self._socket.closed:
            await self._socket.close()  # the listener reconnects and subscribes afresh

    # ---- what plugins use (through PluginHome) -------------------------------------

    async def call(self, domain: str, service: str, data: dict[str, Any], *, timeout: float = 30.0) -> None:
        await self._request("POST", f"/api/services/{domain}/{service}", data, timeout=timeout)

    async def state(self, entity_id: str) -> State | None:
        body = await self._request("GET", f"/api/states/{entity_id}", timeout=10, missing_is_none=True)
        if not isinstance(body, dict):
            return None
        return State(entity_id=entity_id, state=str(body.get("state", "")), attributes=dict(body.get("attributes") or {}))

    async def fire(self, event_type: str, data: dict[str, Any]) -> None:
        await self._request("POST", f"/api/events/{event_type}", data, timeout=10)

    # ---- HTTP ------------------------------------------------------------------------

    async def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout: float,
        missing_is_none: bool = False,
    ) -> Any:
        if self._session is None:
            raise HomeError("the connection to Home Assistant has not been started")
        try:
            async with self._session.request(
                method,
                self._url + path,
                json=payload,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as response:
                if response.status == 404 and missing_is_none:
                    return None
                if response.status in (401, 403):
                    raise HomeError("Home Assistant refused the access token, or it lacks permission")
                if response.status >= 400:
                    detail = (await response.text())[:200].strip()
                    raise HomeError(f"Home Assistant answered {response.status}: {detail}")
                if "json" in response.headers.get("Content-Type", ""):
                    return await response.json()
                return None
        except asyncio.TimeoutError as error:
            raise HomeError("Home Assistant did not answer in time") from error
        except (aiohttp.ClientError, ValueError) as error:
            raise HomeError(f"could not reach Home Assistant: {type(error).__name__}") from error

    # ---- events ------------------------------------------------------------------------

    async def _listen_forever(self) -> None:
        while True:
            try:
                await self._listen_once()
            except asyncio.CancelledError:
                raise
            except HomeError as error:
                _LOGGER.warning("Event channel: %s", error)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, TypeError) as error:
                _LOGGER.warning("Event channel lost: %s", type(error).__name__)
            self.connected = False
            await asyncio.sleep(RECONNECT_SECONDS)

    async def _listen_once(self) -> None:
        assert self._session is not None
        socket_url = self._url.replace("http", "ws", 1) + "/api/websocket"
        async with self._session.ws_connect(socket_url, heartbeat=30) as socket:
            self._socket = socket
            first = await socket.receive_json(timeout=10)
            if first.get("type") != "auth_required":
                raise HomeError("unexpected greeting from Home Assistant")
            await socket.send_json({"type": "auth", "access_token": self._token})
            answer = await socket.receive_json(timeout=10)
            if answer.get("type") != "auth_ok":
                raise HomeError("Home Assistant refused the access token")

            subscribed = sorted(self._event_types)
            for number, event_type in enumerate(subscribed, start=1):
                await socket.send_json({"id": number, "type": "subscribe_events", "event_type": event_type})
            self.connected = True
            _LOGGER.info("Connected to Home Assistant; listening for %d event type(s)", len(subscribed))

            async for message in socket:
                if message.type != aiohttp.WSMsgType.TEXT:
                    break
                body = message.json()
                if body.get("type") == "result" and body.get("success") is False:
                    code = (body.get("error") or {}).get("code")
                    _LOGGER.error(
                        "Home Assistant would not let Jarvis Core listen for an event (%s). "
                        "Events need the token's user to be an administrator.",
                        code,
                    )
                elif body.get("type") == "event" and self._callback is not None:
                    event = body.get("event") or {}
                    event_type = event.get("event_type")
                    if isinstance(event_type, str):
                        # Do not let one slow plugin hold up the channel.
                        asyncio.get_running_loop().create_task(self._callback(event_type, dict(event.get("data") or {})))
        self._socket = None
