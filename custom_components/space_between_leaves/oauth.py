"""OAuth implementation for the Space Between Leaves account."""

from __future__ import annotations

import hashlib
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import OAuth2TokenRequestConnectionError
from homeassistant.helpers.config_entry_oauth2_flow import LocalOAuth2ImplementationWithPkce

from .const import DEFAULT_API_URL, DOMAIN, OAUTH_CLIENT_ID


def implementation_domain(api_url: str) -> str:
    """Key the implementation is registered under (one per API URL)."""
    if api_url.rstrip("/") == DEFAULT_API_URL:
        return DOMAIN
    return f"{DOMAIN}_{hashlib.sha256(api_url.encode()).hexdigest()[:8]}"


class SpaceBetweenLeavesOAuth2Implementation(LocalOAuth2ImplementationWithPkce):
    """Authorization code flow with PKCE against our API (public client, no secret)."""

    def __init__(self, hass: HomeAssistant, api_url: str) -> None:
        """Initialize for the given API base URL."""
        base = api_url.rstrip("/")
        self.api_url = base
        super().__init__(
            hass,
            implementation_domain(base),
            OAUTH_CLIENT_ID,
            authorize_url=f"{base}/api/auth/oauth2/authorize",
            token_url=f"{base}/api/auth/oauth2/token",
        )

    @property
    def name(self) -> str:
        """Name shown if several implementations exist."""
        return "Space Between Leaves"

    @property
    def extra_authorize_data(self) -> dict[str, Any]:
        """Ask for the smart-home scope, bound to our API resource."""
        return super().extra_authorize_data | {"resource": f"{self.api_url}/mcp"}

    @property
    def extra_token_resolve_data(self) -> dict:
        """The code exchange names the same resource as the authorization."""
        return super().extra_token_resolve_data | {"resource": f"{self.api_url}/mcp"}

    async def _async_refresh_token(self, token: dict) -> dict:
        """Refresh the token for the same resource (rotated refresh token included)."""
        new_token = await self._token_request(
            {
                "grant_type": "refresh_token",
                "refresh_token": token["refresh_token"],
                "resource": f"{self.api_url}/mcp",
            }
        )
        if not new_token.get("access_token"):
            raise OAuth2TokenRequestConnectionError(domain=DOMAIN)
        return {**token, **new_token}
