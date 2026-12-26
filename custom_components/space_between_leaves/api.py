"""Client for the Space Between Leaves smart-home API.

Kept free of Home Assistant imports: it is meant to move into its own PyPI
library when the integration is submitted to Home Assistant core.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiohttp

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
# The API holds a command poll open for ~25 s.
POLL_TIMEOUT = aiohttp.ClientTimeout(total=45)


class SpaceBetweenLeavesError(Exception):
    """Base error of the client."""


class SpaceBetweenLeavesConnectionError(SpaceBetweenLeavesError):
    """The API could not be reached or answered with a server error."""


class SpaceBetweenLeavesAuthError(SpaceBetweenLeavesError):
    """The access token was rejected (expired, revoked or missing scope)."""


@dataclass(frozen=True, slots=True)
class Entity:
    """A switchable entity reported to the API."""

    entity_id: str
    name: str
    state: str
    last_changed: datetime

    def as_dict(self) -> dict[str, Any]:
        """Return the API representation."""
        return {
            "entityId": self.entity_id,
            "name": self.name,
            "state": self.state,
            "lastChanged": self.last_changed.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class StateEvent:
    """One state change of a tracked entity."""

    entity_id: str
    state: str
    changed_at: datetime

    def as_dict(self) -> dict[str, Any]:
        """Return the API representation."""
        return {
            "entityId": self.entity_id,
            "state": self.state,
            "changedAt": self.changed_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StateEvent:
        """Rebuild an event stored with as_dict()."""
        return cls(
            entity_id=data["entityId"],
            state=data["state"],
            changed_at=datetime.fromisoformat(data["changedAt"]),
        )


@dataclass(frozen=True, slots=True)
class Command:
    """Switch a shared entity on or off, as asked in the app."""

    id: str
    entity_id: str
    action: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class SyncResult:
    """What the API wants from the integration."""

    tracked_entity_ids: frozenset[str]
    sync_interval_seconds: int


class SpaceBetweenLeavesClient:
    """Pushes entities and state changes to the API (outbound only)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        api_url: str,
        access_token: Callable[[], Awaitable[str]],
    ) -> None:
        """Initialize with a session, the API base URL and a token getter."""
        self._session = session
        self._base = api_url.rstrip("/") + "/api/v1/integrations/home-assistant"
        self._access_token = access_token

    async def async_sync(
        self,
        instance_id: str,
        name: str,
        entities: list[Entity],
        ha_version: str | None = None,
        integration_version: str | None = None,
        control_allowed: bool | None = None,
    ) -> SyncResult:
        """Send the full entity list; returns the entities the user tracks."""
        body: dict[str, Any] = {
            "instanceId": instance_id,
            "name": name,
            "entities": [entity.as_dict() for entity in entities],
        }
        if ha_version:
            body["haVersion"] = ha_version
        if integration_version:
            body["integrationVersion"] = integration_version
        if control_allowed is not None:
            body["controlAllowed"] = control_allowed
        return _sync_result(await self._post("/sync", body))

    async def async_send_events(self, instance_id: str, events: list[StateEvent]) -> SyncResult:
        """Send state changes of tracked entities (at most 1000 per call)."""
        body = {"instanceId": instance_id, "events": [event.as_dict() for event in events]}
        return _sync_result(await self._post("/events", body))

    async def async_poll_commands(self, instance_id: str) -> list[Command]:
        """Wait (up to ~25 s) for commands from the app."""
        data = await self._post("/commands/poll", {"instanceId": instance_id}, POLL_TIMEOUT)
        return [
            Command(
                id=item["id"],
                entity_id=item["entityId"],
                action=item["action"],
                created_at=datetime.fromisoformat(item["createdAt"]),
            )
            for item in data.get("commands", [])
        ]

    async def async_ack_commands(self, instance_id: str, results: list[dict[str, Any]]) -> None:
        """Report which commands ran ({"id", "ok", "error"?})."""
        await self._post("/commands/ack", {"instanceId": instance_id, "results": results})

    async def _post(
        self,
        path: str,
        body: dict[str, Any],
        timeout: aiohttp.ClientTimeout = REQUEST_TIMEOUT,
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {await self._access_token()}"}
        try:
            async with self._session.post(
                self._base + path, json=body, headers=headers, timeout=timeout
            ) as response:
                if response.status in (401, 403):
                    raise SpaceBetweenLeavesAuthError(f"Rejected with HTTP {response.status}")
                if response.status >= 500 or response.status == 429:
                    raise SpaceBetweenLeavesConnectionError(f"HTTP {response.status}")
                if response.status >= 400:
                    # The request itself is wrong; retrying it would not help.
                    text = await response.text()
                    raise SpaceBetweenLeavesError(f"HTTP {response.status}: {text[:200]}")
                data: dict[str, Any] = await response.json()
                return data
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SpaceBetweenLeavesConnectionError(str(err)) from err


def _sync_result(data: dict[str, Any]) -> SyncResult:
    return SyncResult(
        tracked_entity_ids=frozenset(data.get("trackedEntityIds", [])),
        sync_interval_seconds=int(data.get("syncIntervalSeconds", 300)),
    )
