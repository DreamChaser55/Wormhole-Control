"""Tests for dedicated long-range (artillery) unit designs."""
import pytest

from constants import HullSize
from geometry import Position
from unit_components.enums import HyperdriveType, TurretVariant
from unit_templates import UNIT_TEMPLATES
from unit_components.constructor import instantiate_unit_from_template
from tests.support.commands import world


def test_artillery_dreadnought_tri_weapon_composition():
    """Artillery Dreadnought must feature all 3 turret types with LONG_RANGE variant."""
    template = UNIT_TEMPLATES["ARTILLERY_DREADNOUGHT"]
    assert template["hull_size"] == HullSize.HUGE
    turrets = template.get("turrets", [])
    lr_types = {t["type"] for t in turrets if t.get("variant") == "LONG_RANGE"}
    assert "MISSILE" in lr_types, "Artillery Dreadnought must feature long-range missiles"
    assert "MASS_DRIVER" in lr_types, "Artillery Dreadnought must feature long-range mass drivers"
    assert "BEAM" in lr_types, "Artillery Dreadnought must feature long-range beams"

    # Also verify anti-strikecraft point defense
    as_turrets = [t for t in turrets if t.get("variant") == "ANTI_STRIKECRAFT"]
    assert len(as_turrets) >= 2, "Artillery Dreadnought must feature anti-strikecraft screen"


def test_railgun_cruiser_kinetic_focus():
    """Railgun Cruiser must feature long-range kinetic (MASS_DRIVER) weaponry."""
    template = UNIT_TEMPLATES["RAILGUN_CRUISER"]
    assert template["hull_size"] == HullSize.LARGE
    turrets = template.get("turrets", [])
    lr_types = {t["type"] for t in turrets if t.get("variant") == "LONG_RANGE"}
    assert lr_types == {"MASS_DRIVER"}
    assert template["roles"] == ["ranged kinetic fire support"]


def test_lance_cruiser_energy_focus():
    """Lance Cruiser must feature long-range energy (BEAM) weaponry."""
    template = UNIT_TEMPLATES["LANCE_CRUISER"]
    assert template["hull_size"] == HullSize.LARGE
    turrets = template.get("turrets", [])
    lr_types = {t["type"] for t in turrets if t.get("variant") == "LONG_RANGE"}
    assert lr_types == {"BEAM"}
    assert template["roles"] == ["ranged energy fire support"]


@pytest.mark.parametrize("key,name,main_type,main_range,screen_range,mobile", [
    ("ARTILLERY_FRIGATE", "Artillery Frigate", "MASS_DRIVER", 1200, 300, True),
    ("RANGED_MISSILE_FRIGATE", "Ranged Missile Frigate", "MISSILE", 1200, 300, True),
    ("ARTILLERY_BATTERY", "Artillery Battery", "MASS_DRIVER", 1560, 390, False),
    ("RANGED_MISSILE_BATTERY", "Ranged Missile Battery", "MISSILE", 1560, 390, False),
])
def test_medium_artillery_loadouts(key, name, main_type, main_range, screen_range, mobile):
    game, player, _, _ = world()
    unit = instantiate_unit_from_template(
        key, player, "Sol", (0, 0), Position(100, 100), game.galaxy, game
    )
    assert unit is not None and unit.name == name
    assert unit.hull_size is HullSize.MEDIUM
    if mobile:
        assert unit.engines_component is not None
        assert unit.hyperdrive_component.drive_type is HyperdriveType.ADVANCED
    else:
        assert unit.engines_component is unit.hyperdrive_component is None
        assert "stationary fire support" in UNIT_TEMPLATES[key]["roles"]
    main, screen = unit.weapons_component.turrets
    assert main.turret_type.name == main_type
    assert main.variant is TurretVariant.LONG_RANGE
    assert (main.damage, main.range, main.cooldown) == (20, main_range, 9)
    assert screen.turret_type.name == "MASS_DRIVER"
    assert screen.variant is TurretVariant.ANTI_STRIKECRAFT
    assert (screen.damage, screen.range, screen.cooldown) == (4, screen_range, 1)


@pytest.mark.parametrize("key", [
    "ARTILLERY_CRUISER", "RAILGUN_CRUISER", "LANCE_CRUISER", "ARTILLERY_DREADNOUGHT",
])
def test_instantiate_and_long_range_capabilities(key):
    game, player, _, _ = world()
    unit = instantiate_unit_from_template(
        key, player, "Sol", (0, 0), Position(100, 100), game.galaxy, game
    )
    assert unit is not None and unit.weapons_component is not None
    lr_turrets = [t for t in unit.weapons_component.turrets if t.variant is TurretVariant.LONG_RANGE]
    assert lr_turrets
    assert all((t.range, t.cooldown) == (1200, 9) for t in lr_turrets)
    if key == "ARTILLERY_CRUISER":
        assert unit.name == "Ranged Missile Cruiser"
        assert [t.turret_type.name for t in lr_turrets] == ["MISSILE", "MISSILE"]
        screen, = [t for t in unit.weapons_component.turrets if t.variant is TurretVariant.ANTI_STRIKECRAFT]
        assert (screen.turret_type.name, screen.damage, screen.range, screen.cooldown) == ("MASS_DRIVER", 4, 300, 1)
