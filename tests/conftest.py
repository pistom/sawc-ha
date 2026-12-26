"""Fixtures for Space Between Leaves tests."""

from __future__ import annotations

from collections.abc import Generator
import time
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
import jwt
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.space_between_leaves.const import CONF_API_URL, DEFAULT_API_URL, DOMAIN

API = DEFAULT_API_URL
SYNC_URL = f"{API}/api/v1/integrations/home-assistant/sync"
EVENTS_URL = f"{API}/api/v1/integrations/home-assistant/events"
TOKEN_URL = f"{API}/api/auth/oauth2/token"
AUTHORIZE_URL = f"{API}/api/auth/oauth2/authorize"
USER_ID = "user-123"


def access_token(sub: str = USER_ID) -> str:
    """An unsigned JWT like the ones our API issues."""
    return jwt.encode(
        {"sub": sub, "azp": "home-assistant"},
        "test-secret-that-is-long-enough-for-hs256",
        algorithm="HS256",
    )


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components."""


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """A signed-in entry with a valid token."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Space Between Leaves",
        unique_id=USER_ID,
        options={
            "entities": ["switch.grow_light", "light.lamp", "switch.pump"],
            "allow_control": False,
        },
        data={
            "auth_implementation": DOMAIN,
            CONF_API_URL: API,
            "token": {
                "access_token": access_token(),
                "refresh_token": "refresh",
                "token_type": "Bearer",
                "expires_in": 3600,
                "expires_at": time.time() + 3600,
            },
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Skip setting the entry up (config flow tests)."""
    with patch(
        "custom_components.space_between_leaves.async_setup_entry", return_value=True
    ) as mock:
        yield mock
