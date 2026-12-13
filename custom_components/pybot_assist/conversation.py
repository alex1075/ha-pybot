"""The PyBot Assist conversation agent.

Order of answering a line (most device control is already handled by Home Assistant's own
intents when the pipeline has "Prefer handling commands locally" on):

0. the home's entities exposed to Assist: commands, questions and lists, by name, alias,
   area or floor (entities.py), with a spoken "yes" needed to unlock or open a garage door;
1. a tool the router recognises: weather, news, directions, nearby places;
2. PyBot itself;
3. when PyBot only has its "I don't know" floor and the line is a question, a web lookup
   (started alongside PyBot so it costs no extra wait).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from . import router, tools
from .home import Home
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
    DOMAIN,
    LOG_FILE,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([PyBotConversationEntity(hass, entry)])


class PyBotConversationEntity(conversation.ConversationEntity, conversation.AbstractConversationAgent):
    """Answers with tools, PyBot, then the web."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.home = Home(hass)
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": entry.title,
            "manufacturer": "Hugging Face PyBot",
            "model": "Rule-based chatbot",
            "entry_type": "service",
        }

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        # PyBot speaks English only; MATCH_ALL lets en-GB and en-US pipelines pick it.
        return MATCH_ALL

    @property
    def _opts(self) -> dict:
        return {**self.entry.data, **self.entry.options}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self.entry, self)

    async def async_will_remove_from_hass(self) -> None:
        conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    async def _async_handle_message(
        self, user_input: conversation.ConversationInput, chat_log: conversation.ChatLog
    ) -> conversation.ConversationResult:
        start = time.perf_counter()
        text = user_input.text
        reply, source = await self._answer(text, chat_log.conversation_id, user_input.context, user_input.device_id)
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=reply)
        )
        if self._opts.get(CONF_LOG_TURNS, True):
            await self._log_turn(text, reply, source, time.perf_counter() - start)
        return conversation.async_get_result_from_chat_log(user_input, chat_log)

    async def _answer(self, text: str, conversation_id: str, context, device_id: str | None = None) -> tuple[str, str]:
        opts = self._opts
        # 0. the home's own entities, as exposed to Assist
        if opts.get(CONF_CONTROL, True):
            try:
                if (reply := await self.home.answer(text, conversation_id, context, device_id)) is not None:
                    return reply, "home"
            except Exception:  # noqa: BLE001 - never lose a turn to the matcher
                _LOGGER.exception("PyBot Assist entity matcher failed")
        session = async_get_clientsession(self.hass)
        key = opts.get(CONF_GOOGLE_KEY) or ""
        home = (self.hass.config.latitude, self.hass.config.longitude)
        imperial = self.hass.config.units is US_CUSTOMARY_SYSTEM

        # 1. tools
        if r := router.route(text, maps_enabled=True):
            try:
                if r.tool == "weather" and (entity := opts.get(CONF_WEATHER_ENTITY)):
                    return await tools.fetch_weather(self.hass, entity, r.args["when"]), "tool:weather"
                if r.tool == "news":
                    return await tools.fetch_news(session, opts.get(CONF_NEWS_FEED) or DEFAULT_NEWS_FEED,
                                                  r.args["topic"]), "tool:news"
                if r.tool == "directions" and key:
                    return await tools.fetch_directions(session, key, r.args["origin"], r.args["destination"],
                                                        r.args["mode"], home, imperial), "tool:directions"
                if r.tool == "places" and key:
                    return await tools.fetch_places(session, key, r.args["query"], r.args["open_now"],
                                                    home), "tool:places"
            except Exception:  # noqa: BLE001 - a broken tool falls through to PyBot
                _LOGGER.exception("PyBot Assist tool %s failed", r.tool)

        # 2./3. PyBot and a web lookup. The lookup starts at once for questions so it costs no
        # extra wait. PyBot matches on keywords ("what is fluorescence lifetime imaging" got an
        # answer about Lifetime ISAs), so for what-is / who-is questions a web answer goes first.
        web_task = None
        if opts.get(CONF_WEB_LOOKUP, True) and router.looks_like_question(text):
            web_task = self.hass.async_create_task(
                tools.web_lookup(session, router.web_query(text)), eager_start=True
            )
        if web_task is not None and router.is_definition(text):
            if found := await self._await_web(web_task):
                return f"{found[0]} (from {found[1]})", f"web:{found[1].lower()}"
            web_task = None

        client = PyBotClient(session, opts[CONF_URL], opts.get(CONF_TOKEN))
        try:
            result = await client.turn(text, conversation_id)
        except PyBotError as err:
            _LOGGER.warning("PyBot server unavailable: %s", err)
            result = {"reply": "My PyBot brain isn't answering right now.", "module": None, "fallback": True}

        if web_task is not None:
            if result.get("fallback") and (found := await self._await_web(web_task)):
                return f"{found[0]} (from {found[1]})", f"web:{found[1].lower()}"
            web_task.cancel()
        return result["reply"], f"pybot:{result.get('module')}"

    @staticmethod
    async def _await_web(task) -> tuple[str, str] | None:
        try:
            return await asyncio.wait_for(task, timeout=8)
        except Exception:  # noqa: BLE001 - a timeout or a failed lookup is just no answer
            return None

    async def _log_turn(self, text: str, reply: str, source: str, seconds: float) -> None:
        line = json.dumps({"time": dt_util.now().isoformat(timespec="seconds"), "text": text,
                           "reply": reply, "source": source, "ms": round(seconds * 1000)})
        path = self.hass.config.path(LOG_FILE)

        def _write() -> None:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")

        try:
            await self.hass.async_add_executor_job(_write)
        except OSError as err:
            _LOGGER.debug("Could not log turn: %s", err)
