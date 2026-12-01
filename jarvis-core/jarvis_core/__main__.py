"""Start Jarvis Core.

    python -m jarvis_core                      the service the Home Assistant integration talks to
    python -m jarvis_core console              type requests and read the replies
    python -m jarvis_core console --no-claude  the same, with a stand-in for Claude

Settings come from a .env file in the folder it is started from (see .env.example).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

from aiohttp import web

from . import __version__, console
from .agents import Agent
from .agents.claude import ClaudeAgent
from .handlers.follow_up_test import FollowUpTest
from .router import Router
from .server import build_app
from .sessions import SessionStore
from .settings import Settings, load_env_file

_LOGGER = logging.getLogger("jarvis_core")


def build_router(settings: Settings, agent: Agent | None = None) -> Router:
    if agent is None:
        prompt = settings.prompt_file.read_text(encoding="utf-8").strip()
        agent = ClaudeAgent(model=settings.model, effort=settings.effort, prompt=prompt)
    sessions = SessionStore(ttl_seconds=settings.session_minutes * 60.0)
    return Router(handlers=[FollowUpTest()], agent=agent, sessions=sessions)


def main() -> None:
    parser = argparse.ArgumentParser(prog="jarvis_core", description="Jarvis Core")
    parser.add_argument("--env-file", default=".env", help="settings file (default: .env)")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the service (the default)")
    console_parser = commands.add_parser("console", help="type requests and read the replies")
    console_parser.add_argument("--no-claude", action="store_true", help="use a stand-in instead of Claude")
    args = parser.parse_args()

    load_env_file(Path(args.env_file))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.command == "console":
        logging.getLogger().setLevel(logging.WARNING)
        settings = Settings.from_env(need_token=False)
        router = build_router(settings, console.EchoAgent() if args.no_claude else None)
        asyncio.run(console.run(router))
        return

    settings = Settings.from_env()
    app = build_app(build_router(settings), settings.token)
    _LOGGER.info("Jarvis Core %s listening on port %s, answering with %s", __version__, settings.port, settings.model)
    web.run_app(app, host=settings.bind, port=settings.port, print=None)


if __name__ == "__main__":
    main()
