"""Reads a line and decides which tool, if any, answers it before PyBot does.

Pure Python with no Home Assistant imports, so it can be tested on its own.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass
class Route:
    """A tool and what it was asked."""

    tool: str  # weather | news | directions | places | web
    args: dict = field(default_factory=dict)


def _clean(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[?!.]+$", "", text)
    return re.sub(r"\s+", " ", text)


# ---------------------------------------------------------------- weather

_WEATHER = re.compile(
    r"\b(weather|forecast|temperature|rain(ing|y)?|snow(ing|y)?|sunny|windy|umbrella|coat|"
    r"how (hot|cold|warm)|degrees)\b"
)


def _when(text: str) -> str:
    """today | tonight | tomorrow | weekend | week | a weekday name | now."""
    if "tonight" in text:
        return "tonight"
    if "tomorrow" in text:
        return "tomorrow"
    if "weekend" in text:
        return "weekend"
    if re.search(r"\b(this|next|the) week\b|\bweek ahead\b|\bnext few days\b", text):
        return "week"
    for day in WEEKDAYS:
        if day in text:
            return day
    if re.search(r"\btoday\b|\blater\b|\bthis (afternoon|evening|morning)\b", text):
        return "today"
    return "now"


def match_weather(text: str) -> Route | None:
    t = _clean(text)
    if not _WEATHER.search(t):
        return None
    if re.search(r"\b(in the|inside|indoors|room|house|flat|fridge|freezer|oven)\b", t):
        return None  # a sensor in the home, not the forecast
    # "weather in Paris": a place we have no entity for goes to the web/PyBot instead
    place = re.search(r"\b(?:in|at|for) ([a-z][a-z \-']{2,})$", t)
    if place and place.group(1).split()[0] not in ("the", "today", "tomorrow", "this", "next") \
            and not any(w in place.group(1) for w in ("weekend", "week", "morning", "afternoon", "evening")):
        return None
    return Route("weather", {"when": _when(t)})


# ---------------------------------------------------------------- news

_NEWS = re.compile(r"\b(news|headlines?)\b")
_NEWS_TOPIC = re.compile(r"\b(?:news|headlines?)\b.*?\b(?:about|on|for|from|regarding)\s+(.+)$")
_TOPIC_FIRST = re.compile(r"^(?:what(?:'s| is) the )?(?:latest )?(.+?) news$")


def match_news(text: str) -> Route | None:
    t = _clean(text)
    if not _NEWS.search(t):
        return None
    topic = None
    if m := _NEWS_TOPIC.search(t):
        topic = m.group(1)
    elif (m := _TOPIC_FIRST.search(t)) and m.group(1) not in ("the", "today's", "todays", "latest", "any"):
        topic = re.sub(r"^(?:give me|tell me|read me|read|any|the|latest|today'?s)\s+", "", m.group(1))
    if topic:
        topic = re.sub(r"\b(today|please|right now|this morning)\b", "", topic)
        topic = re.sub(r"^\s*(the|latest)\s+", "", topic).strip(" ,")
    return Route("news", {"topic": topic or None})


# ---------------------------------------------------------------- maps

_MODES = {
    "walk": "WALK", "walking": "WALK", "on foot": "WALK",
    "cycle": "BICYCLE", "cycling": "BICYCLE", "bike": "BICYCLE", "by bike": "BICYCLE",
    "bus": "TRANSIT", "train": "TRANSIT", "public transport": "TRANSIT", "transit": "TRANSIT",
    "drive": "DRIVE", "driving": "DRIVE", "car": "DRIVE",
}

_TRAVEL = re.compile(
    r"\b(?:how (?:long|far)|travel time|journey time|commute|directions|eta)\b.*?\bto\s+(.+)$"
)
_FROM = re.compile(r"\bfrom\s+(.+?)\s+to\s+(.+)$")
_PLACES = re.compile(
    r"\b(?:nearest|closest|near me|nearby|close by|around here)\b|"
    r"\bwhere(?:'s| is| can i (?:find|get))\b.*\b(?:a|an|the nearest|the closest)\b"
)


def _mode(text: str) -> tuple[str, str]:
    for word, mode in sorted(_MODES.items(), key=lambda kv: -len(kv[0])):
        pattern = rf"\b(?:by |on |if i |to )?{re.escape(word)}\b"
        if re.search(pattern, text):
            return mode, re.sub(pattern, "", text).strip()
    return "DRIVE", text


def _strip_tail(place: str) -> str:
    place = re.sub(r"\b(from here|from home|right now|now|today|please|it|take)\b", "", place)
    return re.sub(r"\s+", " ", place).strip(" ,")


def match_maps(text: str) -> Route | None:
    t = _clean(text)
    mode, t2 = _mode(t)
    if (m := _FROM.search(t2)) and re.search(r"\b(how (long|far)|directions|travel|journey|distance)\b", t2):
        return Route("directions", {"origin": _strip_tail(m.group(1)), "destination": _strip_tail(m.group(2)),
                                    "mode": mode})
    if m := _TRAVEL.search(t2):
        dest = _strip_tail(m.group(1))
        if dest:
            return Route("directions", {"origin": None, "destination": dest, "mode": mode})
    if _PLACES.search(t):
        what = re.sub(
            r"^(?:where(?:'s| is| can i (?:find|get))|find(?: me)?|is there|what'?s|show me)\s+", "", t
        )
        what = re.sub(r"\b(the nearest|the closest|nearest|closest|a|an|near me|nearby|close by|"
                      r"around here|to me|to here|open now|open)\b", "", what)
        what = re.sub(r"\s+", " ", what).strip(" ,")
        if what:
            return Route("places", {"query": what, "open_now": "open" in t})
    return None


# ---------------------------------------------------------------- web

_QUESTION = re.compile(
    r"^(whats|whos|wheres|hows|who|what|when|where|which|why|how|is|are|was|were|will|would|should|does|do|did|can|could|"
    r"tell me|define|explain)\b"
)
_LEAD = re.compile(
    r"^(?:(?:can|could) you )?(?:please )?(?:tell me |do you know |explain |define |look up |search for |google )?"
    r"(?:about )?(?:who|what|when|where|which)?(?:'s| is| are| was| were| did| does| do)?\s*"
    r"(?:a |an |the )?"
)


def looks_like_question(text: str) -> bool:
    t = _clean(text)
    return text.strip().endswith("?") or bool(_QUESTION.search(t))


_DEFINITION = re.compile(r"^(?:what|who)(?:'s| is| are| was| were)\s|^(?:define|explain)\s|^tell me about\s")


def is_definition(text: str) -> bool:
    """'what is X' / 'who was Y': PyBot's keyword tables are most often confidently wrong here."""
    return bool(_DEFINITION.search(_clean(text)))


def web_query(text: str) -> str:
    """The searchable part of a question: 'what is a quasar?' -> 'quasar'."""
    t = _clean(text)
    q = _LEAD.sub("", t, count=1).strip()
    return q or t


def route(text: str, maps_enabled: bool = True) -> Route | None:
    """The tool that should answer this line, or None to hand it to PyBot."""
    if r := match_news(text):
        return r
    if maps_enabled and (r := match_maps(text)):
        return r
    if r := match_weather(text):
        return r
    return None
