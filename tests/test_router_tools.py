"""Router and tool parsers: no Home Assistant, no network."""
from datetime import datetime, timezone

import pytest

from custom_components.pybot_assist import router, tools


@pytest.mark.parametrize(("text", "tool", "args"), [
    ("what's the weather tomorrow", "weather", {"when": "tomorrow"}),
    ("will it rain this weekend?", "weather", {"when": "weekend"}),
    ("do I need an umbrella today", "weather", {"when": "today"}),
    ("whats the weather like on friday", "weather", {"when": "friday"}),
    ("what's the latest news", "news", {"topic": None}),
    ("news about Ukraine", "news", {"topic": "ukraine"}),
    ("give me the football news", "news", {"topic": "football"}),
    ("how long to drive to Glasgow", "directions", {"origin": None, "destination": "glasgow", "mode": "DRIVE"}),
    ("how far is it from Leith to Musselburgh by bike", "directions",
     {"origin": "leith", "destination": "musselburgh", "mode": "BICYCLE"}),
    ("where is the nearest pharmacy", "places", {"query": "pharmacy", "open_now": False}),
    ("is there a Tesco open now nearby", "places", {"query": "tesco", "open_now": True}),
])
def test_routes(text, tool, args):
    r = router.route(text)
    assert r is not None and r.tool == tool and r.args == args


@pytest.mark.parametrize("text", [
    "weather in Paris", "what is the temperature in the living room", "turn on the kitchen lights",
    "tell me a joke", "what is a quasar",
])
def test_not_routed(text):
    assert router.route(text) is None


def test_question_and_query():
    assert router.looks_like_question("what is a quasar?")
    assert router.web_query("What is a quasar?") == "quasar"
    assert not router.looks_like_question("turn off the lights")


UTC = timezone.utc
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)  # a Saturday
DAILY = [
    {"datetime": "2026-12-05T12:00:00+00:00", "condition": "rainy", "temperature": 7.4, "templow": 2.1,
     "precipitation_probability": 80},
    {"datetime": "2026-12-06T12:00:00+00:00", "condition": "partlycloudy", "temperature": 6, "templow": 1},
    {"datetime": "2026-12-07T12:00:00+00:00", "condition": "sunny", "temperature": 5, "templow": -1},
]
CURRENT = {"condition": "cloudy", "temperature": 4.6, "unit": "°C", "wind_speed": 19.2, "wind_unit": "km/h"}


def test_weather_lines():
    assert tools.describe_weather("tomorrow", NOW, CURRENT, DAILY, []) == "Tomorrow: partly cloudy, 1° to 6°."
    assert "80% chance of rain" in tools.describe_weather("today", NOW, CURRENT, DAILY, [])
    assert tools.describe_weather("now", NOW, CURRENT, DAILY, []).startswith("It's cloudy and 5° outside")
    weekend = tools.describe_weather("weekend", NOW, CURRENT, DAILY, [])
    assert weekend.startswith("Saturday: rain") and "Sunday: partly cloudy" in weekend
    assert tools.describe_weather("monday", NOW, CURRENT, DAILY, []) == "Monday: sunny, -1° to 5°."
    assert "don't have a forecast" in tools.describe_weather("thursday", NOW, CURRENT, DAILY, [])


def test_feed_parsing():
    rss = """<?xml version="1.0"?><rss><channel><title>BBC News</title><image><title>BBC News</title></image>
      <item><title>Storm hits Scotland - BBC</title></item>
      <item><title><![CDATA[Edinburgh &amp; Leith tram news]]></title></item>
      <item><title>Storm hits Scotland - BBC</title></item></channel></rss>"""
    assert tools.parse_feed(rss) == ["Storm hits Scotland", "Edinburgh & Leith tram news"]
    assert tools.parse_feed('<!DOCTYPE x [<!ENTITY a "b">]><rss/>') == []
    assert tools.parse_feed("not xml") == []


def test_routes_and_places():
    data = {"routes": [{"duration": "4210s", "staticDuration": "3600s", "distanceMeters": 76543}]}
    assert tools.describe_route(data, "glasgow", "DRIVE", False) == (
        "The drive to Glasgow takes about 1 hour 10 minutes, 77 km, including about 10 minutes of traffic.")
    assert "8.9 miles" in tools.describe_route({"routes": [{"duration": "900s", "distanceMeters": 14300}]},
                                              "leith", "BICYCLE", True)
    places = {"places": [{"displayName": {"text": "Boots"}, "shortFormattedAddress": "Princes St, Edinburgh",
                          "currentOpeningHours": {"openNow": True}}]}
    assert tools.describe_places(places, "pharmacy") == "Nearest pharmacy: Boots on Princes St, open now."
    assert tools.describe_places({}, "pharmacy") == "I couldn't find a pharmacy nearby."


def test_web_parsing():
    assert tools.parse_ddg({"AbstractText": "A quasar (QUAY-zar) is an extremely luminous active galactic "
                            "nucleus. It is powered by a black hole. Third sentence here."}) == (
        "A quasar is an extremely luminous active galactic nucleus. It is powered by a black hole.")
    assert tools.parse_ddg({"Answer": "42"}) == "42"
    assert tools.parse_ddg({}) is None


def test_definition():
    assert router.is_definition("What is fluorescence lifetime imaging?")
    assert router.is_definition("who was Ada Lovelace")
    assert not router.is_definition("how do I cook rice")
