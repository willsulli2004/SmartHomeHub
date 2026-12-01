"""Jarvis Core: makes the Jarvis Core service available as a conversation agent.

The integration is deliberately thin. It passes the text of each request to the
service (jarvis-core/ in the repo), runs Home Assistant's own commands when the
service says to, and falls back to Home Assistant alone if the service is down.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import JarvisCoreClient
from .const import CONF_TOKEN, CONF_URL

PLATFORMS = [Platform.CONVERSATION]

type JarvisCoreConfigEntry = ConfigEntry[JarvisCoreClient]


async def async_setup_entry(hass: HomeAssistant, entry: JarvisCoreConfigEntry) -> bool:
    # The service does not have to be running now: every request copes with it
    # being down, so Home Assistant starts cleanly either way.
    entry.runtime_data = JarvisCoreClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_TOKEN]
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: JarvisCoreConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
