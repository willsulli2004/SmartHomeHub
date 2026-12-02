"""Start Jarvis Core.

    python -m jarvis_core                      the service the Home Assistant integration talks to
    python -m jarvis_core console              type requests and read the replies
    python -m jarvis_core console --no-claude  the same, with a stand-in for Claude
    python -m jarvis_core plugins              list the plugins and say why any was left out

Settings come from a .env file in the folder it is started from (see .env.example).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from aiohttp import web

from . import __version__, console
from .agents import Agent
from .agents.claude import ClaudeAgent
from .plugin_manager import PluginManager
from .router import Router
from .server import build_app
from .sessions import SessionStore
from .settings import Settings, load_env_file

_LOGGER = logging.getLogger("jarvis_core")


def build_plugins(settings: Settings) -> PluginManager:
    return PluginManager(settings.plugins_dir, settings.data_dir, ttl_seconds=settings.session_minutes * 60.0)


def build_router(settings: Settings, agent: Agent | None = None, plugins: PluginManager | None = None) -> Router:
    if agent is None:
        prompt = settings.prompt_file.read_text(encoding="utf-8").strip()
        agent = ClaudeAgent(model=settings.model, effort=settings.effort, prompt=prompt)
    sessions = SessionStore(ttl_seconds=settings.session_minutes * 60.0)
    return Router(handlers=[plugins or build_plugins(settings)], agent=agent, sessions=sessions)


def list_plugins(plugins: PluginManager) -> int:
    """Print the plugins. Returns 1 if any was left out, for use as an exit code."""
    for plugin in sorted(plugins.plugins, key=lambda p: p.name):
        print(f"ok        {plugin.name} {plugin.version}: {plugin.description}")
        for trigger in plugin.triggers:
            print(f"            says: {trigger}")
    for problem in plugins.problems:
        print(f"LEFT OUT  {problem.folder}: {problem.reason}")
    if not plugins.plugins and not plugins.problems:
        print("No plugins found.")
    return 1 if plugins.problems else 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="jarvis_core", description="Jarvis Core")
    parser.add_argument("--env-file", default=".env", help="settings file (default: .env)")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the service (the default)")
    console_parser = commands.add_parser("console", help="type requests and read the replies")
    console_parser.add_argument("--no-claude", action="store_true", help="use a stand-in instead of Claude")
    commands.add_parser("plugins", help="list the plugins and say why any was left out")
    args = parser.parse_args()

    load_env_file(Path(args.env_file))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.command == "plugins":
        logging.getLogger().setLevel(logging.CRITICAL)
        sys.exit(list_plugins(build_plugins(Settings.from_env(need_token=False))))

    if args.command == "console":
        logging.getLogger().setLevel(logging.WARNING)
        settings = Settings.from_env(need_token=False)
        plugins = build_plugins(settings)
        router = build_router(settings, console.EchoAgent() if args.no_claude else None, plugins)
        asyncio.run(console.run(router, plugins))
        return

    settings = Settings.from_env()
    plugins = build_plugins(settings)
    app = build_app(build_router(settings, plugins=plugins), settings.token, plugins)
    _LOGGER.info("Jarvis Core %s listening on port %s, answering with %s", __version__, settings.port, settings.model)
    web.run_app(app, host=settings.bind, port=settings.port, print=None)


if __name__ == "__main__":
    main()
