"""The Space Between Leaves integration.

Reports the on/off periods of chosen devices (grow lights, heaters, pumps…)
to Space Between Leaves, where they land in the care log of the plants the
devices are assigned to. Home Assistant always connects out; nothing needs to
reach the home, so no remote access is required.
"""

from __future__ import annotations

from dataclasses import dataclass

from aiohttp import ClientError, ClientResponseError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_entry_oauth2_flow, instance_id
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.start import async_at_started

from .api import (
    SpaceBetweenLeavesAuthError,
    SpaceBetweenLeavesClient,
    SpaceBetweenLeavesConnectionError,
)
from .commands import CommandListener
from .const import CONF_ALLOW_CONTROL, CONF_API_URL, DEFAULT_API_URL, DOMAIN
from .oauth import SpaceBetweenLeavesOAuth2Implementation
from .tracker import StateTracker


@dataclass
class RuntimeData:
    """What a loaded entry keeps."""

    tracker: StateTracker


type SpaceBetweenLeavesConfigEntry = ConfigEntry[RuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: SpaceBetweenLeavesConfigEntry) -> bool:
    """Check the sign-in, then start reporting once Home Assistant has started."""
    api_url = entry.data.get(CONF_API_URL, DEFAULT_API_URL)
    # Implementations are not persisted; register ours again for this entry's server.
    config_entry_oauth2_flow.async_register_implementation(
        hass, DOMAIN, SpaceBetweenLeavesOAuth2Implementation(hass, api_url)
    )
    implementation = await config_entry_oauth2_flow.async_get_config_entry_implementation(
        hass, entry
    )
    session = config_entry_oauth2_flow.OAuth2Session(hass, entry, implementation)
    try:
        await session.async_ensure_token_valid()
    except ClientResponseError as err:
        if 400 <= err.status < 500:
            raise ConfigEntryAuthFailed("Sign in to Space Between Leaves again") from err
        raise ConfigEntryNotReady from err
    except ClientError as err:
        raise ConfigEntryNotReady from err

    async def access_token() -> str:
        try:
            await session.async_ensure_token_valid()
        except ClientResponseError as err:
            if 400 <= err.status < 500:
                raise SpaceBetweenLeavesAuthError("Refresh token rejected") from err
            raise SpaceBetweenLeavesConnectionError(str(err)) from err
        except ClientError as err:
            raise SpaceBetweenLeavesConnectionError(str(err)) from err
        return str(session.token["access_token"])

    client = SpaceBetweenLeavesClient(async_get_clientsession(hass), api_url, access_token)
    tracker = StateTracker(hass, entry, client, await instance_id.async_get(hass))
    await tracker.async_setup()
    entry.runtime_data = RuntimeData(tracker=tracker)

    async def _start(_hass: HomeAssistant) -> None:
        await tracker.async_start()
        if entry.options.get(CONF_ALLOW_CONTROL, True) and tracker.shared:
            # Switching from the app; only shared entities, see CommandListener.
            CommandListener(
                hass, entry, client, tracker.instance_id, lambda: tracker.shared
            ).start()

    # Before start, other integrations' entities may not exist yet and would
    # look removed to the API.
    entry.async_on_unload(async_at_started(hass, _start))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SpaceBetweenLeavesConfigEntry) -> bool:
    """Stop reporting; queued changes are kept for the next start."""
    await entry.runtime_data.tracker.async_stop()
    return True
