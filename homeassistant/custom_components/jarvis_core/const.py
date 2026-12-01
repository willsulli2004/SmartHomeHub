"""Constants for the Jarvis Core integration."""

DOMAIN = "jarvis_core"

CONF_URL = "url"
CONF_TOKEN = "token"

# How long to wait for Jarvis Core. The first stage only matches triggers, so it
# is quick; the fallback stage waits for Claude.
FIRST_TIMEOUT_SECONDS = 5
FALLBACK_TIMEOUT_SECONDS = 45
