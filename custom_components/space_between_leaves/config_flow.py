"""Config flow: sign in to Space Between Leaves with OAuth."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import config_entry_oauth2_flow, selector
import jwt
import voluptuous as vol

from .const import (
    CONF_ALLOW_CONTROL,
    CONF_API_URL,
    CONF_ENTITIES,
    DEFAULT_API_URL,
    DOMAIN,
    OAUTH_SCOPES,
    SUPPORTED_DOMAINS,
)
from .oauth import SpaceBetweenLeavesOAuth2Implementation

SECTION_ADVANCED = "advanced"
# Only a test server needs another address.
USER_SCHEMA = vol.Schema(
    {
        vol.Required(SECTION_ADVANCED): section(
            vol.Schema({vol.Required(CONF_API_URL, default=DEFAULT_API_URL): str}),
            {"collapsed": True},
        )
    }
)

# Only what the user picks here leaves Home Assistant.
ENTITIES_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_ENTITIES, default=[]): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=list(SUPPORTED_DOMAINS), multiple=True)
        ),
        vol.Optional(CONF_ALLOW_CONTROL, default=True): selector.BooleanSelector(),
    }
)


class OAuth2FlowHandler(config_entry_oauth2_flow.AbstractOAuth2FlowHandler, domain=DOMAIN):
    """Sign in on the Space Between Leaves page and come back with a token."""

    DOMAIN = DOMAIN
    VERSION = 1

    def __init__(self) -> None:
        """Start with the production API."""
        super().__init__()
        self._api_url = DEFAULT_API_URL
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowHandler:
        """Change the shared devices later (Configure)."""
        return OptionsFlowHandler()

    @property
    def logger(self) -> logging.Logger:
        """Return the logger."""
        return logging.getLogger(__name__)

    @property
    def extra_authorize_data(self) -> dict[str, Any]:
        """Scopes asked for on the consent page."""
        return {"scope": " ".join(OAUTH_SCOPES)}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm, with the server address tucked away in a collapsed section, then sign in."""
        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=USER_SCHEMA)
        api_url = user_input.get(SECTION_ADVANCED, {}).get(CONF_API_URL) or DEFAULT_API_URL
        self._api_url = api_url.strip().rstrip("/")
        return await self._async_start_sign_in()

    async def _async_start_sign_in(self) -> ConfigFlowResult:
        implementation = SpaceBetweenLeavesOAuth2Implementation(self.hass, self._api_url)
        config_entry_oauth2_flow.async_register_implementation(self.hass, DOMAIN, implementation)
        self.flow_impl = implementation
        return await self.async_step_auth()

    async def async_oauth_create_entry(self, data: dict[str, Any]) -> ConfigFlowResult:
        """One entry per Space Between Leaves account."""
        claims = jwt.decode(data["token"]["access_token"], options={"verify_signature": False})
        await self.async_set_unique_id(str(claims["sub"]))
        data[CONF_API_URL] = self._api_url

        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)

        self._abort_if_unique_id_configured()
        self._data = data
        return await self.async_step_entities()

    async def async_step_entities(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick the devices to share; nothing else leaves Home Assistant."""
        if user_input is None:
            return self.async_show_form(step_id="entities", data_schema=ENTITIES_SCHEMA)
        return self.async_create_entry(
            title="Space Between Leaves",
            data=self._data,
            options={
                CONF_ENTITIES: user_input.get(CONF_ENTITIES, []),
                CONF_ALLOW_CONTROL: user_input.get(CONF_ALLOW_CONTROL, True),
            },
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The API rejected the token (e.g. disconnected in the app)."""
        self._api_url = entry_data.get(CONF_API_URL, DEFAULT_API_URL)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask before sending the user to sign in again."""
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self._async_start_sign_in()


class OptionsFlowHandler(OptionsFlowWithReload):
    """Change which devices are shared with Space Between Leaves."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the device picker with the current choice."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_ENTITIES: user_input.get(CONF_ENTITIES, []),
                    CONF_ALLOW_CONTROL: user_input.get(CONF_ALLOW_CONTROL, True),
                }
            )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                ENTITIES_SCHEMA, self.config_entry.options
            ),
        )
