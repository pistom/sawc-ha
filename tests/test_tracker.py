"""Tests for reporting entities and state changes."""

from __future__ import annotations

from datetime import timedelta
import json

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from .conftest import EVENTS_URL, SYNC_URL


def _bodies(aioclient_mock: AiohttpClientMocker, url: str) -> list[dict]:
    return [
        call[2] if isinstance(call[2], dict) else json.loads(call[2])
        for call in aioclient_mock.mock_calls
        if str(call[1]) == url
    ]


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_sync_reports_shared_entities_only(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """The sync lists only the shared entities, with their names and states."""
    hass.states.async_set("switch.grow_light", "off", {"friendly_name": "Grow light"})
    hass.states.async_set("switch.coffee_machine", "on")
    hass.states.async_set("sensor.temperature", "21")
    aioclient_mock.post(SYNC_URL, json={"trackedEntityIds": [], "syncIntervalSeconds": 300})

    await _setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED
    body = _bodies(aioclient_mock, SYNC_URL)[0]
    assert body["instanceId"]
    assert [e["entityId"] for e in body["entities"]] == ["switch.grow_light"]
    assert body["entities"][0]["name"] == "Grow light"
    assert body["entities"][0]["state"] == "off"
    assert body["controlAllowed"] is False


async def test_shared_changes_are_sent(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """On/off changes of shared entities go out; attribute-only updates and others don't."""
    hass.states.async_set("light.lamp", "off")
    hass.states.async_set("switch.other", "off")
    tracked = {"trackedEntityIds": [], "syncIntervalSeconds": 300}
    aioclient_mock.post(SYNC_URL, json=tracked)
    aioclient_mock.post(EVENTS_URL, json=tracked)
    await _setup(hass, config_entry)

    hass.states.async_set("light.lamp", "on", {"brightness": 10})
    hass.states.async_set("light.lamp", "on", {"brightness": 200})
    hass.states.async_set("switch.other", "on")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3))
    await hass.async_block_till_done()

    events = [e for body in _bodies(aioclient_mock, EVENTS_URL) for e in body["events"]]
    assert [(e["entityId"], e["state"]) for e in events] == [("light.lamp", "on")]


async def test_events_wait_for_the_api(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """Changes made while the API is down are sent once it is back."""
    hass.states.async_set("switch.pump", "off")
    tracked = {"trackedEntityIds": ["switch.pump"], "syncIntervalSeconds": 300}
    aioclient_mock.post(SYNC_URL, json=tracked)
    aioclient_mock.post(EVENTS_URL, status=503)
    await _setup(hass, config_entry)

    hass.states.async_set("switch.pump", "on")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3))
    await hass.async_block_till_done()
    hass.states.async_set("switch.pump", "off")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done()
    assert len(_bodies(aioclient_mock, EVENTS_URL)) >= 1

    aioclient_mock.clear_requests()
    aioclient_mock.post(SYNC_URL, json=tracked)
    aioclient_mock.post(EVENTS_URL, json=tracked)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=20))
    await hass.async_block_till_done()

    events = [e for body in _bodies(aioclient_mock, EVENTS_URL) for e in body["events"]]
    assert [e["state"] for e in events] == ["on", "off"]


async def test_rejected_token_starts_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """A 401 from the API (connection removed in the app) asks the user to sign in again."""
    aioclient_mock.post(SYNC_URL, status=401)
    await _setup(hass, config_entry)

    flows = hass.config_entries.flow.async_progress()
    assert any(flow["context"]["source"] == "reauth" for flow in flows)


async def test_unload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """The entry unloads cleanly."""
    aioclient_mock.post(SYNC_URL, json={"trackedEntityIds": [], "syncIntervalSeconds": 300})
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED
