"""A slice of a real home (names, aliases and areas as configured), for matcher tests."""
from custom_components.pybot_assist.entities import Area, Ent

GF = ["Ground Floor", "GF", "ground floor", "downstairs"]
FF = ["First Floor", "first floor", "upstairs"]
AREAS = [
    Area("kitchen", "Kitchen", floor_id="gf", floor_names=GF, temperature_entity_id="sensor.kitchen_temperature"),
    Area("living_room", "Living Room", floor_id="gf", floor_names=GF, temperature_entity_id="sensor.air_monitor_temperature"),
    Area("under_stairs", "Under Stairs", floor_id="gf", floor_names=GF),
    Area("bathroom", "Bathroom", floor_id="ff", floor_names=FF),
    Area("bedroom", "Bedroom", floor_id="ff", floor_names=FF, temperature_entity_id="sensor.bedroom_temperature"),
    Area("desk", "Desk", floor_id="ff", floor_names=FF),
    Area("office", "Office", floor_id="ff", floor_names=FF),
    Area("landing", "Landing", floor_id="ff", floor_names=FF),
    Area("garden", "Garden"),
]


def L(eid, name, aliases=(), area=None, state="off", **attrs):  # noqa: N802
    return Ent(eid, name, list(aliases), area, state, attrs)


ENTS = [
    L("light.back_yard_floodlight", "Floodlight", ["garden light", "back garden light"], "garden"),
    L("light.bedside", "Bedside", [], "bedroom"),
    L("light.hall_lights", "Hall lights", ["hall light"], "kitchen"),
    L("light.desk_light", "Guest bedside Desk Light", ["Desk Light"], "desk"),
    L("light.under_bed", "Under bed light", [], "bedroom"),
    L("light.living_room_lamp", "Living room lamp", [], "living_room"),
    L("light.sofa", "IKEA of Sweden TRETAKT Smart plug Sofa light", ["Sofa light"], "living_room"),
    L("light.living_room_ceiling_lights", "Living room ceiling lights",
      ["ceiling light", "living room ceiling light", "main light"], "living_room"),
    L("light.donut", "Doughnut light Donut light", ["Donut light"], "living_room"),
    L("light.living_room_lights", "Living room lights", [], None),
    L("light.table", "Table light", [], "living_room", "on", brightness=128),
    L("light.bathroom", "Bathroom light", ["bathroom lights"], "bathroom"),
    L("light.landing", "Landing light", ["upstairs landing light"], "landing", "on"),
    L("light.tv", "TV light", [], "living_room"),
    L("light.landing_gf", "Landing light GF", ["downstairs landing light", "ground floor landing light"], "landing"),
    L("light.bedside_r", "Bedside R Light", [], "bedroom"),
    L("light.bedside_l", "Bedside L", [], "bedroom"),
    L("climate.bedroom", "Bedroom", ["Bedroom"], "bedroom", "heat", temperature=18, current_temperature=17.5),
    L("climate.radiator", "Radiator Living room", ["Living room"], "living_room", "off", current_temperature=19),
    L("climate.radiator_2", "Radiator Kitchen", ["Kitchen"], "kitchen", "off", current_temperature=18),
    L("binary_sensor.front_door_motion", "Front Door Motion", [], None, "off", device_class="motion"),
    L("binary_sensor.kitchen_front_door_door", "Front Door Door", [], "kitchen", "off", device_class="door"),
    L("binary_sensor.back_door", "Living Room Back Door Door", [], "living_room", "on", device_class="door"),
    L("binary_sensor.heating_door_open", "Heating door open (debounced)", [], None, "off", device_class="opening"),
    L("sensor.bedroom_temperature", "Bedroom temperature", [], "bedroom", "18.4", unit_of_measurement="°C",
      device_class="temperature"),
    L("sensor.kitchen_temperature", "SHT40 temperature", [], "kitchen", "20.1", unit_of_measurement="°C"),
    L("switch.3d_printer", "3D Printer", [], None),
    L("input_boolean.smart_heating", "Heating (global on/off)", ["heating"], None, "on"),
    L("scene.movie", "Movie night", [], "living_room"),
    L("person.alex", "Alex", [], None, "not_home"),
    L("lock.front", "Front door lock", [], "kitchen", "locked"),
    L("media_player.bravia", "Sony TV Living room TV", ["Living room TV"], "living_room", "playing"),
    L("media_player.bravia_old", "Sony TV", [], None, "off"),
    L("media_player.bedroom_tv", "Bedroom TV", [], "bedroom", "on"),
]
