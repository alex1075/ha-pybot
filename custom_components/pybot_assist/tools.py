"""The tools that answer before PyBot: weather, news, maps and a web lookup.

Each tool is a parse step (pure, tested) and a fetch step (aiohttp / Home Assistant).
Every reply is short and spoken-friendly: it may be read out by a voice satellite.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import html
import logging
import re
from typing import Any
from urllib.parse import quote, quote_plus
from xml.etree import ElementTree as ET

import aiohttp

_LOGGER = logging.getLogger(__name__)
TIMEOUT = aiohttp.ClientTimeout(total=8)
HEADERS = {"User-Agent": "PyBotAssist/0.1 (Home Assistant custom integration)"}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

# ======================================================================== weather

CONDITIONS = {
    "clear-night": "clear", "cloudy": "cloudy", "exceptional": "unusual weather", "fog": "foggy",
    "hail": "hail", "lightning": "thunderstorms", "lightning-rainy": "thundery rain",
    "partlycloudy": "partly cloudy", "pouring": "heavy rain", "rainy": "rain", "snowy": "snow",
    "snowy-rainy": "sleet", "sunny": "sunny", "windy": "windy", "windy-variant": "windy and cloudy",
}


def _cond(code: str | None) -> str:
    return CONDITIONS.get(code or "", (code or "unknown").replace("-", " "))


def _deg(value: Any, unit: str) -> str:
    try:
        return f"{round(float(value))}{unit}"
    except (TypeError, ValueError):
        return "?"


def _day_line(f: dict, unit: str) -> str:
    parts = [_cond(f.get("condition"))]
    hi, lo = f.get("temperature"), f.get("templow")
    if hi is not None and lo is not None:
        parts.append(f"{_deg(lo, unit)} to {_deg(hi, unit)}")
    elif hi is not None:
        parts.append(f"up to {_deg(hi, unit)}")
    if (p := f.get("precipitation_probability")) is not None and p >= 20:
        parts.append(f"{round(p)}% chance of rain")
    return ", ".join(parts)


def _local_date(f: dict, to_local) -> date | None:
    try:
        return to_local(datetime.fromisoformat(f["datetime"])).date()
    except (KeyError, TypeError, ValueError):
        return None


def describe_weather(
    when: str,
    now: datetime,
    current: dict,
    daily: list[dict],
    hourly: list[dict],
    to_local=lambda d: d,
) -> str:
    """A spoken forecast. current = {"condition", "temperature", "unit", "wind_speed", "wind_unit"}."""
    unit = current.get("unit") or "°"
    unit = "°" if unit in ("°C", "°F") else unit
    today = now.date()
    by_day = {d: f for f in daily if (d := _local_date(f, to_local))}

    if when == "now":
        line = f"It's {_cond(current.get('condition'))} and {_deg(current.get('temperature'), unit)} outside"
        if (w := current.get("wind_speed")) is not None:
            line += f", wind {round(float(w))} {current.get('wind_unit') or ''}".rstrip()
        if f := by_day.get(today):
            line += f". Today: {_day_line(f, unit)}"
        return line + "."

    if when == "tonight":
        night = [h for h in hourly if (d := _hour(h, to_local)) and d.date() == today and d.hour >= 18]
        if not night:
            night = [h for h in hourly if (d := _hour(h, to_local)) and d - now < timedelta(hours=12)]
        if night:
            low = min((h["temperature"] for h in night if h.get("temperature") is not None), default=None)
            rain = max((h.get("precipitation_probability") or 0 for h in night), default=0)
            conds = {_cond(h.get("condition")) for h in night}
            text = f"Tonight: {', '.join(sorted(conds))}"
            if low is not None:
                text += f", down to {_deg(low, unit)}"
            if rain >= 20:
                text += f", up to {round(rain)}% chance of rain"
            return text + "."
        when = "today"

    if when in ("today", "tomorrow") or when in WEEKDAYS:
        if when == "today":
            target, label = today, "Today"
        elif when == "tomorrow":
            target, label = today + timedelta(days=1), "Tomorrow"
        else:
            ahead = (WEEKDAYS.index(when) - today.weekday()) % 7
            target, label = today + timedelta(days=ahead), when.capitalize()
        if f := by_day.get(target):
            return f"{label}: {_day_line(f, unit)}."
        return f"I don't have a forecast for {label.lower()} yet."

    if when == "weekend":
        sat = today + timedelta(days=(5 - today.weekday()) % 7)
        days = [(n, by_day.get(d)) for n, d in (("Saturday", sat), ("Sunday", sat + timedelta(days=1)))]
        found = [f"{n}: {_day_line(f, unit)}" for n, f in days if f]
        return (". ".join(found) + ".") if found else "The forecast doesn't reach the weekend yet."

    if when == "week":
        found = [f"{WEEKDAYS[d.weekday()].capitalize()}: {_day_line(f, unit)}"
                 for d, f in sorted(by_day.items()) if today < d <= today + timedelta(days=5)]
        return (". ".join(found) + ".") if found else "I don't have a forecast for the week."

    return describe_weather("now", now, current, daily, hourly, to_local)


def _hour(f: dict, to_local) -> datetime | None:
    try:
        return to_local(datetime.fromisoformat(f["datetime"]))
    except (KeyError, TypeError, ValueError):
        return None


async def fetch_weather(hass, entity_id: str, when: str) -> str:
    """Ask the weather entity for its forecasts and describe them."""
    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    state = hass.states.get(entity_id)
    if state is None:
        return "I can't find the weather entity. Check PyBot Assist's options."
    current = {
        "condition": state.state,
        "temperature": state.attributes.get("temperature"),
        "unit": state.attributes.get("temperature_unit"),
        "wind_speed": state.attributes.get("wind_speed"),
        "wind_unit": state.attributes.get("wind_speed_unit"),
    }
    forecasts: dict[str, list] = {}
    for kind in ("daily", "hourly"):
        if kind == "hourly" and when not in ("tonight",):
            continue
        try:
            resp = await hass.services.async_call(
                "weather", "get_forecasts", {"entity_id": entity_id, "type": kind},
                blocking=True, return_response=True,
            )
            forecasts[kind] = (resp or {}).get(entity_id, {}).get("forecast", [])
        except Exception as err:  # noqa: BLE001 - an entity without that forecast type
            _LOGGER.debug("No %s forecast from %s: %s", kind, entity_id, err)
            forecasts[kind] = []
    return describe_weather(when, dt_util.now(), current, forecasts.get("daily", []),
                            forecasts.get("hourly", []), dt_util.as_local)


# ======================================================================== news

DEFAULT_FEED = "https://feeds.bbci.co.uk/news/rss.xml"


def google_news_feed(topic: str, lang: str = "en-GB", country: str = "GB") -> str:
    return (f"https://news.google.com/rss/search?q={quote_plus(topic)}"
            f"&hl={lang}&gl={country}&ceid={country}:{lang.split('-')[0]}")


def parse_feed(xml_text: str, limit: int = 5) -> list[str]:
    """Headline titles from RSS 2.0 or Atom, de-duplicated, source suffixes dropped."""
    if "<!DOCTYPE" in xml_text[:500] or "<!ENTITY" in xml_text:
        return []  # no entity expansion from a remote document
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    # only story titles: <item><title> (RSS) or <entry><title> (Atom), never the channel's or its logo's
    titles = []
    for el in root.iter():
        if el.tag.split("}")[-1] in ("item", "entry"):
            for child in el:
                if child.tag.split("}")[-1] == "title" and child.text:
                    titles.append(child.text)
                    break
    out: list[str] = []
    for title in titles:
        title = html.unescape(title).strip()
        title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title)  # Google News: "Headline - Source"
        if title and title not in out:
            out.append(title)
        if len(out) >= limit:
            break
    return out


async def fetch_news(session: aiohttp.ClientSession, feed: str, topic: str | None, limit: int = 5) -> str:
    url = google_news_feed(topic) if topic else (feed or DEFAULT_FEED)
    try:
        async with session.get(url, timeout=TIMEOUT, headers=HEADERS) as resp:
            resp.raise_for_status()
            titles = parse_feed(await resp.text(), limit)
    except (aiohttp.ClientError, TimeoutError) as err:
        _LOGGER.warning("News feed %s failed: %s", url, err)
        return "I couldn't reach the news feed just now."
    if not titles:
        return f"I found no news about {topic}." if topic else "The news feed came back empty."
    lead = f"Top stories on {topic}: " if topic else "Here are the headlines: "
    return lead + ". ".join(titles) + "."


# ======================================================================== maps (Google)

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
MODE_WORDS = {"DRIVE": "drive", "WALK": "walk", "BICYCLE": "cycle", "TRANSIT": "trip by public transport"}


def _waypoint(place: str | None, home: tuple[float, float]) -> dict:
    if not place or place in ("home", "here", "my house"):
        return {"location": {"latLng": {"latitude": home[0], "longitude": home[1]}}}
    return {"address": place}


def _duration(seconds: int) -> str:
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    h, m = divmod(minutes, 60)
    return f"{h} hour{'s' if h != 1 else ''}" + (f" {m} minutes" if m else "")


def _distance(metres: int, imperial: bool) -> str:
    if imperial:
        miles = metres / 1609.344
        return f"{miles:.1f} miles" if miles < 10 else f"{round(miles)} miles"
    km = metres / 1000
    return f"{km:.1f} km" if km < 10 else f"{round(km)} km"


def describe_route(data: dict, destination: str, mode: str, imperial: bool) -> str:
    routes = data.get("routes") or []
    if not routes:
        return f"I couldn't find a route to {destination}."
    r = routes[0]
    seconds = int(str(r.get("duration", "0s")).rstrip("s") or 0)
    text = f"The {MODE_WORDS.get(mode, 'trip')} to {destination.title()} takes about {_duration(seconds)}"
    if r.get("distanceMeters"):
        text += f", {_distance(r['distanceMeters'], imperial)}"
    if mode == "DRIVE" and (static := r.get("staticDuration")):
        delay = seconds - int(str(static).rstrip("s") or 0)
        if delay >= 300:
            text += f", including about {_duration(delay)} of traffic"
    return text + "."


def describe_places(data: dict, query: str, limit: int = 3) -> str:
    places = (data.get("places") or [])[:limit]
    if not places:
        return f"I couldn't find a {query} nearby."
    parts = []
    for p in places:
        name = (p.get("displayName") or {}).get("text", "?")
        addr = (p.get("shortFormattedAddress") or p.get("formattedAddress") or "").split(",")[0]
        bit = f"{name}" + (f" on {addr}" if addr else "")
        hours = p.get("currentOpeningHours") or {}
        if hours.get("openNow") is True:
            bit += ", open now"
        elif hours.get("openNow") is False:
            bit += ", closed now"
        parts.append(bit)
    return f"Nearest {query}: " + "; ".join(parts) + "."


async def fetch_directions(session, key: str, origin: str | None, destination: str, mode: str,
                           home: tuple[float, float], imperial: bool) -> str:
    if not key:
        return "Directions need a Google Maps API key in PyBot Assist's options."
    body: dict[str, Any] = {
        "origin": _waypoint(origin, home), "destination": _waypoint(destination, home),
        "travelMode": mode, "regionCode": "gb", "units": "IMPERIAL" if imperial else "METRIC",
    }
    if mode == "DRIVE":
        body["routingPreference"] = "TRAFFIC_AWARE"
    headers = {**HEADERS, "X-Goog-Api-Key": key,
               "X-Goog-FieldMask": "routes.duration,routes.staticDuration,routes.distanceMeters"}
    try:
        async with session.post(ROUTES_URL, json=body, headers=headers, timeout=TIMEOUT) as resp:
            data = await resp.json(content_type=None)
            if resp.status != 200:
                _LOGGER.warning("Routes API %s: %s", resp.status, data)
                return "Google Maps didn't give me a route for that."
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.warning("Routes API failed: %s", err)
        return "I couldn't reach Google Maps just now."
    return describe_route(data, destination, mode, imperial)


async def fetch_places(session, key: str, query: str, open_now: bool, home: tuple[float, float]) -> str:
    if not key:
        return "Finding places needs a Google Maps API key in PyBot Assist's options."
    body: dict[str, Any] = {
        "textQuery": query, "maxResultCount": 3, "rankPreference": "DISTANCE",
        "locationBias": {"circle": {"center": {"latitude": home[0], "longitude": home[1]}, "radius": 5000.0}},
    }
    if open_now:
        body["openNow"] = True
    headers = {**HEADERS, "X-Goog-Api-Key": key, "X-Goog-FieldMask":
               "places.displayName,places.shortFormattedAddress,places.formattedAddress,"
               "places.currentOpeningHours.openNow"}
    try:
        async with session.post(PLACES_URL, json=body, headers=headers, timeout=TIMEOUT) as resp:
            data = await resp.json(content_type=None)
            if resp.status != 200:
                _LOGGER.warning("Places API %s: %s", resp.status, data)
                return "Google Maps didn't find anything for that."
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.warning("Places API failed: %s", err)
        return "I couldn't reach Google Maps just now."
    return describe_places(data, query)


# ======================================================================== web lookup

def first_sentences(text: str, n: int = 2, max_chars: int = 320) -> str:
    text = re.sub(r"\s*\([^()]*\)", "", text)  # drop parentheticals: pronunciations, dates
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text)
    out = ""
    for s in sentences[:n]:
        if out and len(out) + len(s) > max_chars:
            break
        out = f"{out} {s}".strip()
    return out[:max_chars].rstrip()


def parse_ddg(data: dict) -> str | None:
    if answer := (data.get("Answer") or "").strip():
        return answer if isinstance(answer, str) else None
    if abstract := (data.get("AbstractText") or "").strip():
        return first_sentences(abstract)
    if definition := (data.get("Definition") or "").strip():
        return first_sentences(definition)
    return None


async def web_lookup(session: aiohttp.ClientSession, query: str) -> tuple[str, str] | None:
    """(answer, source) from DuckDuckGo's instant answers, then Wikipedia. Extractive only."""
    try:
        async with session.get(
            f"https://api.duckduckgo.com/?q={quote_plus(query)}&format=json&no_html=1&skip_disambig=1",
            timeout=TIMEOUT, headers=HEADERS,
        ) as resp:
            if resp.status == 200 and (text := parse_ddg(await resp.json(content_type=None))):
                return text, "DuckDuckGo"
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.debug("DuckDuckGo failed: %s", err)
    try:
        async with session.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query, "srlimit": "1",
                    "format": "json", "formatversion": "2"},
            timeout=TIMEOUT, headers=HEADERS,
        ) as resp:
            hits = (await resp.json(content_type=None)).get("query", {}).get("search", [])
        if not hits:
            return None
        title = hits[0]["title"]
        async with session.get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'), safe='')}",
            timeout=TIMEOUT, headers=HEADERS,
        ) as resp:
            summary = await resp.json(content_type=None)
        if summary.get("type") == "disambiguation" or not summary.get("extract"):
            return None
        return first_sentences(summary["extract"]), "Wikipedia"
    except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as err:
        _LOGGER.debug("Wikipedia failed: %s", err)
    return None
