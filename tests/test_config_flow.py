"""Tests for the OAuth config flow."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_entry_oauth2_flow
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.space_between_leaves.const import DOMAIN

from .conftest import AUTHORIZE_URL, TOKEN_URL, USER_ID, access_token

DEFAULT_INPUT = {"advanced": {"api_url": "https://api.betweenleaves.space"}}


async def _sign_in(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    flow_id: str,
    url: str,
    sub: str = USER_ID,
):
    query = parse_qs(urlparse(url).query)
    assert url.startswith(AUTHORIZE_URL)
    assert query["client_id"] == ["home-assistant"]
    assert query["scope"] == ["smarthome:sync offline_access"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["resource"] == ["https://api.betweenleaves.space/mcp"]

    client = await hass_client_no_auth()
    resp = await client.get(f"/auth/external/callback?code=abcd&state={query['state'][0]}")
    assert resp.status == 200

    aioclient_mock.post(
        TOKEN_URL,
        json={
            "access_token": access_token(sub),
            "refresh_token": "refresh",
            "token_type": "Bearer",
            "expires_in": 3600,
        },
    )
    return await hass.config_entries.flow.async_configure(flow_id)


@pytest.mark.usefixtures("current_request_with_host", "mock_setup_entry")
async def test_full_flow(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Signing in creates one entry for the account."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], DEFAULT_INPUT)
    assert result["type"] is FlowResultType.EXTERNAL_STEP

    result = await _sign_in(
        hass, hass_client_no_auth, aioclient_mock, result["flow_id"], result["url"]
    )

    # After signing in, the user picks what to share.
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "entities"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"entities": ["switch.grow_light"], "allow_control": True}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.options == {"entities": ["switch.grow_light"], "allow_control": True}
    assert entry.unique_id == USER_ID
    assert entry.data["api_url"] == "https://api.betweenleaves.space"
    # The code exchange carried the PKCE verifier and the resource.
    token_request = aioclient_mock.mock_calls[-1][2]
    assert token_request["resource"] == "https://api.betweenleaves.space/mcp"
    assert token_request["code_verifier"]
    assert "client_secret" not in token_request


@pytest.mark.usefixtures("current_request_with_host", "mock_setup_entry")
async def test_same_account_twice(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """A second sign-in to the same account is refused."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], DEFAULT_INPUT)
    result = await _sign_in(
        hass, hass_client_no_auth, aioclient_mock, result["flow_id"], result["url"]
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.usefixtures("current_request_with_host", "mock_setup_entry")
async def test_reauth(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Reauth updates the token of the same account."""
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _sign_in(
        hass, hass_client_no_auth, aioclient_mock, result["flow_id"], result["url"]
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"


@pytest.mark.usefixtures("current_request_with_host", "mock_setup_entry")
async def test_reauth_wrong_account(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Reauth with another account is refused."""
    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _sign_in(
        hass,
        hass_client_no_auth,
        aioclient_mock,
        result["flow_id"],
        result["url"],
        sub="someone-else",
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"


async def test_implementation_key() -> None:
    """Production keeps the plain domain key; other servers get their own."""
    from custom_components.space_between_leaves.oauth import implementation_domain

    assert implementation_domain("https://api.betweenleaves.space/") == DOMAIN
    assert implementation_domain("http://localhost:4201").startswith(f"{DOMAIN}_")
    assert config_entry_oauth2_flow  # imported for the callback view


@pytest.mark.usefixtures("mock_setup_entry")
async def test_options_change_shared_devices(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Configure changes the shared devices."""
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities": ["light.lamp", "switch.heater"], "allow_control": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {
        "entities": ["light.lamp", "switch.heater"],
        "allow_control": False,
    }
