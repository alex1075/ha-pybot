"""Config flow and conversation agent inside a test Home Assistant."""
import re

from homeassistant import config_entries
from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pybot_assist.const import (
    CONF_NEWS_FEED, CONF_TOKEN, CONF_URL, CONF_WEB_LOOKUP, DOMAIN,
)

URL = "http://pybot.test:8765"
FEED = "http://feed.test/rss.xml"


def mock_server(aioclient_mock, reply="Hi there!", module="chat", fallback=False):
    aioclient_mock.get(f"{URL}/health", json={"ok": True, "modules": 110})
    aioclient_mock.post(f"{URL}/turn", json={"reply": reply, "module": module, "priority": 0,
                                             "fallback": fallback, "ms": 5})


async def test_config_flow(hass: HomeAssistant, aioclient_mock):
    mock_server(aioclient_mock)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL + "/", CONF_TOKEN: "t"})
    assert result["type"] == "create_entry"
    assert result["data"] == {CONF_URL: URL, CONF_TOKEN: "t"}
    turns = [c for c in aioclient_mock.mock_calls if c[1].path == "/turn"]
    assert turns[0][3] == {"Authorization": "Bearer t"}


async def test_config_flow_cannot_connect(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(f"{URL}/health", status=500)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: URL})
    assert result["errors"] == {"base": "cannot_connect"}


async def _setup(hass, options):
    entry = MockConfigEntry(domain=DOMAIN, title="PyBot Assist", data={CONF_URL: URL, CONF_TOKEN: ""}, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _ask(hass, entry, text):
    agent_id = "conversation.pybot_assist"
    assert hass.states.get(agent_id) is not None
    result = await conversation.async_converse(hass, text, None, Context(), agent_id=agent_id)
    return result.response.speech["plain"]["speech"]


async def test_pybot_reply(hass: HomeAssistant, aioclient_mock):
    mock_server(aioclient_mock, reply="I only know 25 letters of the alphabet.")
    entry = await _setup(hass, {CONF_WEB_LOOKUP: False})
    assert await _ask(hass, entry, "tell me a joke") == "I only know 25 letters of the alphabet."


async def test_web_fallback(hass: HomeAssistant, aioclient_mock):
    mock_server(aioclient_mock, reply="That's beyond me.", module="greeting", fallback=True)
    aioclient_mock.get(re.compile(r"https://api\.duckduckgo\.com/.*"),
                       json={"AbstractText": "A pulsar is a rotating neutron star. It emits beams."})
    entry = await _setup(hass, {CONF_WEB_LOOKUP: True})
    assert await _ask(hass, entry, "how do pulsars spin so fast?") == (
        "A pulsar is a rotating neutron star. It emits beams. (from DuckDuckGo)")


async def test_definition_goes_to_web_first(hass: HomeAssistant, aioclient_mock):
    mock_server(aioclient_mock, reply="A Lifetime ISA pays 25%...", module="answers")
    aioclient_mock.get(re.compile(r"https://api\.duckduckgo\.com/.*"),
                       json={"AbstractText": "FLIM is an imaging technique based on fluorescence decay."})
    entry = await _setup(hass, {CONF_WEB_LOOKUP: True})
    reply = await _ask(hass, entry, "what is fluorescence lifetime imaging")
    assert reply.startswith("FLIM is an imaging technique")
    assert not any(c[1].path == "/turn" for c in aioclient_mock.mock_calls)


async def test_news_tool(hass: HomeAssistant, aioclient_mock):
    mock_server(aioclient_mock)
    aioclient_mock.get(FEED, text="<rss><channel><title>T</title><item><title>Snow in Edinburgh</title>"
                                  "</item></channel></rss>")
    entry = await _setup(hass, {CONF_NEWS_FEED: FEED, CONF_WEB_LOOKUP: False})
    assert await _ask(hass, entry, "what's the latest news") == "Here are the headlines: Snow in Edinburgh."


async def test_server_down(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(f"{URL}/health", json={"ok": True})
    aioclient_mock.post(f"{URL}/turn", status=502)
    entry = await _setup(hass, {CONF_WEB_LOOKUP: False})
    assert "isn't answering" in await _ask(hass, entry, "hello")


async def test_weather_tool_with_demo_entity(hass: HomeAssistant, aioclient_mock):
    from homeassistant.setup import async_setup_component

    from homeassistant.util import dt as dt_util

    tomorrow = (dt_util.now() + __import__("datetime").timedelta(days=1)).isoformat()
    later = (dt_util.now().replace(hour=20)).isoformat()
    daily = f"{{{{ [{{'datetime': '{tomorrow}', 'condition': 'rainy', 'temperature': 8, 'templow': 3}}] }}}}"
    hourly = f"{{{{ [{{'datetime': '{later}', 'condition': 'cloudy', 'temperature': 4}}] }}}}"
    assert await async_setup_component(hass, "weather", {"weather": {
        "platform": "template", "name": "Home", "condition_template": "cloudy",
        "temperature_template": "5", "humidity_template": "80",
        "forecast_daily_template": daily, "forecast_hourly_template": hourly}})
    await hass.async_block_till_done()
    entity = hass.states.async_entity_ids("weather")[0]
    mock_server(aioclient_mock)
    entry = await _setup(hass, {"weather_entity": entity, CONF_WEB_LOOKUP: False})
    assert (await _ask(hass, entry, "what's the weather tomorrow")).startswith("Tomorrow: ")
    assert "outside" in await _ask(hass, entry, "what's the weather like")
    assert (await _ask(hass, entry, "will it rain tonight")).startswith("Tonight")
