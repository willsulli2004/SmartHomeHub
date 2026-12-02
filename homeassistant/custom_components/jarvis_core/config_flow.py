"""The set-up form: where Jarvis Core is, and the shared token."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import JarvisCoreAuthError, JarvisCoreClient, JarvisCoreError
from .const import CONF_TOKEN, CONF_URL, DOMAIN

SCHEMA = vol.Schema({vol.Required(CONF_URL): str, vol.Required(CONF_TOKEN): str})


class JarvisCoreConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            token = user_input[CONF_TOKEN].strip()
            if not url.startswith(("http://", "https://")):
                errors[CONF_URL] = "invalid_url"
            else:
                client = JarvisCoreClient(async_get_clientsession(self.hass), url, token)
                try:
                    await client.health()
                except JarvisCoreAuthError:
                    errors[CONF_TOKEN] = "invalid_auth"
                except JarvisCoreError:
                    errors["base"] = "cannot_connect"
                else:
                    self._async_abort_entries_match({CONF_URL: url})
                    return self.async_create_entry(title="Jarvis Core", data={CONF_URL: url, CONF_TOKEN: token})
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input or {}),
            errors=errors,
        )
