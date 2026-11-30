"""Build specifications cover normalized designs and installed equipment."""
from copy import deepcopy
import subprocess
import sys

import pytest

from constants import DEFAULT_SENSOR_SHORT_RANGE
from custom_unit_templates import template_from_dict, template_to_dict
from resource_costs import ResourceCost
from unit_catalog import describe_template, describe_template_details
from unit_components.abilities.registry import ABILITY_DEFINITIONS
from unit_components.enums import AbilityType
from unit_template_details import COMPONENT_ROWS
from unit_templates import UNIT_TEMPLATES, load_testing_templates


CATALOGUE = UNIT_TEMPLATES | load_testing_templates()


@pytest.mark.parametrize("key", CATALOGUE)
def test_specs_cover_all_installed_equipment_and_quotes(key):
    raw = CATALOGUE[key]
    original = deepcopy(raw)
    entry = describe_template(key, raw)
    details = describe_template_details(key, raw)
    sections = {title: dict(rows) for title, rows in details.sections}
    rows = {label: value for section in sections.values() for label, value in section.items()}
    assert details.name == entry["name"]
    assert "Commander" not in rows
    assert "AM per shot" not in rows["Weapons"]
    if "description" in raw:
        assert details.summary == raw["description"]
        assert details.roles == tuple(raw["roles"])
    else:
        assert details.summary.endswith(".")
        assert details.roles == ()
    assert list(sections) == ["Hull and construction", "Movement, fuel and sensors",
                              "Weapons and defenses", "Support equipment", "Abilities"]
    assert rows["Build price per unit"] == ResourceCost.from_dict(entry["resource_cost"]).describe()
    turns = entry["turns"]
    assert rows["Build time"] == f"{turns} owner turn" + ("" if turns == 1 else "s")
    assert f"{entry['hit_points']:g} HP" in rows["Hull"]
    assert f"{entry['hull_used']:.2f}/{entry['hull_capacity']:g}" in rows["Hull"]
    assert rows.get("Starting name") == (entry["default_unit_name"]
                                         if entry["default_unit_name"] != entry["name"] else None)
    data = template_to_dict(template_from_dict(key, raw))
    if entry["kind"] == "wing":
        assert "Upkeep" not in rows and "Hyperdrive" not in rows
        sensors = rows["Sensors"] if data["has_sensors"] else rows["Baseline Sensors"]
        assert "Long range" not in sensors
    if entry["kind"] == "station":
        assert "Engines" not in rows and "Hyperdrive" not in rows

    component_labels = {component["label"] for component in COMPONENT_ROWS}
    reported_costs = {label for label, value in rows.items()
                      if label in component_labels and " hull" in value}
    assert reported_costs == {component["label"] for component in COMPONENT_ROWS if data[component["key"]]}
    for component in COMPONENT_ROWS:
        if data[component["key"]]:
            cost_key = component.get("template_cost_key", component["cost_key"])
            assert rows[component["label"]].split(" · ")[0] == f"{data[cost_key]:g} hull"
    if entry["weapons"]:
        assert rows["Weapons"] == f"{data['weapon_bays_hull_cost']:g} hull"
    if entry["abilities"]:
        assert rows["Abilities"] == f"{data['ability_hull_cost']:g} hull"
    for index, weapon in enumerate(entry["weapons"], 1):
        turret = rows[f"Turret {index}"]
        assert f"{weapon['damage']:g} damage" in turret
        assert f"Range {weapon['range']:g} units" in turret
        assert f"Cooldown {weapon['cooldown']} owner turn" in turret
    assert sum(label.startswith("Turret ") for label in rows) == len(entry["weapons"])
    assert all(ABILITY_DEFINITIONS[AbilityType(ability)].name in sections["Abilities"] for ability in entry["abilities"])
    assert {"summary", "sections"}.isdisjoint(entry)
    assert raw == original


def test_custom_fallback_and_disabled_settings():
    raw = {
        "name": "Quiet Outpost",
        "hull_size": "SMALL",
        "has_antimatter_storage": False,
        "antimatter_capacity": 1200,
        "has_intelligence_component": True,
        "intelligence_agents_count": 2,
        "has_counter_intelligence": False,
        "has_sensors": False,
        "sensor_short_range": 3000,
        "sensor_long_range_hexes": 3,
        "has_ability_component": False,
        "abilities": ["tracking_lock"],
    }
    details = describe_template_details("Quiet Outpost", raw)
    sections = {title: dict(rows) for title, rows in details.sections}
    assert details.summary == "A small station equipped with Intelligence."
    assert details.roles == ()
    assert sections["Movement, fuel and sensors"] == {
        "Antimatter Storage": "Not installed",
        "Baseline Sensors": f"Short range {DEFAULT_SENSOR_SHORT_RANGE:g} units",
    }
    assert "Capacity 2 agents" in sections["Support equipment"]["Intelligence"]
    assert "Counter-Intelligence not installed" in sections["Support equipment"]["Intelligence"]
    assert sections["Weapons and defenses"]["Weapons"] == "Unarmed"
    assert sections["Weapons and defenses"]["Defenses"] == "Not installed"
    assert sections["Abilities"] == {"Equipped": "None"}


def test_custom_support_settings_use_the_configured_values():
    raw = {
        "name": "Utility Base",
        "hull_size": "LARGE",
        "has_metal_refinery_component": True,
        "unload_range": 347.5,
        "has_repair_component": True,
        "repair_rate": 3.75,
        "repair_range": 234.5,
        "credit_cost_per_hp": 2.25,
        "has_defenses": True,
        "armor": 0.0375,
        "shields": 1.125,
    }
    details = describe_template_details("Utility Base", raw)
    sections = {title: dict(rows) for title, rows in details.sections}
    support = sections["Support equipment"]
    assert details.summary == "A large station equipped with Repair and Metal Refinery."
    assert "Unload range 347.5 units" in support["Metal Refinery"]
    assert "3.75 HP per owner turn" in support["Repair"]
    assert "Range 234.5 units" in support["Repair"]
    assert "2.25 credits per HP" in support["Repair"]
    assert "AM per HP" not in support["Repair"]
    defenses = sections["Weapons and defenses"]["Defenses"]
    assert "Armor 0.0375" in defenses and "Shields 1.125" in defenses and "Point Defense 0" in defenses


@pytest.mark.parametrize("key,label,facts", [
    ("HAZARD_ESCORT", "Hazard Shielding", ("Toggle", "Until disabled",
                                         "2 AM per owner turn, including safe space", "Requires Antimatter Storage")),
    ("STEALTH_TENDER", "Ghost Fleet", ("Persistent deployment", "Target Position", "Cast range 750 units")),
    ("TITAN_FLAGSHIP", "Fleet Jump", ("Target Position", "Anywhere in the current system",
                                     "Cooldown 30 rounds", "Requires Titan Core")),
    ("TITAN_CITADEL", "Deep Scan", ("Target Sector hex", "Anywhere in the current system",
                                   "Duration 5 rounds")),
    ("COMMAND_CRUISER", "Designate Target", ("Target Enemy unit", "Cast range 450 units")),
    ("MINESWEEPER", "Mine-Clearing Sweep", ("Requires Sensors, Minelayer", "Instant effect")),
    ("FLAK_ESCORT", "Flak Barrage", ("Effect radius 500 units", "Anti-Strikecraft turret")),
    ("RAIDER", "Drain Antimatter", ("0 AM to activate", "Cooldown 6 owner turns")),
])
def test_ability_specs_explain_targeting_and_timing(key, label, facts):
    details = describe_template_details(key, UNIT_TEMPLATES[key])
    abilities = dict(dict(details.sections)["Abilities"])
    assert all(fact in abilities[label] for fact in facts)
    assert "Requires Abilities" not in abilities[label]
    if label == "Hazard Shielding":
        assert all(default not in abilities[label] for default in ("No cooldown", "0 AM to activate", "Requires functional Abilities"))


def test_fitted_wing_storage_and_recon_sensor_range_remain_visible():
    raw = UNIT_TEMPLATES["RECON_WING"]
    details = describe_template_details("RECON_WING", raw)
    movement = dict(dict(details.sections)["Movement, fuel and sensors"])
    assert "Antimatter Storage" not in movement
    assert "Short range 1000 units" in movement["Sensors"]

    tanked = dict(raw, engine_speed=100, has_antimatter_storage=True, antimatter_capacity=40)
    assert template_from_dict("Tank-equipped wing", tanked).validate() == []
    details = describe_template_details("Tank-equipped wing", tanked)
    movement = dict(dict(details.sections)["Movement, fuel and sensors"])
    assert "Capacity 40 AM" in movement["Antimatter Storage"]


@pytest.mark.parametrize("key,section,row,kept,trimmed", [
    ("CONSTRUCTOR_MK1", "Support equipment", "Constructor", "Build and refit range 500 units", ("AM per work turn",)),
    ("ESCORT_CARRIER", "Support equipment", "Strikecraft Bay", "2 wing slots",
     ("AM per production turn", "AM per replenished HP")),
    ("COLONIZER_MK1", "Support equipment", "Colony", "Capacity 100 colonists", ("Starts empty",)),
    ("TROOP_TRANSPORT", "Support equipment", "Troop Transport", "Capacity ", ("Starts empty",)),
    ("ORBITAL_BASTION", "Support equipment", "Orbital Defense", "Requires a colony support slot", ()),
    ("WORMHOLE_STABILIZER_STATION", "Support equipment", "Wormhole Stabilizer", "5 AM per owner turn while powered", ()),
    ("TITAN_CITADEL", "Hull and construction", "Titan limit", "1 owned or reserved per player", ()),
])
def test_specs_keep_requirements_and_trim_shared_defaults(key, section, row, kept, trimmed):
    details = describe_template_details(key, UNIT_TEMPLATES[key])
    value = dict(dict(details.sections)[section])[row]
    assert kept in value
    assert all(default not in value for default in trimmed)


def test_specs_generate_in_a_fresh_process_without_pygame():
    script = """
import sys
from unit_catalog import describe_template_details
from unit_templates import UNIT_TEMPLATES
assert describe_template_details('TITAN_FLAGSHIP', UNIT_TEMPLATES['TITAN_FLAGSHIP']).sections
assert 'pygame' not in sys.modules and 'pygame_gui' not in sys.modules
"""
    subprocess.run([sys.executable, "-c", script], stdin=subprocess.DEVNULL, check=True, timeout=15)
