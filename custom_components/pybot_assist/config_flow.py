"""Config and options flow for PyBot Assist."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import PyBotClient, PyBotError
from .const import (
    CONF_CONTROL,
    CONF_GOOGLE_KEY,
    CONF_LOG_TURNS,
    CONF_NEWS_FEED,
    CONF_TOKEN,
    CONF_URL,
    CONF_WEATHER_ENTITY,
    CONF_WEB_LOOKUP,
    DEFAULT_NEWS_FEED,
    DEFAULT_URL,
    DOMAIN,
)

PASSWORD = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))


def _options_schema(hass, current: dict[str, Any]) -> vol.Schema:
    weather_default = current.get(CONF_WEATHER_ENTITY) or next(iter(hass.states.async_entity_ids("weather")), None)
    weather_key = (vol.Optional(CONF_WEATHER_ENTITY, default=weather_default) if weather_default
                   else vol.Optional(CONF_WEATHER_ENTITY))
    return vol.Schema({
        weather_key: selector.EntitySelector(selector.EntitySelectorConfig(domain="weather")),
        vol.Optional(CONF_NEWS_FEED, default=current.get(CONF_NEWS_FEED, DEFAULT_NEWS_FEED)):
            selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.URL)),
        vol.Optional(CONF_GOOGLE_KEY, description={"suggested_value": current.get(CONF_GOOGLE_KEY)}): PASSWORD,
        vol.Optional(CONF_CONTROL, default=current.get(CONF_CONTROL, True)): bool,
        vol.Optional(CONF_WEB_LOOKUP, default=current.get(CONF_WEB_LOOKUP, True)): bool,
        vol.Optional(CONF_LOG_TURNS, default=current.get(CONF_LOG_TURNS, True)): bool,
    })


class PyBotAssistConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].rstrip("/")
            self._async_abort_entries_match({CONF_URL: url})
            client = PyBotClient(async_get_clientsession(self.hass), url, user_input.get(CONF_TOKEN))
            try:
                await client.health()
                await client.turn("hello", "pybot_assist_setup_check")
            except PyBotError as err:
                errors["base"] = "invalid_auth" if "token" in str(err) else "cannot_connect"
            else:
                return self.async_create_entry(
                    title="PyBot Assist",
                    data={CONF_URL: url, CONF_TOKEN: user_input.get(CONF_TOKEN) or ""},
                )
        schema = vol.Schema({
            vol.Required(CONF_URL, default=(user_input or {}).get(CONF_URL, DEFAULT_URL)): str,
            vol.Optional(CONF_TOKEN): PASSWORD,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PyBotAssistOptionsFlow()


class PyBotAssistOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        schema = _options_schema(self.hass, dict(self.config_entry.options))
        return self.async_show_form(step_id="init", data_schema=schema)
