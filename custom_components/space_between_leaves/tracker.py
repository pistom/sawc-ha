"""Reports switchable entities and their state changes to Space Between Leaves."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .api import (
    Entity,
    SpaceBetweenLeavesAuthError,
    SpaceBetweenLeavesClient,
    SpaceBetweenLeavesConnectionError,
    SpaceBetweenLeavesError,
    StateEvent,
)
from .const import (
    CONF_ALLOW_CONTROL,
    CONF_ENTITIES,
    DOMAIN,
    MAX_EVENTS_PER_REQUEST,
    MAX_QUEUED_EVENTS,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# Changes that come in together (e.g. a scene) go out in one request.
FLUSH_DELAY = 0.3
RETRY_MIN = 15.0
RETRY_MAX = 900.0


class StateTracker:
    """Sends the shared entities periodically and each of their on/off changes.

    Changes are queued (and stored on disk) before sending, so nothing is lost
    while the API or the internet is down; the API orders them by time.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: SpaceBetweenLeavesClient,
        instance_id: str,
    ) -> None:
        """Initialize the tracker."""
        self.hass = hass
        self.entry = entry
        self.client = client
        self.instance_id = instance_id
        self._store: Store[list[dict[str, Any]]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.queue"
        )
        self._queue: list[StateEvent] = []
        self._lock = asyncio.Lock()
        self._unsub_state: CALLBACK_TYPE | None = None
        self._unsub_interval: CALLBACK_TYPE | None = None
        self._unsub_flush: CALLBACK_TYPE | None = None
        self._sync_interval = 0
        self._retry_delay = RETRY_MIN
        self._integration_version: str | None = None

    async def async_setup(self) -> None:
        """Load events queued before a restart."""
        stored = await self._store.async_load() or []
        self._queue = [StateEvent.from_dict(item) for item in stored]
        integration = await async_get_integration(self.hass, DOMAIN)
        self._integration_version = str(integration.version) if integration.version else None

    async def async_start(self) -> None:
        """First sync once Home Assistant has loaded every integration."""
        if self.shared:
            # Every shared entity is reported right away, so a device assigned in
            # the app is logged from its next change on (the API ignores the rest).
            self._unsub_state = async_track_state_change_event(
                self.hass, self.shared, self._on_state_change
            )
        await self.async_sync()
        self._schedule_flush(0)

    async def async_stop(self) -> None:
        """Stop listening; queued events stay on disk for the next start."""
        for unsub in (self._unsub_state, self._unsub_interval, self._unsub_flush):
            if unsub:
                unsub()
        self._unsub_state = self._unsub_interval = self._unsub_flush = None
        await self._store.async_save([event.as_dict() for event in self._queue])

    # ─── Sync ────────────────────────────────────────────────────────────────

    @property
    def shared(self) -> list[str]:
        """Entities the user chose to share (entry options)."""
        return list(self.entry.options.get(CONF_ENTITIES, []))

    def entities(self) -> list[Entity]:
        """The shared entities, as Home Assistant sees them now (missing ones are left out)."""
        entities = []
        for entity_id in self.shared:
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            entities.append(
                Entity(
                    entity_id=state.entity_id,
                    name=state.name,
                    state=state.state,
                    last_changed=state.last_changed,
                )
            )
        return entities

    async def async_sync(self, *_: Any) -> None:
        """Send the entity list and pick up which entities the user tracks."""
        try:
            result = await self.client.async_sync(
                self.instance_id,
                self.hass.config.location_name,
                self.entities(),
                ha_version=HA_VERSION,
                integration_version=self._integration_version,
                # The app hides its switches when control is off.
                control_allowed=bool(self.entry.options.get(CONF_ALLOW_CONTROL, True)),
            )
        except SpaceBetweenLeavesAuthError:
            self.entry.async_start_reauth(self.hass)
            return
        except SpaceBetweenLeavesError as err:
            _LOGGER.warning("Sync with Space Between Leaves failed: %s", err)
            return
        self._set_sync_interval(result.sync_interval_seconds)

    @callback
    def _set_sync_interval(self, seconds: int) -> None:
        if seconds == self._sync_interval:
            return
        self._sync_interval = seconds
        if self._unsub_interval:
            self._unsub_interval()
        self._unsub_interval = async_track_time_interval(
            self.hass, self.async_sync, timedelta(seconds=seconds), name=f"{DOMAIN} sync"
        )

    # ─── Events ──────────────────────────────────────────────────────────────

    @callback
    def _on_state_change(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        old_state = event.data["old_state"]
        if new_state is None:
            return
        # Attribute-only updates (brightness, temperature…) are not on/off changes.
        if old_state is not None and old_state.state == new_state.state:
            return
        self._enqueue(
            StateEvent(
                entity_id=new_state.entity_id,
                state=new_state.state,
                changed_at=new_state.last_changed,
            )
        )

    @callback
    def _enqueue(self, event: StateEvent) -> None:
        self._queue.append(event)
        if len(self._queue) > MAX_QUEUED_EVENTS:
            del self._queue[: len(self._queue) - MAX_QUEUED_EVENTS]
        self._store.async_delay_save(self._serialize, 5)
        self._schedule_flush(FLUSH_DELAY)

    def _serialize(self) -> list[dict[str, Any]]:
        return [event.as_dict() for event in self._queue]

    @callback
    def _schedule_flush(self, delay: float) -> None:
        if self._unsub_flush:
            self._unsub_flush()
        self._unsub_flush = async_call_later(self.hass, delay, self._async_flush_job)

    async def _async_flush_job(self, _now: Any) -> None:
        self._unsub_flush = None
        await self.async_flush()

    async def async_flush(self) -> None:
        """Send queued events; on failure retry later with growing delays."""
        async with self._lock:
            while self._queue:
                batch = self._queue[:MAX_EVENTS_PER_REQUEST]
                try:
                    await self.client.async_send_events(self.instance_id, batch)
                except SpaceBetweenLeavesAuthError:
                    self.entry.async_start_reauth(self.hass)
                    return
                except SpaceBetweenLeavesConnectionError as err:
                    _LOGGER.debug(
                        "Sending events failed, retrying in %ss: %s", self._retry_delay, err
                    )
                    self._schedule_flush(self._retry_delay)
                    self._retry_delay = min(self._retry_delay * 2, RETRY_MAX)
                    return
                except SpaceBetweenLeavesError as err:
                    # The API refused this batch for good; keep the rest flowing.
                    _LOGGER.warning("Space Between Leaves rejected %s events: %s", len(batch), err)
                del self._queue[: len(batch)]
                self._retry_delay = RETRY_MIN
            self._store.async_delay_save(self._serialize, 1)
