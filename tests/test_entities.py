"""The entity matcher against a slice of a real home's names, aliases, areas and floors."""
import pytest

from custom_components.pybot_assist import entities as E
from tests.home_fixture import AREAS, ENTS


def run(text):
    cmd = E.parse(text, ENTS, AREAS)
    return cmd, (sorted(e.entity_id for e in cmd.targets) if cmd else None)


@pytest.mark.parametrize(("text", "action", "targets"), [
    ("turn off the living room lights", "off", ["light.living_room_lights"]),
    ("turn off the lights in the living room", "off", ["light.living_room_lights"]),
    ("turn on the lamp in the living room", "on", ["light.living_room_lamp"]),
    ("turn on the sofa light", "on", ["light.sofa"]),
    ("switch on the bedside lamp", "on", ["light.bedside"]),
    ("turn on the bedside left light", "on", ["light.bedside_l"]),
    ("turn on the downstairs landing light", "on", ["light.landing_gf"]),
    ("turn off the main light", "off", ["light.living_room_ceiling_lights"]),
    ("turn off the kitchen lights", "off", ["light.hall_lights"]),
    ("turn the lights off in the bathroom", "off", ["light.bathroom"]),
    ("turn on the garden light", "on", ["light.back_yard_floodlight"]),
    ("turn off the heating", "off", ["input_boolean.smart_heating"]),
    ("dim the table light to 30%", "brightness", ["light.table"]),
    ("set the bedroom heating to 20", "temperature", ["climate.bedroom"]),
    ("set the living room radiator to 21", "temperature", ["climate.radiator"]),
    ("make it warmer in the bedroom", "temperature", ["climate.bedroom"]),
    ("turn the donut light blue", "colour", ["light.donut"]),
    ("activate movie night", "on", ["scene.movie"]),
    ("turn on the 3d printer", "on", ["switch.3d_printer"]),
    ("is the back door open", "query", ["binary_sensor.back_door"]),
    ("is the front door open", "query", ["binary_sensor.kitchen_front_door_door"]),
    ("what's the temperature in the bedroom", "query", ["sensor.bedroom_temperature"]),
    ("where is alex", "query", ["person.alex"]),
    ("which lights are on", "list", ["light.landing", "light.table"]),
    ("are any doors open", "list", ["binary_sensor.back_door"]),
])
def test_understands(text, action, targets):
    cmd, got = run(text)
    assert cmd is not None and cmd.action == action and got == targets


def test_floor_group():
    cmd, got = run("turn off all the lights upstairs")
    assert cmd.action == "off" and cmd.floor and len(got) == 8 and all(g.startswith("light.") for g in got)
    assert E.describe_done(cmd) == "Turned off 8 lights on the First Floor."


@pytest.mark.parametrize("text", ["what's the weather tomorrow", "tell me a joke", "what is a quasar",
                                  "turn off everything", "how long to drive to Glasgow"])
def test_leaves_other_lines(text):
    assert E.parse(text, ENTS, AREAS) is None


def test_unlock_needs_confirmation():
    cmd, got = run("unlock the front door")
    assert cmd.action == "unlock" and cmd.confirm and got == ["lock.front"]
    assert E.describe_confirm(cmd) == "Say yes to confirm: shall I unlock Front door lock?"
    assert E.is_yes("Yes please") and not E.is_yes("no")


def test_replies_use_the_spoken_name():
    cmd, _ = run("turn on the sofa light")
    assert E.describe_done(cmd) == "Turned on Sofa light."
    cmd, _ = run("how warm is the kitchen")
    assert E.describe_query(cmd) == "It's 20.1°C in the Kitchen."
    cmd, _ = run("is the hall light on")
    assert E.describe_query(cmd) == "Hall lights are off."


def test_service_calls():
    cmd, _ = run("dim the table light to 30%")
    assert E.service_calls(cmd) == [("light", "turn_on", {"brightness_pct": 30.0}, ["light.table"])]
    cmd, _ = run("make it warmer in the bedroom")
    assert E.service_calls(cmd) == [("climate", "set_temperature", {"temperature": 19.0}, ["climate.bedroom"])]
    cmd, _ = run("activate movie night")
    assert E.service_calls(cmd) == [("scene", "turn_on", {}, ["scene.movie"])]


# Lines as Whisper heard them in the living room (pybot_assist_turns.jsonl, December 2026), and what was said.
@pytest.mark.parametrize(("heard", "action", "targets"), [
    ("Post the TV.", "pause", ["media_player.bravia"]),  # pause the TV
    ("Paul's Living Room TV.", "pause", ["media_player.bravia"]),  # pause living room TV
    ("Table late on.", "on", ["light.table"]),  # table light on
])
def test_misheard_commands(heard, action, targets):
    cmd, got = run(heard)
    assert cmd is not None and cmd.action == action and got == targets
    assert cmd.heard


@pytest.mark.parametrize(("text", "action", "targets"), [
    ("pause the tv", "pause", ["media_player.bravia"]),
    ("pause the living room tv", "pause", ["media_player.bravia"]),
    ("play the living room tv", "play", ["media_player.bravia"]),
    ("resume the living room tv", "play", ["media_player.bravia"]),
    ("table light on", "on", ["light.table"]),
    ("living room lamp off", "off", ["light.living_room_lamp"]),
    ("turn off the tv light", "off", ["light.tv"]),
])
def test_media_and_verbless(text, action, targets):
    cmd, got = run(text)
    assert cmd is not None and (cmd.action, got) == (action, targets)
    assert cmd.heard is None


# The television talking near the satellite: none of it may become a command.
@pytest.mark.parametrize("chatter", [
    "People do that.",
    "And have to drink from a sippy cup like a toddler because straws are bad",
    "Usually paranormal, but not always, and we try to debunk them together.",
    "I'm going to turn it off and on again",
    "The table is set",
])
def test_tv_chatter_is_not_a_command(chatter):
    assert run(chatter)[0] is None


def test_query_with_on_stays_a_query():
    cmd, got = run("is the table light on")
    assert cmd.action == "query" and got == ["light.table"]


def test_service_for_pause():
    cmd, _ = run("pause the tv")
    assert E.service_calls(cmd) == [("media_player", "media_pause", {}, ["media_player.bravia"])]


def run_in(text, here):
    cmd = E.parse(text, ENTS, AREAS, here)
    return cmd, (sorted(e.entity_id for e in cmd.targets) if cmd else None)


# The satellite's room decides when the line names none.
@pytest.mark.parametrize(("text", "here", "targets"), [
    ("pause the tv", "living_room", ["media_player.bravia"]),
    ("pause the tv", "bedroom", ["media_player.bedroom_tv"]),
    ("Post the TV.", "bedroom", ["media_player.bedroom_tv"]),
    ("turn off the lights", "bathroom", ["light.bathroom"]),
    ("turn on the bedside lamp", "living_room", ["light.bedside"]),  # a clear name beats the room
    ("pause the bedroom tv", "living_room", ["media_player.bedroom_tv"]),  # a named room beats the satellite's
    ("how warm is it", "bedroom", ["sensor.bedroom_temperature"]),
])
def test_satellite_room(text, here, targets):
    assert run_in(text, here)[1] == targets


def test_all_the_lights_is_still_the_whole_house():
    _, here = run_in("turn off all the lights", "bathroom")
    _, nowhere = run("turn off all the lights")
    assert here == nowhere and len(here) > 1
