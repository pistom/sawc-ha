"""Tests for running commands from the app."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.space_between_leaves.api import Command
from custom_components.space_between_leaves.commands import CommandListener


def _listener(hass: HomeAssistant, entry: MockConfigEntry, shared: list[str]) -> CommandListener:
    return CommandListener(hass, entry, MagicMock(), "instance", lambda: shared)


def _command(entity_id: str, action: str = "turn_on", age: float = 0) -> Command:
    return Command(
        id="c1",
        entity_id=entity_id,
        action=action,
        created_at=dt_util.utcnow() - timedelta(seconds=age),
    )


async def test_switches_a_shared_entity(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """A command for a shared entity calls its on/off service."""
    calls: list[ServiceCall] = async_mock_service(hass, "switch", "turn_off")
    result = await _listener(hass, config_entry, ["switch.pump"]).async_execute(
        _command("switch.pump", "turn_off")
    )
    assert result == {"id": "c1", "ok": True}
    assert calls[0].data["entity_id"] == "switch.pump"


async def test_valves_open_and_close(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Valves use open_valve/close_valve."""
    calls = async_mock_service(hass, "valve", "open_valve")
    result = await _listener(hass, config_entry, ["valve.main"]).async_execute(
        _command("valve.main")
    )
    assert result["ok"] is True
    assert len(calls) == 1


async def test_refuses_entities_not_shared(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Whatever the API asks, only shared entities can be switched."""
    calls = async_mock_service(hass, "lock", "turn_on")
    result = await _listener(hass, config_entry, ["switch.pump"]).async_execute(
        _command("lock.front_door")
    )
    assert result["ok"] is False
    assert calls == []


async def test_refuses_old_commands(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """A command older than 30 s is not run."""
    calls = async_mock_service(hass, "switch", "turn_on")
    result = await _listener(hass, config_entry, ["switch.heater"]).async_execute(
        _command("switch.heater", age=120)
    )
    assert result == {"id": "c1", "ok": False, "error": "Command expired"}
    assert calls == []
