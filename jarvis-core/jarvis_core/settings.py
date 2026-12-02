"""Reads settings from a .env file and the environment.

A .env file holds KEY=VALUE lines. Values already set in the environment win,
so a container or service manager can override the file. The file is
gitignored; .env.example shows the keys. Nothing here prints a value.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_FOLDER = Path(__file__).parent
DEFAULT_PROMPT_FILE = PACKAGE_FOLDER / "prompts" / "voice.txt"
# The plugins that ship with the service sit beside the package: jarvis-core/plugins.
DEFAULT_PLUGINS_DIR = PACKAGE_FOLDER.parent / "plugins"


def load_env_file(path: Path) -> None:
    """Copy KEY=VALUE lines from `path` into the environment, if the file exists."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class Settings:
    """Everything the service can be told from outside."""

    bind: str             # the address the service listens on
    port: int
    token: str            # shared with the Home Assistant integration
    model: str            # the Claude model that answers questions
    effort: str           # how hard Claude thinks: low, medium, high
    prompt_file: Path     # the instructions Claude is given
    session_minutes: float  # how long an unfinished conversation is remembered
    plugins_dir: Path     # the folder of plugins
    data_dir: Path        # where each plugin's saved data is kept
    ha_url: str           # Home Assistant's address; empty means no link to the home
    ha_token: str         # a long-lived access token for it
    satellite: str        # the hub that speaks when nobody spoke to it first

    @classmethod
    def from_env(cls, *, need_token: bool = True) -> "Settings":
        """Read the settings. Raises SystemExit naming any that are missing."""
        if need_token and not os.environ.get("JARVIS_TOKEN"):
            raise SystemExit("Missing setting: JARVIS_TOKEN. Copy .env.example to .env and fill it in.")
        return cls(
            bind=os.environ.get("JARVIS_BIND", "0.0.0.0"),
            port=int(os.environ.get("JARVIS_PORT", "8770")),
            token=os.environ.get("JARVIS_TOKEN", ""),
            model=os.environ.get("JARVIS_MODEL", "claude-opus-5-5"),
            effort=os.environ.get("JARVIS_EFFORT", "low"),
            prompt_file=Path(os.environ.get("JARVIS_PROMPT_FILE") or DEFAULT_PROMPT_FILE),
            session_minutes=float(os.environ.get("JARVIS_SESSION_MINUTES", "5")),
            plugins_dir=Path(os.environ.get("JARVIS_PLUGINS_DIR") or DEFAULT_PLUGINS_DIR),
            data_dir=Path(os.environ.get("JARVIS_DATA_DIR") or "data"),
            ha_url=os.environ.get("HA_URL", "").strip(),
            ha_token=os.environ.get("HA_TOKEN", "").strip(),
            satellite=os.environ.get("JARVIS_SATELLITE", "").strip(),
        )
