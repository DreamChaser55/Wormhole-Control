"""Build specifications for the construction and wing production pickers."""

from dataclasses import dataclass

import constants as rules
from environmental_resistance import SPECS as RESISTANCES
from environmental_resistance import description as resistance_description
from planetary_balance import SIEGE_AM_COST, SIEGE_DAMAGE, SIEGE_RANGE
from resource_costs import ResourceCost
from unit_components.colony import ColonyComponent
from unit_components.intelligence import DEFAULT_INFILTRATION_RANGE

# Component names and cost keys are also used by the Unit Designer.
COMPONENT_ROWS = [
    {"key": "has_titan_component", "label": "Titan Core", "cost_key": "titan_hull_cost", "default_cost": 100.0, "is_dynamic": True},
    {"key": "has_engine",                "label": "Engines",            "cost_key": "engine_hull_cost",           "default_cost": 5.0,  "is_dynamic": True},
    {"key": "has_antimatter_storage",    "label": "Antimatter Storage", "cost_key": "antimatter_hull_cost",       "default_cost": 5.0,  "is_dynamic": True},
    {"key": "has_antimatter_harvester",  "label": "Antimatter Harvester", "cost_key": "antimatter_harvester_hull_cost", "default_cost": 15.0, "is_dynamic": False},
    {"key": "has_hyperdrive",            "label": "Hyperdrive",         "cost_key": "hyperdrive_hull_cost",       "default_cost": 5.0,  "is_dynamic": True},
    {"key": "has_weapon_bays",           "label": "Weapons",            "cost_key": "weapon_bays_hull_cost",      "default_cost": 10.0, "is_dynamic": True},
    {"key": "has_defenses",              "label": "Defenses",           "cost_key": "defenses_hull_cost",         "default_cost": 10.0, "is_dynamic": True},
    {"key": "has_constructor_component", "label": "Constructor",        "cost_key": "constructor_hull_cost",      "default_cost": 15.0, "is_dynamic": False},
    {"key": "has_repair_component",      "label": "Repair",             "cost_key": "repair_hull_cost",           "default_cost": 15.0, "is_dynamic": True},
    {"key": "has_colony_component",      "label": "Colony",             "cost_key": "colony_hull_cost",           "default_cost": 10.0, "is_dynamic": False},
    {"key": "has_civilian_habitat_component", "label": "Civilian Habitat", "cost_key": "civilian_habitat_hull_cost", "default_cost": 15.0, "is_dynamic": False},
    {"key": "has_orbital_defense_component", "label": "Orbital Defense", "cost_key": "orbital_defense_hull_cost", "default_cost": 20.0, "is_dynamic": False},
    {"key": "has_trade_component",            "label": "Trade Module",     "cost_key": "trade_hull_cost",            "default_cost": 10.0, "is_dynamic": False},
    {"key": "has_mining_component",      "label": "Mining",             "cost_key": "mining_hull_cost",           "default_cost": 10.0, "is_dynamic": True},
    {"key": "has_metal_refinery_component", "label": "Metal Refinery",  "cost_key": "metal_refinery_hull_cost",   "default_cost": 20.0, "is_dynamic": False},
    {"key": "has_crystal_refinery_component", "label": "Crystal Refinery", "cost_key": "crystal_refinery_hull_cost", "default_cost": 20.0, "is_dynamic": False},
    {"key": "has_hangar",                "label": "Hangar",             "cost_key": "hangar_hull_cost",           "default_cost": 20.0, "is_dynamic": True},
    {"key": "has_strikecraft_bay",       "label": "Strikecraft Bay",    "cost_key": "strikecraft_bay_hull_cost",  "default_cost": 15.0, "is_dynamic": True},
    {"key": "has_inhibitor",             "label": "Inhibitor Field",    "cost_key": "inhibitor_hull_cost",        "default_cost": 2.0,  "is_dynamic": True},
    {"key": "has_wormhole_stabilizer_component", "label": "Wormhole Stabilizer", "cost_key": "wormhole_stabilizer_hull_cost", "default_cost": 15.0, "is_dynamic": False},
    {"key": "has_wormhole_destabilizer_component", "label": "Wormhole Destabilizer", "cost_key": "wormhole_destabilizer_hull_cost", "default_cost": 15.0, "is_dynamic": False},
    {"key": "has_ability_component",     "label": "Abilities",          "cost_key": "ability_hull_cost",          "default_cost": 10.0, "is_dynamic": True},
    {"key": "has_sensors",               "label": "Sensors",            "cost_key": "sensors_hull_cost",          "default_cost": 2.0,  "is_dynamic": True},
    {"key": "has_minelayer_component",   "label": "Minelayer",          "cost_key": "minelayer_hull_cost",        "default_cost": 15.0, "is_dynamic": False},
    {"key": "has_troop_transport_component", "label": "Troop Transport", "cost_key": "troop_transport_hull_cost", "default_cost": 20.0, "is_dynamic": True},
    {"key": "has_siege_battery_component", "label": "Siege Battery", "cost_key": "siege_battery_hull_cost", "default_cost": 20.0, "is_dynamic": False},
    {"key": "has_marines_component",     "label": "Marines",            "cost_key": "marines_hull_cost",          "default_cost": 10.0, "is_dynamic": True},
    {"key": "has_cloaking_device",       "label": "Cloaking Device",    "cost_key": "cloaking_device_hull_cost",  "template_cost_key": "cloaking_hull_cost", "default_cost": 10.0, "is_dynamic": True},
    {"key": "has_intelligence_component", "label": "Intelligence",       "cost_key": "intelligence_hull_cost",     "default_cost": 10.0, "is_dynamic": True},
]

_COMPONENTS = {row["key"]: row for row in COMPONENT_ROWS}
_SEPARATOR = " · "

DetailRows = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class TemplateDetails:
    name: str
    summary: str
    roles: tuple[str, ...]
    sections: tuple[tuple[str, DetailRows], ...]


# Map catalogue support values to player-facing labels and units. Radius, cost
# and other values shared with the AI catalogue are already derived there.
_SUPPORT_FIELDS = {
    "antimatter_harvester": (("harvest_rate", "Base harvest {:g} AM per owner turn"),),
    "repair_component": (
        ("repair_rate", "{:g} HP per owner turn"),
        ("repair_range", "Range {:g} units"),
        ("credit_cost_per_hp", "{:g} credits per HP"),
    ),
    "civilian_habitat_component": (("civilian_habitat_bonus", "+{:g} credits per owner turn when supported"),),
    "orbital_defense_component": (
        ("orbital_defense_radius", "Aura radius {:g} units"),
        ("orbital_defense_attack_bonus", "{:+g}% weapon damage"),
        ("orbital_defense_defense_bonus", "{:+g}% defense mitigation"),
    ),
    "trade_component": (("trade_revenue_multiplier", "Trade revenue ×{:g}"),),
    "mining_component": (
        ("mining_rate", "{:g} raw minerals per owner turn"),
        ("mining_range", "Range {:g} units from the surface"),
        ("max_mining_cargo", "Cargo capacity {:g} raw minerals"),
    ),
    "metal_refinery_component": (("unload_range", "Unload range {:g} units"),),
    "crystal_refinery_component": (("unload_range", "Unload range {:g} units"),),
    "hangar": (("hangar_slots", "{} Tiny vessel slots"),),
    "strikecraft_bay": (("strikecraft_bay_slots", "{} wing slots"),),
    "inhibitor": (
        ("inhibitor_radius", "Field radius {:g} units"),
        ("antimatter_cost_per_turn", "{:g} AM per owner turn while active"),
    ),
    "wormhole_stabilizer_component": (
        ("range", "Range {:g} units"),
        ("antimatter_cost_per_turn", "{:g} AM per owner turn while powered"),
    ),
    "wormhole_destabilizer_component": (
        ("range", "Range {:g} units"),
        ("antimatter_cost_per_turn", "{:g} AM per owner turn while powered"),
        ("stability_penalty", "Stability −{:g} percentage points when uncontested"),
    ),
    "troop_transport_component": (("troop_capacity", "Capacity {} troops"),),
    "marines_component": (("marines_count", "{} marines"),),
    "cloaking_device": (("antimatter_cost_per_turn", "{:g} AM per owner turn while active"),),
    "intelligence_component": (("intelligence_agents_count", "Capacity {} agents"),),
}

_SUPPORT_RULES = {
    "antimatter_harvester": (f"Range {rules.ANTIMATTER_HARVEST_RANGE:g} units from source center",),
    "constructor_component": (f"Build and refit range {rules.CONSTRUCTOR_BUILD_RANGE:g} units",),
    "colony_component": (f"Capacity {ColonyComponent.max_cargo} colonists",),
    "orbital_defense_component": ("Requires a colony support slot",),
    "wormhole_stabilizer_component": ("100% stability when uncontested", "Affects both directions"),
    "wormhole_destabilizer_component": ("Affects both directions",),
    "siege_battery_component": (
        f"Range {SIEGE_RANGE:g} units from the surface",
        f"{SIEGE_DAMAGE:g} defense damage per volley",
        f"{SIEGE_AM_COST:g} AM per volley",
    ),
    "minelayer_component": (
        "Anti-ship or anti-strikecraft mines",
        f"{rules.MINEFIELD_CREDIT_COST:g} credits and {rules.MINEFIELD_ANTIMATTER_COST:g} AM per field",
        f"{rules.MINEFIELD_DEFAULT_MINES} mines per field",
        f"{rules.MINEFIELD_DEFAULT_DAMAGE:g} damage per mine",
        f"Detonation radius {rules.MINEFIELD_DETONATION_RADIUS:g} units",
    ),
    "intelligence_component": (f"Infiltration range {DEFAULT_INFILTRATION_RANGE:g} units",),
}

_ABILITY_TARGETS = {
    "self": "Self",
    "unit": "Unit",
    "position": "Position",
    "sector": "Sector hex",
    "celestial_position": "Nebula and position inside it",
}
_SPECIAL_TARGETS = {
    "attack_run": "Visible enemy ship or station",
    "tracking_lock": "Visible enemy wing",
    "evasive_formation": "Own deployed wing",
    "emergency_recovery": "Own deployed wing",
    "guardian_link": "Friendly or allied unit",
    "tractor_tether": "Smaller ship with Engines",
}
_ROUND_CLOCKS = {"round_deadline", "owner_phase_round_deadline"}
_TARGET_CLASS_NAMES = {"ship": "ships", "station": "stations", "wing": "strikecraft wings"}


def _title(value: str) -> str:
    return value.replace("_", " ").title().replace("Anti Strikecraft", "Anti-Strikecraft")


def _count(value, singular: str, plural: str | None = None) -> str:
    unit = singular if value == 1 else (plural or f"{singular}s")
    return f"{value:g} {unit}"


def _component(data, flag: str, *facts: str) -> tuple[str, str]:
    row = _COMPONENTS[flag]
    cost_key = row.get("template_cost_key", row["cost_key"])
    return row["label"], _SEPARATOR.join((f"{data[cost_key]:g} hull", *facts))


def _capabilities(entry, data) -> list[str]:
    support = entry["support"]
    names = [
        row["label"] for row in COMPONENT_ROWS
        if row["key"].removeprefix("has_") in support
        or (row["key"] == "has_titan_component" and data["has_titan_component"])
    ]
    if entry["weapons"]:
        names.append("Weapons")
    if entry["abilities"]:
        names.append("Special Abilities")
    if names:
        return names[:2]
    if data["has_hyperdrive"]:
        names.append(f"a {entry['movement']['hyperdrive'].title()} Hyperdrive")
    if data["has_engine"]:
        names.append("Engines")
    if data["has_antimatter_storage"]:
        names.append("Antimatter Storage")
    if data["has_defenses"]:
        names.append("Defenses")
    names.append("Sensors" if data["has_sensors"] else "baseline Sensors")
    return names[:2]


def _construction_rows(entry) -> DetailRows:
    kind = entry["kind"]
    wing = kind == "wing"
    unit_type = f"{entry['wing_type'].title()} wing" if wing else kind
    rows = [
        ("Hull", _SEPARATOR.join((
            _title(entry["hull_size"]), unit_type, f"{entry['hit_points']:g} HP",
            f"{entry['hull_used']:.2f}/{entry['hull_capacity']:g} hull used",
        ))),
        ("Build price per unit", ResourceCost.from_dict(entry["resource_cost"]).describe()),
        ("Build time", _count(entry["turns"], "owner turn")),
    ]
    if not wing or entry["upkeep"]:
        rows.append(("Upkeep", f"{entry['upkeep']:g} credits per owner turn"))
    if entry["default_unit_name"] != entry["name"]:
        rows.insert(0, ("Starting name", entry["default_unit_name"]))
    if "acquisition_limit" in entry:
        rows.append(("Titan limit", f"{entry['acquisition_limit']} owned or reserved per player"))
    return tuple(rows)


def _movement_rows(entry, data) -> DetailRows:
    kind = entry["kind"]
    movement, sensors = entry["movement"], entry["sensors"]
    rows = []
    if data["has_engine"]:
        rows.append(_component(data, "has_engine", f"Base speed {movement['speed']:g} units per owner turn"))
    elif kind != "station":
        rows.append(("Engines", "Not installed"))
    if data["has_hyperdrive"]:
        rows.append(_component(data, "has_hyperdrive", movement["hyperdrive"].title(),
                               f"Jump range {_count(movement['jump_range'], 'hex', 'hexes')}"))
    elif kind == "ship":
        rows.append(("Hyperdrive", "Not installed"))
    if data["has_antimatter_storage"]:
        rows.append(_component(data, "has_antimatter_storage", f"Capacity {entry['fuel_capacity']:g} AM"))
    elif kind != "wing":
        rows.append(("Antimatter Storage", "Not installed"))

    short_range = f"Short range {sensors['short_range']:g} units"
    if data["has_sensors"]:
        coverage = [short_range]
        if kind != "wing" or sensors["long_range_hexes"]:
            coverage.append(f"Long range {_count(sensors['long_range_hexes'], 'hex', 'hexes')}")
        rows.append(_component(data, "has_sensors", *coverage))
    else:
        rows.append(("Baseline Sensors", short_range))
    return tuple(rows)


def _combat_rows(entry, data) -> DetailRows:
    weapons = entry["weapons"]
    if weapons:
        rows = [_component(data, "has_weapon_bays")]
        for index, weapon in enumerate(weapons, 1):
            name = f"{_title(weapon['type'])} ({_title(weapon['variant'])})"
            targets = ", ".join(_TARGET_CLASS_NAMES[kind] for kind in weapon["target_classes"])
            facts = (f"{weapon['damage']:g} damage", f"Range {weapon['range']:g} units",
                     f"Cooldown {_count(weapon['cooldown'], 'owner turn')}", f"Targets {targets}")
            rows.append((f"Turret {index}", _SEPARATOR.join((name, *facts))))
    elif data["has_weapon_bays"]:
        rows = [_component(data, "has_weapon_bays", "No turrets installed")]
    else:
        rows = [("Weapons", "Unarmed")]
    if data["has_defenses"]:
        values = entry["defenses"]
        defenses = (f"Armor {values['armor']:g}", f"Shields {values['shields']:g}",
                    f"Point Defense {values['point_defense']:g}")
        rows.append(_component(data, "has_defenses", *defenses))
    else:
        rows.append(("Defenses", "Not installed"))
    return tuple(rows)


def _support_rows(entry, raw, data) -> DetailRows:
    support = entry["support"]
    rows = []
    if entry.get("titan_core"):
        rows.append(_component(data, "has_titan_component", "Enables equipped Titan powers"))
    for component in COMPONENT_ROWS:
        flag = component["key"]
        name = flag.removeprefix("has_")
        if name in support:
            values = support[name].copy()
            if name in ("metal_refinery_component", "crystal_refinery_component"):
                values["unload_range"] = raw.get("unload_range", values["unload_range"])
            if name == "orbital_defense_component":
                for field in ("orbital_defense_attack_bonus", "orbital_defense_defense_bonus"):
                    values[field] *= 100
            facts = [pattern.format(values[field]) for field, pattern in _SUPPORT_FIELDS.get(name, ())]
            facts.extend(_SUPPORT_RULES.get(name, ()))
            if name == "cloaking_device":
                facts.insert(0, values["cloaking_type"].title())
                if values["cloaking_type"] == "ADVANCED":
                    facts.insert(1, f"Area radius {values['cloaking_radius']:g} units")
            if name == "intelligence_component":
                if values["has_counter_intelligence"]:
                    facts.extend((
                        "Counter-Intelligence installed",
                        f"CI Sweep range {rules.CI_SWEEP_RANGE:g} units",
                        f"{rules.CI_SWEEP_CREDIT_COST:g} credits and {rules.CI_SWEEP_ANTIMATTER_COST:g} AM per sweep",
                        f"CI Sweep cooldown {_count(rules.CI_SWEEP_COOLDOWN_TURNS, 'owner turn')}",
                    ))
                else:
                    facts.append("Counter-Intelligence not installed")
            rows.append(_component(data, flag, *facts))
    return tuple(rows)


def _ability_reach(key: str, ability) -> str:
    if key in ("deep_scan", "fleet_jump"):
        return "Anywhere in the current system"
    if key == "microjump":
        return "Any legal position in the current sector"
    if key == "carrier_supremacy":
        return "Affects the current sector"
    if ability["target_kind"] == "self":
        radius = ability.get("radius", ability["range"])
        return f"Effect radius {radius:g} units" if radius else ""
    return f"Cast range {ability['range']:g} units"


def _ability_rows(entry, data) -> DetailRows:
    equipped = entry["abilities"]
    if not equipped:
        if data["has_ability_component"]:
            return (_component(data, "has_ability_component", "No abilities equipped"),)
        return (("Equipped", "None"),)

    from tactical_abilities import ability_catalog

    catalog = ability_catalog()
    rows = [_component(data, "has_ability_component")]
    for key in equipped:
        ability = catalog[key]
        is_toggle = ability["activation_mode"] == "toggle"
        is_resistance = key in RESISTANCES
        clock = "round" if ability["clock"] in _ROUND_CLOCKS else "owner turn"
        default_target = _ABILITY_TARGETS[ability["target_kind"]]
        if ability["target_kind"] == "unit" and ability["allowed_relations"] == ["enemy"]:
            default_target = "Enemy unit"
        target = _SPECIAL_TARGETS.get(key, default_target)
        facts = [ability["activation_mode"].title(), f"Target {target}"]
        reach = _ability_reach(key, ability)
        if reach:
            facts.append(reach)

        if is_toggle:
            facts.append("Until disabled")
        elif ability.get("persistent"):
            facts.append("Persistent deployment")
        elif key == "siege_lance":
            facts.append(f"Charge time {_count(ability['duration'], clock)}")
        elif ability["duration"]:
            facts.append(f"Duration {_count(ability['duration'], clock)}")
        else:
            facts.append("Instant effect")
        cooldown = ability["cooldown"]
        if cooldown or not is_toggle:
            facts.append(f"Cooldown {_count(cooldown, clock)}" if cooldown else "No cooldown")
        if ability["cost"] or not is_toggle:
            facts.append(f"{ability['cost']:g} AM to activate")
        if ability["ongoing_antimatter"]:
            upkeep = f"{ability['ongoing_antimatter']:g} AM per owner turn"
            facts.append(f"{upkeep}, including safe space" if is_resistance else upkeep)

        required = [_COMPONENTS[flag]["label"] for flag in ability["equipment"]]
        if ability["cost"] > 0 and "Antimatter Storage" not in required:
            required.append("Antimatter Storage")
        if key in ("tracking_lock", "flak_barrage"):
            required.append("Anti-Strikecraft turret")
        description = (resistance_description(key, include_cost_and_requirements=False)
                       if is_resistance else ability["description"])
        lines = [description, _SEPARATOR.join(facts)]
        if required:
            lines.append("Requires " + ", ".join(required))
        rows.append((ability["name"], "\n".join(lines)))
    return tuple(rows)


def build_template_details(entry, raw, data) -> TemplateDetails:
    """Project one normalized template into ordered plain-text picker sections."""
    roles = raw.get("roles")
    summary = raw.get("description")
    if not isinstance(summary, str) or not summary.strip():
        hull = _title(entry["hull_size"]).lower()
        unit_type = hull if entry["kind"] == "wing" else f"{hull} {entry['kind']}"
        summary = f"A {unit_type} equipped with {' and '.join(_capabilities(entry, data))}."
    elif not roles:
        roles = _capabilities(entry, data)
    return TemplateDetails(entry["name"], summary.strip(), tuple(roles or ()), (
        ("Hull and construction", _construction_rows(entry)),
        ("Movement, fuel and sensors", _movement_rows(entry, data)),
        ("Weapons and defenses", _combat_rows(entry, data)),
        ("Support equipment", _support_rows(entry, raw, data)),
        ("Abilities", _ability_rows(entry, data)),
    ))
