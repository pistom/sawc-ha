"""Runs on/off commands sent from the Space Between Leaves app."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .api import (
    Command,
    SpaceBetweenLeavesAuthError,
    SpaceBetweenLeavesClient,
    SpaceBetweenLeavesError,
)
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# Older commands are refused: a tap from long ago must not switch a heater now.
MAX_COMMAND_AGE = timedelta(seconds=30)
RETRY_MIN = 5.0
RETRY_MAX = 300.0

# Service per domain for on/off; the rest use turn_on/turn_off.
_SERVICES: dict[str, tuple[str, str]] = {"valve": ("open_valve", "close_valve")}


class CommandListener:
    """Keeps a long poll open to the API and runs the commands it returns.

    Only entities the user shares can be switched, whatever the API asks.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: SpaceBetweenLeavesClient,
        instance_id: str,
        shared: Callable[[], list[str]],
    ) -> None:
        """Initialize the listener."""
        self.hass = hass
        self.entry = entry
        self.client = client
        self.instance_id = instance_id
        self._shared = shared

    def start(self) -> None:
        """Listen until the entry unloads (the task is tied to the entry)."""
        self.entry.async_create_background_task(self.hass, self._run(), f"{DOMAIN} commands")

    async def _run(self) -> None:
        delay = RETRY_MIN
        while True:
            started = self.hass.loop.time()
            try:
                commands = await self.client.async_poll_commands(self.instance_id)
            except SpaceBetweenLeavesAuthError:
                self.entry.async_start_reauth(self.hass)
                return
            except SpaceBetweenLeavesError as err:
                _LOGGER.debug("Command poll failed, retrying in %ss: %s", delay, err)
                await asyncio.sleep(delay)
                delay = min(delay * 2, RETRY_MAX)
                continue
            delay = RETRY_MIN
            if not commands:
                # The API holds the poll open; an instant empty answer means it
                # did not, so don't hammer it.
                if self.hass.loop.time() - started < 1:
                    await asyncio.sleep(RETRY_MIN)
                continue
            results = [await self.async_execute(command) for command in commands]
            try:
                await self.client.async_ack_commands(self.instance_id, results)
            except SpaceBetweenLeavesError as err:
                _LOGGER.debug("Could not report command results: %s", err)

    async def async_execute(self, command: Command) -> dict[str, Any]:
        """Switch the entity; returns the result for the API."""
        if command.entity_id not in self._shared():
            return {"id": command.id, "ok": False, "error": "Entity is not shared"}
        if dt_util.utcnow() - command.created_at > MAX_COMMAND_AGE:
            return {"id": command.id, "ok": False, "error": "Command expired"}

        domain = command.entity_id.split(".", 1)[0]
        on_service, off_service = _SERVICES.get(domain, ("turn_on", "turn_off"))
        service = on_service if command.action == "turn_on" else off_service
        try:
            await self.hass.services.async_call(
                domain, service, {"entity_id": command.entity_id}, blocking=True
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Could not %s %s: %s", service, command.entity_id, err)
            return {"id": command.id, "ok": False, "error": str(err)[:200]}
        _LOGGER.debug("Ran %s on %s from Space Between Leaves", service, command.entity_id)
        return {"id": command.id, "ok": True}
