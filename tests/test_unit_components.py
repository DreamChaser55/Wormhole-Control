from display_config import DisplayConfig
from unittest.mock import MagicMock

import pytest

from custom_unit_templates import TurretConfig
from geometry import Position, Circle
from unit_components.movement import Engines, Hyperdrive
from unit_components.enums import HyperdriveType, JumpStatus, SabotageType, UnitStance, TurretType, TurretVariant
from unit_components.inhibitor import HyperspaceInhibitionFieldEmitter
from unit_components.commander import Commander
from unit_components.weapons import Turret, Weapons
from unit_components.colony import ColonyComponent
from unit_components.constructor import Constructor
from unit_components.repair import RepairComponent
from unit_components.mining import MiningComponent, MetalRefineryComponent, CrystalRefineryComponent
from unit_components.defenses import Defenses
from unit_orders.combat import AttackOrder
from unit_orders.base import Order, OrderStatus, OrderType
from constants import HullSize, MAX_UNIT_XP
from tests.support.units import ComponentPlayer, ComponentUnit


# Custom simple mocks to avoid Pygame setup during unit tests


def test_engines():
    unit = ComponentUnit()
    engines = Engines(unit, speed=100.0)
    assert engines.speed == 100.0
    assert engines.move_target is None


def test_destroyed_engines_are_inoperable_until_repaired():
    unit = ComponentUnit()
    unit.is_sabotaged = lambda sabotage_type: sabotage_type == SabotageType.ENGINES
    engines = Engines(unit, speed=100.0)

    assert engines.is_operational
    assert engines.effective_speed == 50.0

    engines.move_target = Position(100.0, 0.0)
    engines.current_hit_points = 0
    engines.on_destroyed()

    assert engines.is_destroyed
    assert not engines.is_operational
    assert engines.effective_speed == 0.0
    assert engines.move_target is None

    engines.current_hit_points = 1
    assert engines.is_operational
    assert engines.effective_speed == 50.0

def test_hyperdrive_recharge():
    unit = ComponentUnit()
    hd = Hyperdrive(unit, drive_type=HyperdriveType.BASIC, recharge_duration=3)
    
    assert hd.jump_status == JumpStatus.READY
    assert hd.recharge_time_remaining == 0
    
    hd.start_recharge()
    assert hd.jump_status == JumpStatus.CHARGING
    assert hd.recharge_time_remaining == 3
    
    hd.update_recharge()
    assert hd.recharge_time_remaining == 2
    assert hd.jump_status == JumpStatus.CHARGING
    
    hd.update_recharge()
    hd.update_recharge()
    assert hd.recharge_time_remaining == 0
    assert hd.jump_status == JumpStatus.READY

def test_inhibition_field():
    unit = ComponentUnit()
    emitter = HyperspaceInhibitionFieldEmitter(unit, radius=100.0)
    
    assert not emitter.is_active
    
    # Set up mock spatial structure for toggle validation
    mock_hex = MagicMock()
    mock_hex.boundary_circle = Circle(Position(0, 0), 500.0)
    mock_hex.dynamic_inhibition_zones = {}
    mock_hex.get_all_inhibition_zones.return_value = []
    
    mock_system = MagicMock()
    mock_system.hexes = {(0, 0): mock_hex}
    
    mock_galaxy = MagicMock()
    mock_galaxy.systems = {"Sol": mock_system}
    
    # 1. Success path
    success = emitter.toggle(mock_galaxy)
    assert success
    assert emitter.is_active
    assert unit.id in mock_hex.dynamic_inhibition_zones
    
    # 2. Toggle off
    success_off = emitter.toggle(mock_galaxy)
    assert success_off
    assert not emitter.is_active
    assert unit.id not in mock_hex.dynamic_inhibition_zones
    
    # 3. Fail: Field boundary crosses hex boundary
    unit.position = Position(450, 0) # Close to boundary of 500
    success_boundary_fail = emitter.toggle(mock_galaxy)
    assert not success_boundary_fail
    assert not emitter.is_active
    
    # 4. Fail: Overlaps with an existing zone
    unit.position = Position(0, 0)
    existing_zone = Circle(Position(50, 0), 100.0)
    mock_hex.get_all_inhibition_zones.return_value = [existing_zone]
    success_overlap_fail = emitter.toggle(mock_galaxy)
    assert not success_overlap_fail
    assert not emitter.is_active


def test_inhibitor_state_check_reports_bounded_failure_codes():
    unit = ComponentUnit()
    emitter = HyperspaceInhibitionFieldEmitter(unit, radius=100.0)
    mock_hex = MagicMock()
    mock_hex.boundary_circle = Circle(Position(0, 0), 500.0)
    mock_hex.dynamic_inhibition_zones = {}
    mock_hex.get_all_inhibition_zones.return_value = []
    galaxy = MagicMock()
    galaxy.systems = {"Sol": MagicMock(hexes={(0, 0): mock_hex})}

    assert emitter.check_state_change(True, galaxy).allowed

    unit.position = Position(450, 0)
    boundary = emitter.check_state_change(True, galaxy)
    assert not boundary.allowed
    assert boundary.code == "inhibitor_out_of_bounds"

    unit.position = Position(0, 0)
    mock_hex.get_all_inhibition_zones.return_value = [
        Circle(Position(50, 0), 100.0)
    ]
    overlap = emitter.check_state_change(True, galaxy)
    assert not overlap.allowed
    assert overlap.code == "inhibitor_overlap"

    unit.in_hex = None
    unavailable = emitter.check_state_change(True, galaxy)
    assert not unavailable.allowed
    assert unavailable.code == "inhibitor_unavailable"

    unit.in_hex = (0, 0)
    emitter.current_hit_points = 0
    destroyed = emitter.check_state_change(True, galaxy)
    assert not destroyed.allowed
    assert destroyed.code == "inhibitor_unavailable"

def test_commander():
    unit = ComponentUnit()
    commander = Commander(unit)
    
    order1 = MagicMock(spec=Order)
    order1.local_order_id = "1"
    order1.is_completed.return_value = False
    order1.status = OrderStatus.PENDING
    
    order2 = MagicMock(spec=Order)
    order2.local_order_id = "2"
    
    commander.add_order(order1)
    commander.add_order(order2)
    
    assert commander.get_active_orders_count() == 2
    assert commander.current_order == order1
    order1.execute.assert_called_once()
    
    # Cancel order 2 from queue
    cancelled = commander.cancel_order("2")
    assert cancelled
    assert commander.get_active_orders_count() == 1
    order2.cancel.assert_called_once()
    
    # Clear orders
    commander.stop_and_idle()
    assert commander.get_active_orders_count() == 0
    order1.cancel.assert_called_once()

def test_commander_stances():
    # Setup players
    player_friendly = ComponentPlayer()
    player_friendly.id = 1
    player_enemy = ComponentPlayer()
    player_enemy.id = 2

    # Setup units
    friendly = ComponentUnit()
    friendly.id = 100
    friendly.name = "Friendly Unit"
    friendly.owner = player_friendly
    friendly.in_system = "Sol"
    friendly.in_hex = (0, 0)
    friendly.position = Position(0, 0)

    enemy_in_range = ComponentUnit()
    enemy_in_range.id = 200
    enemy_in_range.name = "Enemy in Range"
    enemy_in_range.owner = player_enemy
    enemy_in_range.in_system = "Sol"
    enemy_in_range.in_hex = (0, 0)
    enemy_in_range.position = Position(10, 0) # 10 distance
    enemy_in_range.current_hit_points = 50

    enemy_in_sector = ComponentUnit()
    enemy_in_sector.id = 300
    enemy_in_sector.name = "Enemy in Sector but out of range"
    enemy_in_sector.owner = player_enemy
    enemy_in_sector.in_system = "Sol"
    enemy_in_sector.in_hex = (0, 0)
    enemy_in_sector.position = Position(500, 0) # 500 distance (out of 100 range)
    enemy_in_sector.current_hit_points = 50

    enemy_in_jump_range = ComponentUnit()
    enemy_in_jump_range.id = 400
    enemy_in_jump_range.name = "Enemy in different sector, within jump range"
    enemy_in_jump_range.owner = player_enemy
    enemy_in_jump_range.in_system = "Sol"
    enemy_in_jump_range.in_hex = (0, 1) # hex distance 1
    enemy_in_jump_range.position = Position(0, 0)
    enemy_in_jump_range.current_hit_points = 50

    enemy_far = ComponentUnit()
    enemy_far.id = 500
    enemy_far.name = "Enemy far away in system"
    enemy_far.owner = player_enemy
    enemy_far.in_system = "Sol"
    enemy_far.in_hex = (0, 5) # hex distance 5
    enemy_far.position = Position(0, 0)
    enemy_far.current_hit_points = 50

    # Add components to friendly unit
    weapons = Weapons(friendly)
    turret = Turret(
        turret_type=TurretType.MASS_DRIVER,
        damage=10,
        range=100.0,
        cooldown=2,
        parent_unit=friendly
    )
    weapons.add_turret(turret)
    friendly.add_component(weapons)

    engines = Engines(friendly, speed=100.0)
    friendly.add_component(engines)

    hyperdrive = Hyperdrive(friendly, drive_type=HyperdriveType.BASIC, jump_range=2)
    friendly.add_component(hyperdrive)

    commander = Commander(friendly)
    friendly.add_component(commander)

    friendly_scout1 = ComponentUnit()
    friendly_scout1.id = 101
    friendly_scout1.name = "Friendly Scout 1"
    friendly_scout1.owner = player_friendly
    friendly_scout1.in_system = "Sol"
    friendly_scout1.in_hex = (0, 1)

    friendly_scout2 = ComponentUnit()
    friendly_scout2.id = 102
    friendly_scout2.name = "Friendly Scout 2"
    friendly_scout2.owner = player_friendly
    friendly_scout2.in_system = "Sol"
    friendly_scout2.in_hex = (0, 5)

    # Setup mock galaxy and system structure
    mock_galaxy = MagicMock()
    friendly.in_galaxy = mock_galaxy
    friendly.game.galaxy = mock_galaxy
    mock_galaxy.get_unit_by_id.side_effect = lambda uid: {
        100: friendly,
        101: friendly_scout1,
        102: friendly_scout2,
        200: enemy_in_range,
        300: enemy_in_sector,
        400: enemy_in_jump_range,
        500: enemy_far
    }.get(uid)

    mock_system = MagicMock()
    mock_system.name = "Sol"

    # Set up hexes containing units
    hex_center = MagicMock()
    hex_center.units = [friendly, enemy_in_range, enemy_in_sector]
    hex_center.celestial_bodies = []
    hex_jump = MagicMock()
    hex_jump.units = [friendly_scout1, enemy_in_jump_range]
    hex_jump.celestial_bodies = []
    hex_far = MagicMock()
    hex_far.units = [friendly_scout2, enemy_far]
    hex_far.celestial_bodies = []

    mock_system.hexes = {
        (0, 0): hex_center,
        (0, 1): hex_jump,
        (0, 5): hex_far
    }
    from constants import SECTOR_CIRCLE_RADIUS_LOGICAL
    for sector in mock_system.hexes.values():
        sector.boundary_circle = Circle(Position(0, 0), SECTOR_CIRCLE_RADIUS_LOGICAL)
    mock_galaxy.systems = {"Sol": mock_system}

    # Test Stance: DO_NOTHING
    commander.stance = UnitStance.DO_NOTHING
    commander.update()
    assert commander.current_order is None
    assert turret.target is None

    # Test Stance: ATTACK_WEAPON_RANGE
    commander.stance = UnitStance.ATTACK_WEAPON_RANGE
    commander.update()
    assert commander.current_order is None
    assert commander.standing_order.active_attack is not None
    assert commander.standing_order.active_attack.order_type == OrderType.ATTACK
    assert turret.target == enemy_in_range

    # If the target moves out of range or dies, it should clear and find no target
    enemy_in_range.position = Position(200, 0) # out of 100 range
    commander.update()
    assert turret.target is None

    # Move target back
    enemy_in_range.position = Position(10, 0)
    commander.update()
    assert commander.standing_order.active_attack is not None
    assert commander.standing_order.active_attack.order_type == OrderType.ATTACK
    assert turret.target == enemy_in_range

    # Test Stance: ATTACK_SAME_SECTOR
    enemy_in_range.current_hit_points = 0 # dead
    commander.stance = UnitStance.ATTACK_SAME_SECTOR
    weapons.clear_target()
    commander.update()
    assert commander.standing_order.active_attack is not None
    assert commander.standing_order.active_attack.parameters["target_unit_id"] == enemy_in_sector.id

    # If enemy_in_sector leaves the sector, the order should get cancelled
    enemy_in_sector.in_hex = (0, 1)
    hex_center.units = [friendly, enemy_in_range]
    hex_jump.units = [friendly_scout1, enemy_in_jump_range, enemy_in_sector]
    commander.update()
    assert commander.current_order is None
    assert commander.standing_order.active_attack is None

    # Test Stance: ATTACK_INTRA_SYSTEM_JUMP_RANGE
    enemy_in_sector.current_hit_points = 0 # dead
    commander.stance = UnitStance.ATTACK_INTRA_SYSTEM_JUMP_RANGE
    commander.update()
    assert commander.standing_order.active_attack is not None
    assert commander.standing_order.active_attack.parameters["target_unit_id"] == enemy_in_jump_range.id

    # If the target moves too far away (e.g. to (0, 5)), the order should be cancelled
    enemy_in_jump_range.in_hex = (0, 5)
    hex_jump.units = [friendly_scout1, enemy_in_sector]
    hex_far.units = [friendly_scout2, enemy_far, enemy_in_jump_range]
    commander.update()
    assert commander.current_order is None
    assert commander.standing_order.active_attack is None

    # Test Stance: ATTACK_SAME_SYSTEM
    enemy_in_jump_range.current_hit_points = 0 # dead
    commander.stance = UnitStance.ATTACK_SAME_SYSTEM
    commander.update()
    assert commander.standing_order.active_attack is not None
    assert commander.standing_order.active_attack.parameters["target_unit_id"] == enemy_far.id

@pytest.mark.parametrize('reverse', [False, True])
def test_dreadnought_weapon_hull_cost_is_canonical(reverse):
    turrets = [
        TurretConfig('MISSILE', damage=20, range=1200, cooldown=9,
                     variant='LONG_RANGE')
        for _ in range(6)
    ] + [
        TurretConfig('MASS_DRIVER', damage=4, range=300, cooldown=1,
                     variant='ANTI_STRIKECRAFT')
        for _ in range(2)
    ]
    if reverse:
        turrets.reverse()
    # Exact equality is intentional: the built-in catalog stores this value.
    assert Weapons.calc_hull_cost(turrets) == 116.93333333333332


def test_weapon_hull_cost_without_turrets():
    assert Weapons.calc_hull_cost([]) == 0.0


def test_weapon_hull_cost_with_one_turret():
    turret = TurretConfig('MASS_DRIVER', damage=4, range=300, cooldown=1,
                          variant='ANTI_STRIKECRAFT')
    assert Weapons.calc_hull_cost([turret]) == 6.8


def test_weapons_and_turrets():
    unit = ComponentUnit()
    target = ComponentUnit()
    weapons = Weapons(unit)
    
    turret = Turret(
        turret_type=TurretType.MASS_DRIVER,
        damage=10,
        range=100.0,
        cooldown=2,
        parent_unit=unit
    )
    
    weapons.add_turret(turret)
    assert len(weapons.turrets) == 1
    
    weapons.set_target(target)
    assert turret.target == target
    
    # Set coordinates for range check
    unit.in_system = "Sol"
    unit.in_hex = (0, 0)
    unit.position = Position(0, 0)
    
    target.in_system = "Sol"
    target.in_hex = (0, 0)
    target.position = Position(50, 0) # within range of 100
    
    # Update weapons: turret should fire
    mock_galaxy = MagicMock()
    mock_galaxy.get_unit_by_id.side_effect = lambda uid: {unit.id: unit, target.id: target}.get(uid)
    unit.game.galaxy = mock_galaxy
    mock_system = MagicMock()
    mock_system.name = "Sol"
    hex_obj = MagicMock()
    hex_obj.units = [unit, target]
    hex_obj.celestial_bodies = []
    mock_system.hexes = {(0, 0): hex_obj}
    mock_galaxy.systems = {"Sol": mock_system}
    commander = Commander(unit)
    unit.add_component(commander)
    attack_order = AttackOrder(unit, {"target_unit_id": target.id})
    attack_order.status = OrderStatus.IN_PROGRESS
    commander.current_order = attack_order
    weapons.update(mock_galaxy)
    
    # Target takes damage
    assert target.current_hit_points == 90
    assert turret.current_cooldown == 2
    
    # Update cooldown
    weapons.update(mock_galaxy)
    assert turret.current_cooldown == 1
    
    # Clear target
    weapons.clear_target()
    assert turret.target is None

def test_colony_component():
    from domain.celestials import Planet
    from tests.support.units import colony_galaxy
    unit = ComponentUnit()
    colony = ColonyComponent(unit)
    
    planet = Planet((0, 0), "Sol")
    planet.name = "Terra"
    planet.owner = unit.owner
    planet.population = 80
    planet.max_population = 100
    
    # Load population
    success = colony.load_population(planet, 50)
    assert success
    assert planet.population == 30
    assert colony.population_cargo == 50
    
    # Load too much (exceeds cargo limit of 100)
    success_fail = colony.load_population(planet, 60)
    assert not success_fail
    
    # Unload population to unowned planet
    unowned_planet = Planet((0, 0), "Sol")
    colony_galaxy(unit, planet, unowned_planet)
    unowned_planet.name = "Mars"
    unowned_planet.owner = None
    unowned_planet.population = 0
    
    success_unload = colony.unload_population(unowned_planet, 30)
    assert success_unload
    assert unowned_planet.owner == unit.owner
    assert unowned_planet.population == 30
    assert colony.population_cargo == 20

def test_constructor():
    from unit_templates import register_template, unregister_template
    from constants import HullSize

    register_template("Station", {
        "name": "Station",
        "hull_size": HullSize.MEDIUM,
        "build_time": 3,
        "build_cost": 300
    })

    try:
        unit = ComponentUnit()
        constructor = Constructor(unit, hull_cost=10)
        
        bu = constructor.can_build("Station")
        assert bu is not None
        assert bu.unit_template_name == "Station"
        assert bu.time_to_build == 3
        assert bu.cost_credits == 300
        
        assert constructor.can_build("Fighter") is None
        
        # Start construction
        unit.owner.credits = 500
        galaxy = MagicMock()
        galaxy.systems = {"Sol": MagicMock(hexes={(0, 0): MagicMock()})}
        
        success = constructor.start_construction("Station", Position(10, 10), galaxy, system_name=constructor.unit.in_system, hex_coord=constructor.unit.in_hex)
        assert success
        assert unit.owner.credits == 200
        assert constructor.current_construction_target == dict(construction_hull_size="MEDIUM", turret_type_override=None, defense_type_override=None, template_name="Station", system_name="Sol", hex_coord=(0, 0), position=Position(10, 10))
        assert constructor.time_to_build == 3
        assert constructor.construction_progress == 0
        
        # Update construction
        constructor.update(galaxy)
        assert constructor.construction_progress == 1
        
        # Cancel construction
        constructor.cancel_construction()
        assert constructor.current_construction_target is None
    finally:
        unregister_template("Station")


def test_repair_component():
    # Setup repairer unit
    repairer = ComponentUnit()
    repair_comp = RepairComponent(
        repairer,
        repair_rate=15.0,
        repair_range=200.0,
        credit_cost_per_hp=1.0,
        hull_cost=10
    )
    repairer.add_component(repair_comp)

    # Setup target unit
    target = ComponentUnit()
    target.owner = repairer.owner  # Friendly
    target.in_system = repairer.in_system
    target.in_hex = repairer.in_hex
    target.position = Position(50, 0)  # within 200 range

    # Damage target
    target.take_damage(20)
    assert target.current_hit_points == 80

    # Set target
    repair_comp.set_target(target)
    assert repair_comp.target == target

    # Update: target should be repaired by 15 HP
    mock_galaxy = MagicMock()
    initial_credits = repairer.owner.credits
    repair_comp.update(mock_galaxy)

    # Target repaired: 80 -> 95. Credits deducted: 15
    assert target.current_hit_points == 95
    assert repairer.owner.credits == initial_credits - 15

    # Update again: target should be repaired to 100 max HP
    repair_comp.update(mock_galaxy)
    assert target.current_hit_points == 100
    # Repair amount was 5 (95 -> 100). Total credits deducted should be 15 + 5 = 20
    assert repairer.owner.credits == initial_credits - 20

    # Damage target component
    some_comp = Engines(target, hull_cost=5)
    some_comp.current_hit_points = 20  # damaged from 50 (max_hit_points = max(10, 50) = 50)
    target.add_component(some_comp)

    # Update: component should be repaired
    current_credits = repairer.owner.credits
    repair_comp.update(mock_galaxy)
    # Target hull is full (100). Target component should get 15 HP (20 -> 35). Credits: 15 deducted
    assert some_comp.current_hit_points == 35
    assert repairer.owner.credits == current_credits - 15

    # Test out of credits
    repairer.owner.credits = 5
    current_credits = repairer.owner.credits
    repair_comp.update(mock_galaxy)
    # Should only repair 5 HP because of credits limit
    assert some_comp.current_hit_points == 40
    assert repairer.owner.credits == 0

def test_mining_component():
    unit = ComponentUnit()
    mining = MiningComponent(unit, mining_rate=10.0, max_cargo=50.0)
    
    from domain.celestials import MetalAsteroid, AsteroidField
    asteroid = MetalAsteroid(in_hex=(0,0), in_system="Sol")
    asteroid.position = Position(10, 0) # within 200 range
    
    # Not targeting
    mock_galaxy = MagicMock()
    mining.update(mock_galaxy)
    assert mining.raw_metal_cargo == 0
    
    # Target metal asteroid
    mining.set_target(asteroid)
    mining.update(mock_galaxy)
    assert mining.raw_metal_cargo == 10.0
    assert mining.get_cargo_fullness() == 10.0 / 50.0
    
    # Out of range
    asteroid.position = Position(300, 0)
    mining.update(mock_galaxy)
    assert mining.raw_metal_cargo == 10.0
    
    # Back in range and fill cargo
    asteroid.position = Position(0, 0)
    for _ in range(5):
        mining.update(mock_galaxy)
        
    assert mining.raw_metal_cargo == 50.0
    assert mining.get_cargo_fullness() == 1.0
    
    # Verify unload
    metal, crystal = mining.unload_to_refinery()
    assert metal == 50.0
    assert crystal == 0.0
    assert mining.raw_metal_cargo == 0.0

    # Target asteroid field (non-mineable)
    asteroid_field = AsteroidField(in_hex=(0,0), in_system="Sol")
    asteroid_field.position = Position(0, 0)
    mining.set_target(asteroid_field)
    mining.update(mock_galaxy)
    assert mining.raw_metal_cargo == 0.0

    # Target comet (crystal mining)
    from domain.celestials import Comet
    comet = Comet(in_hex=(0,0), in_system="Sol")
    comet.position = Position(0, 0)
    mining.set_target(comet)
    mining.update(mock_galaxy)
    assert mining.raw_crystal_cargo == 10.0

def test_colonizable_vs_metal_asteroid():
    from domain.celestials import ColonizableAsteroid, MetalAsteroid
    from unit_components.colony import ColonyComponent

    unit = ComponentUnit()
    unit.owner = ComponentPlayer()

    col_asteroid = ColonizableAsteroid(in_hex=(0,0), in_system="Sol")
    metal_asteroid = MetalAsteroid(in_hex=(0,0), in_system="Sol")

    # Colonizable asteroid properties
    assert hasattr(col_asteroid, 'population')
    assert col_asteroid.owner is None
    assert col_asteroid.population == 0
    assert not hasattr(col_asteroid, 'metal_yield')

    # Colonization
    from tests.support.units import colony_galaxy
    colony_galaxy(unit, col_asteroid)
    colony = ColonyComponent(unit)
    colony.population_cargo = 10
    assert colony.unload_population(col_asteroid, 10) is True
    assert col_asteroid.owner == unit.owner
    assert col_asteroid.population == 10

    # Mining attempt on ColonizableAsteroid should yield nothing
    mining = MiningComponent(unit, mining_rate=10.0, max_cargo=50.0)
    mining.set_target(col_asteroid)
    mining.update(MagicMock())
    assert mining.raw_metal_cargo == 0.0

    # Metal asteroid properties
    assert hasattr(metal_asteroid, 'metal_yield')
    assert not hasattr(metal_asteroid, 'population')
    assert not hasattr(metal_asteroid, 'owner')

    # Mining attempt on MetalAsteroid should yield metal
    mining.set_target(metal_asteroid)
    mining.update(MagicMock())
    assert mining.raw_metal_cargo == 10.0

def test_refinery_components():
    unit = ComponentUnit()
    unit.owner.metal = 100
    unit.owner.crystal = 100
    
    metal_refinery = MetalRefineryComponent(unit)
    metal_refinery.accept_resources(50)
    assert unit.owner.metal == 150
    
    crystal_refinery = CrystalRefineryComponent(unit)
    crystal_refinery.accept_resources(30)
    assert unit.owner.crystal == 130


def test_ship_size_hyperdrive_restrictions_in_constructor():
    # Setup constructor
    unit = ComponentUnit()
    constructor = Constructor(unit, hull_cost=10)
    
    # We will mock the galaxy and systems
    galaxy = MagicMock()
    mock_system = MagicMock()
    galaxy.systems = {"Sol": mock_system}
    
    # Let's mock the UNIT_TEMPLATES dict in unit_components module to have custom templates
    import unit_components.constructor
    from constants import HullSize
    
    # Backup original
    original_templates = unit_components.constructor.UNIT_TEMPLATES
    try:
        unit_components.constructor.UNIT_TEMPLATES = {
            "TINY_TEST": {
                "name": "Tiny Test",
                "hull_size": HullSize.TINY,
                "has_engine": True,
                "has_hyperdrive": True,
                "hyperdrive_type": "BASIC"
            },
            "SMALL_TEST_ADVANCED": {
                "name": "Small Test",
                "hull_size": HullSize.SMALL,
                "has_engine": True,
                "has_hyperdrive": True,
                "hyperdrive_type": "ADVANCED"
            },
            "MEDIUM_TEST_ADVANCED": {
                "name": "Medium Test",
                "hull_size": HullSize.MEDIUM,
                "has_engine": True,
                "has_hyperdrive": True,
                "hyperdrive_type": "ADVANCED"
            }
        }
        
        # Test TINY_TEST template creation
        constructor.create_unit_from_template(galaxy, "TINY_TEST", unit.owner, "Sol", (0, 0), Position(0, 0))
        created_units = mock_system.add_unit.call_args_list
        assert len(created_units) == 1
        tiny_unit = created_units[0][0][0]
        # TINY ship should have a BASIC hyperdrive component
        assert tiny_unit.hyperdrive_component is not None
        assert tiny_unit.hyperdrive_component.drive_type == HyperdriveType.BASIC
        assert tiny_unit.hyperdrive_component.hull_cost == 5
        
        # Reset mock
        mock_system.add_unit.reset_mock()
        
        # Test SMALL_TEST_ADVANCED template creation
        constructor.create_unit_from_template(galaxy, "SMALL_TEST_ADVANCED", unit.owner, "Sol", (0, 0), Position(0, 0))
        created_units = mock_system.add_unit.call_args_list
        assert len(created_units) == 1
        small_unit = created_units[0][0][0]
        # SMALL ship should have an ADVANCED hyperdrive component
        assert small_unit.hyperdrive_component is not None
        assert small_unit.hyperdrive_component.drive_type == HyperdriveType.ADVANCED
        assert small_unit.hyperdrive_component.hull_cost == 10
        
        # Reset mock
        mock_system.add_unit.reset_mock()
        
        # Test MEDIUM_TEST_ADVANCED template creation
        constructor.create_unit_from_template(galaxy, "MEDIUM_TEST_ADVANCED", unit.owner, "Sol", (0, 0), Position(0, 0))
        created_units = mock_system.add_unit.call_args_list
        assert len(created_units) == 1
        medium_unit = created_units[0][0][0]
        # MEDIUM ship should have an ADVANCED hyperdrive component
        assert medium_unit.hyperdrive_component is not None
        assert medium_unit.hyperdrive_component.drive_type == HyperdriveType.ADVANCED

    finally:
        unit_components.constructor.UNIT_TEMPLATES = original_templates


def test_shipyard_refinery_options():
    # Verify Constructor component can build refinery templates
    unit = ComponentUnit()
    constructor = Constructor(unit, hull_cost=30)
    
    assert constructor.can_build("METAL_REFINERY_STATION") is not None
    assert constructor.can_build("CRYSTAL_REFINERY_STATION") is not None


def test_defenses():
    # Test Defenses component mitigation logic directly
    unit = ComponentUnit()
    defenses = Defenses(unit, armor=20, shields=50, point_defense=10)
    unit.add_component(defenses)

    # Mitigation with MASS_DRIVER
    # Armor (matching): random(0, 20) -> avg 10
    # Shields (non-matching): random(0, sqrt(50)) -> random(0, 7) -> avg 3.5
    # Point Defense (non-matching): random(0, sqrt(10)) -> random(0, 3) -> avg 1.5
    # Max mitigation = 20 + 7 + 3 = 30
    import math
    max_mit = 20.0 + math.sqrt(50.0) + math.sqrt(10.0)
    mitigations = [defenses.calculate_mitigation(100, TurretType.MASS_DRIVER) for _ in range(100)]
    assert all(0 <= m <= max_mit for m in mitigations)
    # Check that we actually rolled some values > 0
    assert any(m > 0 for m in mitigations)

    # Test that mitigation is capped below incoming damage (by MIN_DAMAGE_PASS_THROUGH)
    assert defenses.calculate_mitigation(5, TurretType.MASS_DRIVER) <= 5

    # Test take_damage integration
    unit.current_hit_points = 100.0
    # Mocking random to return max values
    import unittest.mock as mock
    with mock.patch("random.uniform", side_effect=lambda a, b: b):
        unit.take_damage(50, TurretType.MASS_DRIVER)
        # Expected mitigation: 20 + sqrt(50) + sqrt(10)
        assert unit.current_hit_points == pytest.approx(100.0 - (50.0 - max_mit))

    # Test fractional defenses
    frac_unit = ComponentUnit()
    frac_defenses = Defenses(frac_unit, armor=2.5, shields=4.5, point_defense=1.5)
    frac_unit.add_component(frac_defenses)
    assert frac_defenses.armor == 2.5
    assert frac_defenses.shields == 4.5
    assert frac_defenses.point_defense == 1.5
    with mock.patch("random.uniform", side_effect=lambda a, b: b):
        expected_frac = 2.5 + math.sqrt(4.5) + math.sqrt(1.5)
        assert frac_defenses.calculate_mitigation(50, TurretType.MASS_DRIVER) == pytest.approx(expected_frac)


def test_turret_variants():
    unit = ComponentUnit()
    target_normal = ComponentUnit()
    target_normal.hull_size = HullSize.MEDIUM
    target_strikecraft = ComponentUnit()
    target_strikecraft.hull_size = HullSize.STRIKECRAFT_WING

    # 1. Standard turret: Cannot target strikecraft
    weapons_std = Weapons(unit)
    turret_std = Turret(
        turret_type=TurretType.MASS_DRIVER,
        damage=10.0,
        range=100.0,
        cooldown=2,
        parent_unit=unit,
        variant=TurretVariant.STANDARD
    )
    weapons_std.add_turret(turret_std)
    
    # Try targeting normal target
    weapons_std.set_target(target_normal)
    assert turret_std.target == target_normal

    # Try targeting strikecraft (should be filtered out by set_target)
    weapons_std.clear_target()
    weapons_std.set_target(target_strikecraft)
    assert turret_std.target is None

    # 2. Long range turret: stores specified range and cooldown directly without hidden scaling
    turret_lr = Turret(
        turret_type=TurretType.MASS_DRIVER,
        damage=10.0,
        range=300.0,
        cooldown=6,
        parent_unit=unit,
        variant=TurretVariant.LONG_RANGE
    )
    assert turret_lr.range == 300.0
    assert turret_lr.cooldown == 6

    # 3. Anti-strikecraft turret: Can target strikecraft, damage to others reduced to 25%
    weapons_as = Weapons(unit)
    turret_as = Turret(
        turret_type=TurretType.MASS_DRIVER,
        damage=100.0,
        range=100.0,
        cooldown=2,
        parent_unit=unit,
        variant=TurretVariant.ANTI_STRIKECRAFT
    )
    weapons_as.add_turret(turret_as)

    # Can target strikecraft
    weapons_as.set_target(target_strikecraft)
    assert turret_as.target == target_strikecraft

    # Damage against strikecraft: 100% (damage is 100)
    target_strikecraft.current_hit_points = 500
    turret_as.fire()
    assert target_strikecraft.current_hit_points == 400

    # Can target normal target, but damage is 25% (damage is 100 -> 25)
    weapons_as.clear_target()
    weapons_as.set_target(target_normal)
    assert turret_as.target == target_normal

    target_normal.current_hit_points = 500
    turret_as.fire()
    # Unit gained 100 XP from the strikecraft hit (+2.5% damage): 100 * 1.025 * 0.25 = 25.625.
    assert target_normal.current_hit_points == pytest.approx(500.0 - 25.625)


def test_weapons_sidebar_data():
    # Setup unit and weapons component
    unit = ComponentUnit()
    weapons = Weapons(unit)
    unit.add_component(weapons)

    # Add standard turret
    turret1 = Turret(
        turret_type=TurretType.MASS_DRIVER,
        damage=15.0,
        range=300.0,
        cooldown=2,
        parent_unit=unit,
        variant=TurretVariant.STANDARD
    )
    weapons.add_turret(turret1)

    # Add long-range turret on cooldown, targeting Engines component of target_unit
    target_unit = ComponentUnit()
    target_unit.name = "Enemy Cruisey"
    
    turret2 = Turret(
        turret_type=TurretType.BEAM,
        damage=30.0,
        range=292.5,
        cooldown=9,
        parent_unit=unit,
        variant=TurretVariant.LONG_RANGE,
        current_cooldown=2,
        target=target_unit,
        target_component_type=Engines
    )
    weapons.add_turret(turret2)

    # Call get_sidebar_data
    mock_game = MagicMock()
    mock_game.display_config = DisplayConfig()
    mock_game.players = [unit.owner]
    mock_game.current_player_index = 0
    sidebar_data = weapons.get_sidebar_data(mock_game)

    heading, fuel, *turret_rows = sidebar_data
    assert heading['type'] == 'label'
    assert "Weapons" in heading['text']
    assert fuel['text'] == '1 AM per shot'
    t1_header, t1_stats, t1_status, spacer, t2_header, t2_stats, t2_status = turret_rows

    # Now verify turret 1 labels
    assert t1_header['type'] == 'label'
    assert "Turret 1" in t1_header['text']
    assert "Standard" in t1_header['text']
    assert "Mass Driver" in t1_header['text']

    assert "Damage: 15" in t1_stats['text']
    assert "Range: 300" in t1_stats['text']
    assert "Cooldown: 2t" in t1_stats['text']

    assert "Status: Ready" in t1_status['text']
    assert "Target: None" in t1_status['text']

    assert spacer['text'] == ''
    assert spacer['height'] == 5

    # Turret 2 labels
    assert "Turret 2" in t2_header['text']
    assert "Long Range" in t2_header['text']
    assert "Beam" in t2_header['text']

    assert "Damage: 30" in t2_stats['text']
    assert "Range: 292.5" in t2_stats['text']
    assert "Cooldown: 9t" in t2_stats['text']

    assert "Status: On Cooldown (2t)" in t2_status['text']
    assert "Target: Enemy Cruisey (Engines)" in t2_status['text']

    # Verify unicode characters and no mojibake
    assert t1_header['text'].startswith("• Turret 1")
    assert t2_header['text'].startswith("• Turret 2")
    assert all("â" not in row.get('text', '') for row in sidebar_data)

    # Verify basic sidebar data
    unit.experience_points = MAX_UNIT_XP
    ready, cooling = weapons.get_basic_sidebar_data(mock_game)
    assert ready['text'] == 'Standard Mass Driver · 18.8 damage · Range 300 · Ready'
    assert cooling['text'] == 'Long Range Beam · 37.5 damage · Range 292.5 · Cooldown (2 turns)'
    assert cooling['object_id'] == '#sidebar_status_charging_label'

    # Verify empty basic sidebar data
    empty_weapons = Weapons(unit)
    empty_basic_data = empty_weapons.get_basic_sidebar_data(mock_game)
    assert [row['text'] for row in empty_basic_data] == ['No turrets']


def test_unit_template_name_assignment():
    from unittest.mock import MagicMock
    from unit_components.constructor import Constructor
    from constants import HullSize
    from geometry import Position
    import unit_components.constructor

    # 1. Test create_unit_from_template assigns template_name
    owner_unit = ComponentUnit()
    constructor = Constructor(owner_unit, hull_cost=30)
    owner_unit.add_component(constructor)

    galaxy = MagicMock()
    mock_system = MagicMock()
    galaxy.systems = {"Sol": mock_system}

    original_templates = unit_components.constructor.UNIT_TEMPLATES
    try:
        unit_components.constructor.UNIT_TEMPLATES = {
            "TEST_TEMPLATE": {
                "name": "Test Template Friendly Name",
                "hull_size": HullSize.TINY,
                "has_engine": True,
                "has_hyperdrive": False
            },
            "FIGHTER_WING": {
                "name": "Fighter Wing",
                "hull_size": HullSize.STRIKECRAFT_WING,
                "has_engine": True,
                "wing_type": "FIGHTER"
            }
        }
        
        # Test creation via create_unit_from_template
        constructor.create_unit_from_template(galaxy, "TEST_TEMPLATE", owner_unit.owner, "Sol", (0, 0), Position(0, 0))
        created_units = mock_system.add_unit.call_args_list
        assert len(created_units) == 1
        unit = created_units[0][0][0]
        assert unit.template_name == "Test Template Friendly Name"

        # 2. Test auto-construction in StrikecraftBayComponent assigns template_name
        from unit_components.strikecraft import StrikecraftBayComponent
        carrier_unit = ComponentUnit()
        carrier_unit.game = owner_unit.game
        bay = StrikecraftBayComponent(carrier_unit, max_slots=2)
        carrier_unit.add_component(bay)
        bay.slots[0]['production_template_name'] = "FIGHTER_WING"
        
        # Call auto-construction
        bay.construction_slot_index = 0
        bay.finish_auto_construction(galaxy)
        assert len(bay.docked_units) == 1
        wing = bay.docked_units[0]
        assert wing.template_name == "Fighter Wing"

    finally:
        unit_components.constructor.UNIT_TEMPLATES = original_templates


def test_unit_template_name_in_sidebar():
    from domain.units import Unit
    from game import Game
    from unittest.mock import MagicMock
    from constants import HullSize
    from geometry import Position
    
    # Setup mock game and unit
    mock_game = MagicMock()
    mock_game.display_config = DisplayConfig()
    mock_game.galaxy = MagicMock()
    mock_game.sidebar_needs_update = True
    mock_game.selected_objects = []
    
    player = MagicMock()
    player.name = "Player 1"
    
    unit = Unit(
        owner=player,
        position=Position(0, 0),
        in_hex=(0, 0),
        in_system="Sol",
        name="My Constructor",
        hull_size=HullSize.MEDIUM,
        game=mock_game,
        template_name="Constructor"
    )
    
    mock_game.selected_objects = [unit]
    mock_game.players = [player]
    mock_game.current_player_index = 0
    mock_game.selected_component_name = None
    mock_game.gui = MagicMock()
    
    # Call update_side_bar_content (which is on Game class)
    Game.update_side_bar_content(mock_game)
    
    # Verify that the gui update was called with sidebar data containing the template label
    mock_game.gui.update_side_bar_content.assert_called_once()
    data_list = mock_game.gui.update_side_bar_content.call_args[0][0]
    
    template_labels = [d for d in data_list if d.get("type") == "label" and "Template: Constructor" in d.get("text", "")]
    assert len(template_labels) == 1


def test_commander_get_sidebar_data_stance_dropdown():
    # Setup players
    player_friendly = ComponentPlayer()
    player_friendly.id = 1
    player_enemy = ComponentPlayer()
    player_enemy.id = 2

    # Friendly unit
    friendly_unit = ComponentUnit()
    friendly_unit.id = 100
    friendly_unit.owner = player_friendly
    friendly_unit.name = "Friendly Unit"
    weapons = Weapons(friendly_unit)
    weapons.add_turret(Turret(TurretType.MASS_DRIVER, 10, 100, 1, friendly_unit))
    friendly_unit.add_component(weapons)
    friendly_unit.add_component(Engines(friendly_unit, speed=100.0))
    friendly_unit.add_component(Hyperdrive(friendly_unit, drive_type=HyperdriveType.BASIC, jump_range=2))

    # Enemy unit
    enemy_unit = ComponentUnit()
    enemy_unit.id = 200
    enemy_unit.owner = player_enemy
    enemy_unit.name = "Enemy Unit"

    # Mock game
    mock_game = MagicMock()
    mock_game.display_config = DisplayConfig()
    mock_game.players = [player_friendly, player_enemy]
    mock_game.current_player_index = 0  # player_friendly is current

    # Commander for friendly unit
    commander_friendly = Commander(friendly_unit)
    commander_friendly.stance = UnitStance.ATTACK_SAME_SECTOR

    # Commander for enemy unit
    commander_enemy = Commander(enemy_unit)
    commander_enemy.stance = UnitStance.ATTACK_WEAPON_RANGE

    # Get sidebar data for friendly unit (owned)
    friendly_data = commander_friendly.get_sidebar_data(mock_game)

    # Assert stance dropdown exists
    stance_label = next((d for d in friendly_data if d.get('type') == 'label' and d.get('text') == 'Stance:'), None)
    assert stance_label is not None

    dropdown = next((d for d in friendly_data if d.get('type') == 'drop_down_menu'), None)
    assert dropdown is not None
    assert dropdown['action_id'] == 'set_stance'
    assert dropdown['starting_option'] == UnitStance.ATTACK_SAME_SECTOR.display_name
    assert dropdown['target_data'] == friendly_unit.id
    assert dropdown['height'] == 25
    assert UnitStance.DO_NOTHING.display_name in dropdown['options_list']

    # Get sidebar data for enemy unit (unowned)
    enemy_data = commander_enemy.get_sidebar_data(mock_game)

    # Enemy standing orders are private, including the stance and its controls.
    stance_label_enemy = next((d for d in enemy_data if d.get('type') == 'label' and d.get('text') == 'Stance:'), None)
    assert stance_label_enemy is None

    dropdown_enemy = next((d for d in enemy_data if d.get('type') == 'drop_down_menu'), None)
    assert dropdown_enemy is None

    static_stance_enemy = next((d for d in enemy_data if d.get('type') == 'label' and d.get('text') == UnitStance.ATTACK_WEAPON_RANGE.display_name), None)
    assert static_stance_enemy is None


def test_allowed_stances_restriction():
    unit = ComponentUnit()
    commander = Commander(unit)
    unit.add_component(commander)
    weapons = Weapons(unit)
    weapons.add_turret(Turret(TurretType.MASS_DRIVER, 10, 100, 1, unit))
    unit.add_component(weapons)

    # 1. No engines, no hyperdrive -> only DO_NOTHING and ATTACK_WEAPON_RANGE
    allowed = commander.get_allowed_stances()
    assert UnitStance.DO_NOTHING in allowed
    assert UnitStance.ATTACK_WEAPON_RANGE in allowed
    assert UnitStance.ATTACK_SAME_SECTOR not in allowed
    assert UnitStance.ATTACK_INTRA_SYSTEM_JUMP_RANGE not in allowed
    assert UnitStance.ATTACK_SAME_SYSTEM not in allowed

    # If we set an invalid stance, it should reset to DO_NOTHING on process_stance
    commander.stance = UnitStance.ATTACK_SAME_SYSTEM
    commander.process_stance()
    assert commander.stance == UnitStance.DO_NOTHING

    # 2. Engines present, no hyperdrive -> DO_NOTHING, ATTACK_WEAPON_RANGE, and ATTACK_SAME_SECTOR
    engines = Engines(unit, speed=10.0)
    unit.add_component(engines)
    allowed = commander.get_allowed_stances()
    assert UnitStance.DO_NOTHING in allowed
    assert UnitStance.ATTACK_WEAPON_RANGE in allowed
    assert UnitStance.ATTACK_SAME_SECTOR in allowed
    assert UnitStance.ATTACK_INTRA_SYSTEM_JUMP_RANGE not in allowed
    assert UnitStance.ATTACK_SAME_SYSTEM not in allowed

    # Valid stance shouldn't reset
    commander.stance = UnitStance.ATTACK_SAME_SECTOR
    commander.process_stance()
    assert commander.stance == UnitStance.ATTACK_SAME_SECTOR

    # 3. Engines present, hyperdrive present -> all allowed
    hyperdrive = Hyperdrive(unit, drive_type=HyperdriveType.BASIC, jump_range=2)
    unit.add_component(hyperdrive)
    allowed = commander.get_allowed_stances()
    assert len(allowed) == len(UnitStance)

    commander.stance = UnitStance.ATTACK_SAME_SYSTEM
    commander.process_stance()
    assert commander.stance == UnitStance.ATTACK_SAME_SYSTEM

    # Destroyed engines remove all mobile stances, even with a hyperdrive.
    engines.current_hit_points = 0
    allowed = commander.get_allowed_stances()
    assert allowed == [UnitStance.DO_NOTHING, UnitStance.ATTACK_WEAPON_RANGE]
