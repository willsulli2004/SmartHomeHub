"""The HTTP side: how the Home Assistant integration talks to Jarvis Core.

    GET  /v1/health     -> {"ok": true, "version": "..."}
    POST /v1/converse   <- {"text", "conversation_id", "language", "device_id", "satellite_id",
                            "extra_system_prompt", "stage"}
                        -> {"action": "reply", "speech", "continue_conversation", "handled_by"}
                        or {"action": "home_assistant"}

`stage` is "first" (steps 1 and 2 of the routing order) or "fallback" (step 4).
Every request carries the shared token as "Authorization: Bearer <token>".
"""

from __future__ import annotations

import hmac
import json
import logging

from aiohttp import web

from . import __version__
from .models import Reply, Request
from .plugin_manager import PluginManager
from .router import Router

_LOGGER = logging.getLogger(__name__)

MAX_TEXT_CHARS = 2000
ROUTER_KEY = web.AppKey("router", Router)
TOKEN_KEY = web.AppKey("token", str)


def _authorised(request: web.Request) -> bool:
    given = request.headers.get("Authorization", "")
    expected = "Bearer " + request.app[TOKEN_KEY]
    return hmac.compare_digest(given.encode(), expected.encode())


@web.middleware
async def _require_token(request: web.Request, handler):
    if not _authorised(request):
        return web.json_response({"error": "unauthorised"}, status=401)
    return await handler(request)


def _reply_json(reply: Reply) -> dict:
    return {
        "action": "reply",
        "speech": reply.speech,
        "continue_conversation": reply.continue_conversation,
        "handled_by": reply.handled_by,
    }


async def _health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "version": __version__})


async def _converse(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return web.json_response({"error": "the body must be JSON"}, status=400)
    if not isinstance(body, dict):
        return web.json_response({"error": "the body must be a JSON object"}, status=400)

    text = body.get("text")
    conversation_id = body.get("conversation_id")
    stage = body.get("stage", "first")
    if not isinstance(text, str) or not text.strip():
        return web.json_response({"error": "text is required"}, status=400)
    if not isinstance(conversation_id, str) or not conversation_id:
        return web.json_response({"error": "conversation_id is required"}, status=400)
    if stage not in ("first", "fallback"):
        return web.json_response({"error": "stage must be first or fallback"}, status=400)

    asked = Request(
        text=text.strip()[:MAX_TEXT_CHARS],
        conversation_id=conversation_id,
        language=body.get("language") if isinstance(body.get("language"), str) else "en",
        device_id=body.get("device_id") if isinstance(body.get("device_id"), str) else None,
        satellite_id=body.get("satellite_id") if isinstance(body.get("satellite_id"), str) else None,
        extra_system_prompt=(
            body.get("extra_system_prompt") if isinstance(body.get("extra_system_prompt"), str) else None
        ),
    )
    router = request.app[ROUTER_KEY]
    if stage == "fallback":
        reply = await router.fallback(asked)
    else:
        reply = await router.first(asked)
        if reply is None:
            _LOGGER.info("first: passed to Home Assistant")
            return web.json_response({"action": "home_assistant"})
    # What was said is not logged, only who answered.
    _LOGGER.info("%s: answered by %s", stage, reply.handled_by)
    return web.json_response(_reply_json(reply))


def build_app(router: Router, token: str, plugins: PluginManager | None = None) -> web.Application:
    app = web.Application(middlewares=[_require_token], client_max_size=64 * 1024)
    if plugins is not None:
        # End any conversation in progress when the service stops.
        async def _close_plugins(_: web.Application) -> None:
            await plugins.close()

        app.on_cleanup.append(_close_plugins)
    app[ROUTER_KEY] = router
    app[TOKEN_KEY] = token
    app.router.add_get("/v1/health", _health)
    app.router.add_post("/v1/converse", _converse)
    return app
