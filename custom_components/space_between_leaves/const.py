"""Constants for the Space Between Leaves integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "space_between_leaves"

DEFAULT_API_URL: Final = "https://api.betweenleaves.space"
CONF_API_URL: Final = "api_url"
# Entities the user shares with Space Between Leaves (entry options).
CONF_ENTITIES: Final = "entities"
# Whether the app may switch the shared entities on and off (entry options).
CONF_ALLOW_CONTROL: Final = "allow_control"

# Fixed public OAuth client registered by the API (PKCE, no secret).
OAUTH_CLIENT_ID: Final = "home-assistant"
OAUTH_SCOPES: Final = ("smarthome:sync", "offline_access")

# Home Assistant domains whose entities can be tracked as accessories.
SUPPORTED_DOMAINS: Final = (
    "switch",
    "light",
    "fan",
    "humidifier",
    "input_boolean",
    "climate",
    "valve",
)

# Events are sent in batches; this is the API's limit per request.
MAX_EVENTS_PER_REQUEST: Final = 1000
# Oldest events are dropped beyond this while the API stays unreachable.
MAX_QUEUED_EVENTS: Final = 20000
