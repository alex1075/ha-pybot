"""Reads Home Assistant's registries into entities.Ent/Area and carries out Commands."""
from __future__ import annotations

import logging
import time

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)

from . import entities as E
from .const import CONFIRM_SECONDS

_LOGGER = logging.getLogger(__name__)
ASSISTANT = "conversation"


def snapshot(hass: HomeAssistant) -> tuple[list[E.Ent], list[E.Area]]:
    """The entities exposed to Assist and the home's areas, read fresh for this question."""
    ents_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    ents: list[E.Ent] = []
    for state in hass.states.async_all():
        if not async_should_expose(hass, ASSISTANT, state.entity_id):
            continue
        entry = ents_reg.async_get(state.entity_id)
        aliases = [a for a in (entry.aliases if entry else ()) if isinstance(a, str) and a.strip()]
        area_id = entry.area_id if entry else None
        if area_id is None and entry and entry.device_id and (dev := dev_reg.async_get(entry.device_id)):
            area_id = dev.area_id
        ents.append(E.Ent(state.entity_id, state.name, aliases, area_id, state.state, dict(state.attributes)))

    floors = fr.async_get(hass)
    areas: list[E.Area] = []
    for area in ar.async_get(hass).async_list_areas():
        floor = floors.async_get_floor(area.floor_id) if area.floor_id else None
        areas.append(E.Area(
            area.id, area.name, [a for a in area.aliases if isinstance(a, str)], area.floor_id,
            [floor.name, *[a for a in floor.aliases if isinstance(a, str)]] if floor else [],
            getattr(area, "temperature_entity_id", None), getattr(area, "humidity_entity_id", None),
        ))
    return ents, areas


def _cap(text: str) -> str:
    """Start a reply with a capital: aliases are often typed in lower case ("back door")."""
    return text[:1].upper() + text[1:]


class Home:
    """Understands lines about the home and remembers actions waiting for a 'yes'."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._pending: dict[str, tuple[E.Command, float]] = {}

    async def answer(self, text: str, conversation_id: str, context: Context, device_id: str | None = None) -> str | None:
        """A reply if the line was about the home, else None."""
        now = time.monotonic()
        self._pending = {k: v for k, v in self._pending.items() if v[1] > now}
        if pending := self._pending.pop(conversation_id, None):
            if E.is_yes(text):
                return await self._run(pending[0], context)
            if E.norm(text) in ("no", "nope", "cancel", "don t", "dont", "stop"):
                return "OK, I've left it."

        ents, areas = snapshot(self.hass)
        here = None
        if device_id and (dev := dr.async_get(self.hass).async_get(device_id)):
            here = dev.area_id  # the satellite's room
        cmd = E.parse(text, ents, areas, here)
        if cmd is None:
            return None
        if cmd.action == "query":
            return _cap(E.describe_query(cmd))
        if cmd.action == "list":
            return _cap(E.describe_list(cmd))
        if cmd.confirm:
            self._pending[conversation_id] = (cmd, now + CONFIRM_SECONDS)
            return E.describe_confirm(cmd)
        return await self._run(cmd, context)

    async def _run(self, cmd: E.Command, context: Context) -> str:
        try:
            for domain, service, data, entity_ids in E.service_calls(cmd):
                await self.hass.services.async_call(
                    domain, service, data, target={"entity_id": entity_ids}, blocking=True, context=context
                )
        except HomeAssistantError as err:
            _LOGGER.warning("PyBot Assist could not %s %s: %s", cmd.action,
                            [e.entity_id for e in cmd.targets], err)
            return f"Sorry, that didn't work: {err}"
        return E.describe_done(cmd)
