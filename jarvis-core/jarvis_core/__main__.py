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
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiohttp import web

from . import __version__, console
from .agents import Agent
from .agents.claude import ClaudeAgent
from .home import HomeAssistant
from .plugin_manager import PluginManager
from .router import Router
from .server import build_app
from .sessions import SessionStore
from .settings import Settings, load_env_file

_LOGGER = logging.getLogger("jarvis_core")


# How often the scheduler looks at the clock.
TICK_SECONDS = 5.0


def build_plugins(settings: Settings, home=None) -> PluginManager:
    return PluginManager(
        settings.plugins_dir,
        settings.data_dir,
        home=home,
        satellite=settings.satellite or None,
        ttl_seconds=settings.session_minutes * 60.0,
        now=lambda: home_time(home),
    )


def home_time(home: HomeAssistant | None) -> datetime:
    """The time now, in Home Assistant's time zone when it is known, else this machine's."""
    if home is not None and home.time_zone:
        try:
            return datetime.now(ZoneInfo(home.time_zone))
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return datetime.now()


async def keep_time(plugins: PluginManager, home: HomeAssistant | None) -> None:
    """The scheduler: tell the plugins the time, and keep the event list in step with them."""
    while True:
        try:
            await plugins.tick(home_time(home))
            if home is not None:
                await home.listen(plugins.event_types)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - the clock must keep going whatever a plugin does
            _LOGGER.exception("The scheduler hit an error")
        await asyncio.sleep(TICK_SECONDS)


def add_background(app: web.Application, plugins: PluginManager, home: HomeAssistant | None) -> None:
    """Start the link to Home Assistant and the scheduler with the service, and stop them with it."""

    async def lifespan(_: web.Application):
        if home is not None:
            await home.listen(plugins.event_types)
            await home.start(plugins.dispatch_event)
        clock = asyncio.get_running_loop().create_task(keep_time(plugins, home), name="scheduler")
        yield
        clock.cancel()
        await asyncio.gather(clock, return_exceptions=True)
        if home is not None:
            await home.close()

    app.cleanup_ctx.append(lifespan)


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
        for event in plugin.permissions.listen:
            print(f"            on event: {event}")
        for schedule in plugin.schedules:
            when = f"daily at {schedule.at[0]:02d}:{schedule.at[1]:02d}" if schedule.at else f"every {schedule.every:g} s"
            print(f"            schedule {schedule.name}: {when}")
        allowed = plugin.permissions
        if allowed.entities or allowed.call or allowed.fire:
            print(f"            may use: {', '.join([*allowed.call, *allowed.entities, *('fire ' + e for e in allowed.fire)])}")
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
        # The console never touches the real home: plugins get a stand-in.
        pretend_home = console.ConsoleHome()
        plugins = PluginManager(
            settings.plugins_dir,
            settings.data_dir,
            home=pretend_home,
            satellite=console.CONSOLE_HUB,
            ttl_seconds=settings.session_minutes * 60.0,
        )
        pretend_home.on_event = plugins.dispatch_event
        router = build_router(settings, console.EchoAgent() if args.no_claude else None, plugins)
        asyncio.run(console.run(router, plugins, pretend_home))
        return

    settings = Settings.from_env()
    home = None
    if settings.ha_url and settings.ha_token:
        home = HomeAssistant(settings.ha_url, settings.ha_token)
    else:
        _LOGGER.warning("HA_URL or HA_TOKEN is not set: plugins cannot reach the home or speak unasked")
    if home is not None and not settings.satellite:
        _LOGGER.warning("JARVIS_SATELLITE is not set: schedules and events have no hub to speak through")
    plugins = build_plugins(settings, home)
    app = build_app(build_router(settings, plugins=plugins), settings.token, plugins)
    add_background(app, plugins, home)
    _LOGGER.info("Jarvis Core %s listening on port %s, answering with %s", __version__, settings.port, settings.model)
    web.run_app(app, host=settings.bind, port=settings.port, print=None)


if __name__ == "__main__":
    main()
