"""Catalog designs must be affordable quotes for the actual assembled equipment."""
from display_config import DisplayConfig
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from constants import HullSize
from game_ai.command_spec import CONTRACT_VERSION
from game_ai.contracts import Command
from game_ai.observation import build_observation
from geometry import Circle, Position, Vector
from player_controller import PlayerController
from tests.support.campaigns import campaign
from tests.support.commands import issue
from unit_catalog import describe_template, validate_builtin_catalog
from unit_components.constructor import instantiate_unit_from_template
from unit_templates import UNIT_TEMPLATES, load_testing_templates

ROOT = Path(__file__).resolve().parents[1]
BUILTINS = json.loads((ROOT / 'data/unit_templates.json').read_text(encoding='utf-8'))


def create(game, key, owner=0):
    return instantiate_unit_from_template(key, game.players[owner], 'Sol', (0, 0),
                                          Position(100, 100), game.galaxy, game)


def test_catalog_coverage_and_canonical_values():
    from scripts.generate_reference import component_rows
    from unit_components.enums import AbilityType
    assert len(BUILTINS) == 91
    assert validate_builtin_catalog(BUILTINS) == {}
    assert {a.value for a in AbilityType} == {a for t in BUILTINS.values() for a in t['abilities']}
    assert all(any(t[row['key']] for t in BUILTINS.values()) for row in component_rows())
    corrupt = json.loads(json.dumps(BUILTINS))
    corrupt['MISSILE_PLATFORM']['build_cost'] = 0
    corrupt['SCOUT']['category'] = 'Unknown'
    assert set(validate_builtin_catalog(corrupt)) == {'MISSILE_PLATFORM', 'SCOUT'}


def test_catalog_rejects_altered_canonical_weapon_cost():
    key = 'SIEGE_DREADNOUGHT'
    data = dict(BUILTINS[key])
    data['weapon_bays_hull_cost'] = math.nextafter(data['weapon_bays_hull_cost'], math.inf)
    issues = validate_builtin_catalog({key: data})
    assert set(issues) == {key}
    assert any(error.startswith('weapon_bays_hull_cost:') for error in issues[key])


@pytest.mark.parametrize('key', BUILTINS)
def test_runtime_equipment_matches_description(key):
    game = campaign()
    unit = create(game, key)
    entry = describe_template(key, UNIT_TEMPLATES[key])
    assert unit.commander_component is not None
    assert unit.current_hull_usage == pytest.approx(entry['hull_used'])
    assert unit.current_hull_usage <= unit.hull_capacity + 1e-8
    assert unit.max_hit_points == entry['hit_points']
    assert (unit.antimatter_component.max_capacity if unit.antimatter_component else 0) == entry['fuel_capacity']
    assert unit.sensors_component.short_range_radius == entry['sensors']['short_range']
    if unit.weapons_component:
        for turret, described in zip(unit.weapons_component.turrets, entry['weapons'], strict=True):
            assert (turret.damage, turret.range, turret.cooldown) == (described['damage'], described['range'], described['cooldown'])
            for kind, hull in [('ship', HullSize.SMALL), ('station', HullSize.LARGE), ('wing', HullSize.STRIKECRAFT_WING)]:
                assert unit.weapons_component.turret_accepts_hull(turret, hull) == (kind in described['target_classes'])
    if unit.inhibitor_component:
        assert unit.inhibitor_component.radius == entry['support']['inhibitor']['inhibitor_radius']
        assert unit.inhibitor_component.get_antimatter_cost_per_turn() == entry['support']['inhibitor']['antimatter_cost_per_turn']
    if unit.cloaking_component:
        assert unit.cloaking_component.area_radius == entry['support']['cloaking_device']['cloaking_radius']
        assert unit.cloaking_component.get_antimatter_cost_per_turn() == pytest.approx(entry['support']['cloaking_device']['antimatter_cost_per_turn'])


@pytest.mark.parametrize('key,name,standard,screen', [
    ('ASSAULT_CRUISER', 'Assault Cruiser', ['MASS_DRIVER', 'MASS_DRIVER', 'BEAM', 'MISSILE'], []),
    ('BATTLESHIP', 'Kinetic Battleship', ['MASS_DRIVER'] * 8, ['MASS_DRIVER'] * 2),
    ('COMBINED_BATTLESHIP', 'Combined Battleship',
     ['MASS_DRIVER', 'BEAM', 'MISSILE', 'MASS_DRIVER', 'BEAM', 'MISSILE', 'MASS_DRIVER', 'BEAM'],
     ['MASS_DRIVER', 'BEAM', 'MISSILE']),
])
def test_standard_combat_loadouts(key, name, standard, screen):
    unit = create(campaign(), key)
    assert unit.name == name
    assert [(t.turret_type.name, t.variant.name, t.damage, t.range, t.cooldown)
            for t in unit.weapons_component.turrets] == (
        [(kind, 'STANDARD', 20, 400, 3) for kind in standard] +
        [(kind, 'ANTI_STRIKECRAFT', 4, 300, 1) for kind in screen]
    )


def test_orbital_bastion_aura_matches_catalogue():
    game = campaign()
    bastion = create(game, 'ORBITAL_BASTION')
    aura = bastion.orbital_defense_component
    assert (aura.radius, aura.attack_bonus, aura.defense_bonus) == (750.0, 0.25, 0.25)

    entry = describe_template('ORBITAL_BASTION', UNIT_TEMPLATES['ORBITAL_BASTION'])
    assert entry['support']['orbital_defense_component'] == {
        'orbital_defense_radius': aura.radius,
        'orbital_defense_attack_bonus': aura.attack_bonus,
        'orbital_defense_defense_bonus': aura.defense_bonus,
    }


def test_revised_specialists():
    game = campaign()
    intel = create(game, 'INTELLIGENCE_SHIP')
    assert intel.current_hull_usage == 75
    assert intel.intelligence_component.agents_capacity == 2
    assert intel.intelligence_component.has_counter_intelligence
    assert intel.cloaking_component is not None


@pytest.mark.parametrize('key,radius,hull_cost,total_hull,price,turns,am_cost,ticks', [
    ('INTERDICTION_FRIGATE', 600, 12, 50, 2000, 20, 6, 33),
    ('INTERDICTION_STATION', 900, 18, 50, 2000, 20, 9, 33),
    ('INTERDICTOR', 1500, 30, 100, 4000, 30, 15, 33),
    ('INTERDICTION_FORTRESS', 2000, 40, 194.4, 7832, 39, 20, 70),
    ('TITAN_CITADEL', 1500, 30, 700.4006163584874, 41012, 113, 15, 133),
    ('SPAWN_STATION_MEDIUM', 300, 6, 26, 500, 7, 3, 66),
])
def test_inhibitor_catalog_budget_field_fuel_and_persistence(
        key, radius, hull_cost, total_hull, price, turns, am_cost, ticks):
    from save_manager import serialize_game_state, deserialize_game_state

    game = campaign()
    templates = UNIT_TEMPLATES | load_testing_templates()
    unit = instantiate_unit_from_template(key, game.players[0], 'Sol', (0, 0),
                                          Position(0, 0), game.galaxy, game, templates=templates)
    emitter = unit.inhibitor_component
    assert unit.current_hull_usage == pytest.approx(total_hull)
    assert emitter.radius == radius
    assert emitter.hull_cost == pytest.approx(hull_cost)
    assert emitter.max_hit_points == round(hull_cost * 10)
    assert templates[key]['build_cost'] == price
    assert templates[key]['build_time'] == turns
    assert emitter.get_antimatter_cost_per_turn() == pytest.approx(am_cost)
    unit.position = Position(5000 - radius + 1, 0)
    assert emitter.check_state_change(True, game.galaxy).code == 'inhibitor_out_of_bounds'
    unit.position = Position(0, 0)
    overlap = emitter.check_state_change(True, game.galaxy,
                                        existing_zones=[Circle(Position(radius, 0), 50)])
    assert overlap.code == 'inhibitor_overlap'
    assert emitter.set_active(True, game.galaxy).allowed
    fuel_before_load = unit.antimatter_component.current_amount

    restored = campaign()
    assert deserialize_game_state(restored, serialize_game_state(game))
    saved = restored.galaxy.get_unit_by_id(unit.id)
    emitter = saved.inhibitor_component
    sector = restored.galaxy.systems['Sol'].hexes[(0, 0)]
    assert emitter.is_active
    assert sector.dynamic_inhibition_zones[saved.id].radius == radius
    assert emitter.hull_cost == pytest.approx(hull_cost)
    assert emitter.max_hit_points == round(hull_cost * 10)
    fuel = saved.antimatter_component.current_amount
    assert fuel == fuel_before_load
    for _ in range(ticks):
        emitter.update()
        assert emitter.is_active
    assert saved.antimatter_component.current_amount == pytest.approx(fuel - ticks * am_cost)
    emitter.update()
    assert not emitter.is_active
    assert saved.id not in sector.dynamic_inhibition_zones


@pytest.mark.parametrize('key,speed,engine_hull,price,total_hull,weapon_range', [
    ('FIGHTER_WING', 300, 3.0, 260, 7.0, 50),
    ('BOMBER_WING', 200, 2.0, 259, 6.966666666666667, 150),
    ('INTERCEPTOR_WING', 380, 3.8, 259, 6.966666666666666, 50),
    ('LONG_RANGE_BOMBER_WING', 145, 1.45, 260, 6.997222222222222, 292.5),
    ('RECON_WING', 330, 3.3, 259, 6.966666666666667, 50),
])
def test_production_prices_progress_complete_equipment_and_persistence(key, speed, engine_hull, price, total_hull, weapon_range):
    from save_manager import serialize_game_state, deserialize_game_state
    game = campaign()
    carrier = create(game, 'FLEET_CARRIER')
    player = carrier.owner
    player.credits = 10000
    bay = carrier.strikecraft_bay_component
    selection = Command('set_wing_production', (carrier.id,), slot_index=0, template_name=key)
    assert issue(game, player, selection).accepted
    bay.update(game.galaxy)
    assert player.credits == 10000 - price
    assert not issue(game, player, selection).accepted
    bay.update(game.galaxy)
    assert bay.constructing and not bay.docked_units
    restored = campaign()
    deserialize_game_state(restored, serialize_game_state(game))
    saved = restored.galaxy.get_unit_by_id(carrier.id).strikecraft_bay_component
    assert saved.slots[0]['production_template_name'] == key and saved.construction_progress == 1
    saved.update(restored.galaxy)
    assert not saved.constructing and len(saved.docked_units) == 1
    wing = saved.docked_units[0]
    assert wing.engines_component.speed == wing.engines_component.effective_speed == speed
    assert wing.engines_component.hull_cost == pytest.approx(engine_hull)
    assert wing.weapons_component.turrets[0].range == weapon_range
    assert wing.current_hull_usage == pytest.approx(total_hull)
    assert wing.antimatter_component is None
    assert wing.current_hull_usage <= 7
    assert wing.sensors_component.short_range_radius == (1000 if key == 'RECON_WING' else 300)
    assert wing.strikecraft_wing_component.mother_carrier is saved.unit
    assert wing not in restored.galaxy.systems['Sol'].hexes[(0, 0)].units
    assert saved.deploy(wing, restored.galaxy)
    assert wing in restored.galaxy.systems['Sol'].hexes[(0, 0)].units
    observation = build_observation(restored, saved.unit.owner)
    catalog_entry = next(t for t in observation['action_catalogs']['wing_templates'] if t['template_name'] == key)
    assert catalog_entry['movement']['speed'] == speed
    unit_view = next(u for u in observation['units'] if u['id'] == wing.id)
    assert unit_view['capability_details']['engines']['speed'] == speed
    assert unit_view['capability_details']['engines']['effective_speed'] == speed


@pytest.mark.parametrize('key,speed', [('FIGHTER_WING', 300), ('BOMBER_WING', 200),
                                      ('INTERCEPTOR_WING', 380), ('LONG_RANGE_BOMBER_WING', 145),
                                      ('RECON_WING', 330)])
def test_wing_movement_uses_base_speed_and_clamps_arrival(key, speed):
    from turn_processor import TurnProcessor

    game = campaign()
    wing = create(game, key)
    wing.position = Position(0, 0)
    destination = Position(speed + 25, 0)
    assert issue(game, wing.owner, Command('move', (wing.id,), system_name='Sol',
                 hex_coord=(0, 0), position=(destination.x, destination.y))).accepted
    processor = TurnProcessor(game)
    processor._process_movement(wing.owner)
    assert wing.position == Position(speed, 0)
    processor._process_movement(wing.owner)
    assert wing.position == destination


@pytest.mark.parametrize('key,speed', [
    ('FIGHTER_WING', 300), ('BOMBER_WING', 200),
    ('FIGHTER_WING', 120), ('BOMBER_WING', 100),
])
def test_existing_wing_save_retains_installed_speed_and_hull_cost(key, speed):
    from save_manager import serialize_game_state, deserialize_game_state

    game = campaign()
    wing = create(game, key)
    wing.engines_component.speed = speed  # Current or previously installed speed.
    state = serialize_game_state(game)
    restored = campaign()
    deserialize_game_state(restored, state)
    saved_wing = restored.galaxy.get_unit_by_id(wing.id)
    assert saved_wing.engines_component.speed == saved_wing.engines_component.effective_speed == speed
    assert saved_wing.engines_component.hull_cost == wing.engines_component.hull_cost
    assert saved_wing.weapons_component.turrets[0].range == wing.weapons_component.turrets[0].range
    assert saved_wing.current_hull_usage == wing.current_hull_usage


@pytest.mark.parametrize('key,ability,boosted_speed', [
    ('BOMBER_WING', 'attack_run', 300),
    ('BOMBER_WING', 'emergency_recovery', 400),
    ('FIGHTER_WING', 'emergency_recovery', 600),
    ('INTERCEPTOR_WING', 'emergency_recovery', 760),
    ('LONG_RANGE_BOMBER_WING', 'attack_run', 217.5),
    ('LONG_RANGE_BOMBER_WING', 'emergency_recovery', 290),
    ('RECON_WING', 'emergency_recovery', 660),
])
def test_catalog_wing_speed_composes_with_carrier_bonuses(key, ability, boosted_speed):
    from constants import MAX_UNIT_XP, XP_SPEED_BONUS
    from unit_components.enums import SabotageType
    from unit_components.intelligence import Agent

    game = campaign()
    carrier = create(game, 'FLEET_CARRIER')
    wing = create(game, key)
    wing.position = Position(400, 100)
    wing.strikecraft_wing_component.mother_carrier = carrier
    carrier.strikecraft_bay_component.assign_wing(wing, carrier.strikecraft_bay_component.free_slot_indices()[0])
    carrier.strikecraft_bay_component.launched_units.append(wing)
    target = create(game, 'PATROL_CUTTER', owner=1) if ability == 'attack_run' else wing
    assert issue(game, carrier.owner, Command('use_ability', (carrier.id,), ability=ability, target_id=target.id)).accepted
    assert wing.engines_component.effective_speed == boosted_speed
    wing.experience_points = MAX_UNIT_XP
    assert wing.engines_component.effective_speed == pytest.approx(boosted_speed * (1 + XP_SPEED_BONUS))
    agent = Agent(game.players[1], carrier.id, 'UNIT', wing.id, active_sabotage=SabotageType.ENGINES)
    wing.infiltrating_agents.append(agent)
    assert wing.engines_component.effective_speed == pytest.approx(boosted_speed * (1 + XP_SPEED_BONUS) * 0.5)
    wing.engines_component.current_hit_points = 0
    assert wing.engines_component.effective_speed == 0


def test_production_gateway_rejections_are_atomic():
    game = campaign()
    carrier = create(game, 'ESCORT_CARRIER')
    bay = carrier.strikecraft_bay_component
    valid = Command('set_wing_production', (carrier.id,), slot_index=0, template_name='BOMBER_WING')
    for invalid in [Command('set_wing_production', (carrier.id,), slot_index=0, template_name='SCOUT'),
                    Command('set_wing_production', (carrier.id,), slot_index=0, template_name='BOMBER_WING', queue=True)]:
        assert not issue(game, carrier.owner, valid, invalid).accepted
        assert bay.slots[0]['production_template_name'] is None
    assert not issue(game, game.players[1], valid).accepted
    bay.current_hit_points = 0
    assert not issue(game, carrier.owner, valid).accepted


def test_mobile_carrier_progression():
    escort, large, fleet = (
        describe_template(key, UNIT_TEMPLATES[key])
        for key in ('ESCORT_CARRIER', 'LARGE_STRIKECRAFT_CARRIER', 'FLEET_CARRIER')
    )
    assert (large['category'], large['kind'], large['hull_size']) == ('Carriers', 'ship', 'LARGE')
    assert [entry['support']['strikecraft_bay']['strikecraft_bay_slots']
            for entry in (escort, large, fleet)] == [2, 4, 8]
    assert large['movement'] == escort['movement'] == fleet['movement']
    assert large['abilities'] == ['attack_run']
    assert [weapon['variant'] for weapon in large['weapons']] == ['ANTI_STRIKECRAFT']
    for field in ('hit_points', 'fuel_capacity', 'turns', 'upkeep'):
        assert escort[field] < large[field] < fleet[field]
    for group in ('resource_cost', 'defenses'):
        for field, value in large[group].items():
            assert escort[group][field] < value < fleet[group][field]


@pytest.mark.parametrize('carrier_key,slots,can_recover', [
    ('LARGE_STRIKECRAFT_CARRIER', 4, False),
    ('FLEET_CARRIER', 8, True),
])
def test_normal_start_builds_economy_escort_and_bomber_carrier(carrier_key, slots, can_recover):
    from campaign_graph import iter_units
    from game_setup import prepare_new_campaign
    from campaign_persistence import commit_campaign
    from tests.support.scenarios import settings_for
    from tactical_abilities import start_owner_turn
    from strikecraft_abilities import wing_order
    game = campaign()
    commit_campaign(game, prepare_new_campaign(settings_for(game.galaxy)))
    player = game.players[0]
    builder = next(u for u, _ in iter_units(game.galaxy) if u.owner is player and u.constructor_component)
    harvester, = [u for u, _ in iter_units(game.galaxy) if u.owner is player and u.harvester_component]
    assert harvester.hyperdrive_component.drive_type.name == 'ADVANCED'
    constructed = {}
    for key in ('CIVILIAN_HABITAT', 'MINING_SHIP_SMALL', 'METAL_REFINERY_STATION',
                'CRYSTAL_REFINERY_STATION', 'KINETIC_FRIGATE', carrier_key):
        before = {u.id for u, _ in iter_units(game.galaxy)}
        position = (builder.position.x + 100, builder.position.y)
        credits = player.credits
        result = issue(game, player, Command('construct', (builder.id,), template_name=key, position=position, system_name=builder.in_system, hex_coord=builder.in_hex))
        assert result.accepted, result.errors
        assert player.credits == credits - BUILTINS[key]['build_cost']
        builder.antimatter_component.add(builder.antimatter_component.max_capacity)
        for _ in range(BUILTINS[key]['build_time']):
            builder.constructor_component.update(game.galaxy)
        constructed[key] = next(u for u, _ in iter_units(game.galaxy) if u.id not in before)
        builder.commander_component.update()
    carrier = constructed[carrier_key]
    bay = carrier.strikecraft_bay_component
    assert len(bay.slots) == bay.max_slots == slots
    assert all(slot['production_template_name'] is None for slot in bay.slots)
    credits = player.credits
    bay.update(game.galaxy)
    assert not bay.constructing and player.credits == credits
    produce = Command('set_wing_production', (carrier.id,), slot_index=slots - 1, template_name='BOMBER_WING')
    assert issue(game, player, produce).accepted
    for _ in range(1 + BUILTINS['BOMBER_WING']['build_time']):
        bay.update(game.galaxy)
    bomber = bay.docked_units[0]
    assert bay.slot_for_wing(bomber) == slots - 1
    assert issue(game, player, Command('deploy_all_wings', (carrier.id,))).accepted
    assert bomber in bay.launched_units
    enemy = instantiate_unit_from_template('PATROL_CUTTER', game.players[1], carrier.in_system, carrier.in_hex,
        Position(bomber.position.x + 100, bomber.position.y), game.galaxy, game)
    attack = Command('use_ability', (carrier.id,), ability='attack_run', target_id=enemy.id)
    result = issue(game, player, attack)
    assert result.accepted, result.errors
    assert wing_order(bomber)
    health = enemy.current_hit_points
    game.turn_number += 1
    start_owner_turn(game.galaxy, player, game.turn_number)
    bomber.weapons_component.update(game.galaxy)
    assert enemy.current_hit_points < health
    recover = Command('use_ability', (carrier.id,), ability='emergency_recovery', target_id=bomber.id)
    assert issue(game, player, recover).accepted is can_recover


def test_general_intelligence_performs_both_roles():
    game = campaign()
    friendly = create(game, 'INTELLIGENCE_SHIP')
    hostile = create(game, 'INTELLIGENCE_SHIP', owner=1)
    friendly.owner.credits = 1000
    assert issue(game, friendly.owner, Command('infiltrate_unit', (friendly.id,), target_id=hostile.id)).accepted
    agent = hostile.infiltrating_agents[0]
    assert issue(game, friendly.owner, Command('sabotage', agent_id=agent.id, sabotage_type='engines')).accepted
    assert hostile.engines_component.effective_speed < hostile.engines_component.speed
    assert issue(game, hostile.owner, Command('infiltrate_unit', (hostile.id,), target_id=friendly.id)).accepted
    hostile_agent = friendly.infiltrating_agents[0]
    assert issue(game, friendly.owner, Command('ci_sweep', (friendly.id,))).accepted
    assert hostile_agent.is_discovered
    assert issue(game, friendly.owner, Command('eliminate_agent', (friendly.id,), agent_id=hostile_agent.id)).accepted
    assert hostile_agent not in friendly.infiltrating_agents


@pytest.mark.parametrize('key,hull_used,credits,turns,fuel,mobile', [
    ('WORMHOLE_DESTABILIZER_TENDER', 43, 1790, 19, 150, True),
    ('WORMHOLE_DESTABILIZER_STATION', 42.5, 1775, 18, 400, False),
])
def test_destabilizer_designs_build_and_refit(key, hull_used, credits, turns, fuel, mobile):
    from refit_validation import evaluate_refit
    from resource_costs import resource_balances
    from unit_orders.base import OrderStatus
    from unit_orders.refit import RefitOrder

    game = campaign()
    builder = create(game, 'CONSTRUCTOR_MK1')
    owner = builder.owner
    owner.credits = owner.metal = owner.crystal = 10000
    price = dict(credits=credits, metal=68, crystal=22)
    for controller in PlayerController:
        owner.controller = controller
        observations = build_observation(game, owner)['action_catalogs']['construction_templates']
        entry = next(design for design in observations if design['template_name'] == key)
        assert (entry['hull_size'], entry['hull_used'], entry['turns']) == ('MEDIUM', hull_used, turns)
        assert entry['category'] == 'Logistics'
        assert entry['resource_cost'] == price
        assert entry['sensors'] == {'short_range': 2500, 'long_range_hexes': 1}
        assert entry['support']['wormhole_destabilizer_component']['stability_penalty'] == 30

    before = resource_balances(owner)
    result = issue(game, owner, Command('construct', (builder.id,), template_name=key,
                                       position=(200, 100), system_name='Sol', hex_coord=(0, 0)))
    assert result.accepted, result.errors
    assert resource_balances(owner) == {resource: total - price[resource] for resource, total in before.items()}
    constructor = builder.constructor_component
    tank = builder.antimatter_component
    tank.add(tank.max_capacity)
    for _ in range(turns):
        constructor.update(game.galaxy)
    builder.commander_component.update()
    built = next(unit for unit in game.galaxy.systems['Sol'].hexes[(0, 0)].units if unit.name == BUILTINS[key]['name'])
    assert built.commander_component.current_order is None
    assert built.wormhole_destabilizer_component.hull_cost == 15
    assert built.wormhole_stabilizer_component is None and built.weapons_component is None
    assert built.antimatter_component.max_capacity == fuel
    if mobile:
        assert built.engines_component.effective_speed == 100
        assert built.hyperdrive_component.drive_type.name == 'ADVANCED'
        assert built.hyperdrive_component.jump_range == 5
    else:
        assert built.engines_component is None and built.hyperdrive_component is None
    assert evaluate_refit(built, 'REMOVE', 'AntimatterStorage').errors

    for action in ('REMOVE', 'ADD'):
        order = RefitOrder(builder, dict(target_unit_id=built.id, action=action,
                                        component_type='WormholeDestabilizerComponent', component_config={}))
        builder.commander_component.add_order(order)
        assert order.status == OrderStatus.IN_PROGRESS
        for _ in range(constructor.refit_time):
            constructor.update(game.galaxy)
        builder.commander_component.update()
        assert order.status == OrderStatus.COMPLETED
        assert bool(built.wormhole_destabilizer_component) == (action == 'ADD')


def test_observation_catalog_deduplicates_builders_and_exposes_bomber_choices():
    game = campaign()
    create(game, 'SHIPYARD_MK1')
    create(game, 'CONSTRUCTOR_MK1')
    create(game, 'FLEET_CARRIER')
    observation = build_observation(game, game.players[0])
    catalog = observation['action_catalogs']
    assert len(catalog['construction_templates']) == sum(
        design['hull_size'] != 'STRIKECRAFT_WING' for design in BUILTINS.values()
    )
    assert len(catalog['wing_templates']) == 5
    assert all(e['description'] and e['roles'] and 'support' in e for e in catalog['construction_templates'])
    assert observation['command_catalog']['version'] == CONTRACT_VERSION


@pytest.mark.parametrize('controller', [PlayerController.OPENAI, PlayerController.CODEX])
def test_catalogue_updates_are_visible_and_buildable_for_automated_players(controller):
    game = campaign()
    builder = create(game, 'CONSTRUCTOR_MK1')
    owner = builder.owner
    owner.controller = controller
    owner.credits = owner.metal = owner.crystal = 10000
    catalogue = build_observation(game, owner)['action_catalogs']['construction_templates']
    entries = {entry['template_name']: entry for entry in catalogue}
    names = {
        'ASSAULT_CRUISER': 'Assault Cruiser',
        'ARTILLERY_CRUISER': 'Ranged Missile Cruiser',
        'BATTLESHIP': 'Kinetic Battleship',
        'COMBINED_BATTLESHIP': 'Combined Battleship',
        'LARGE_STRIKECRAFT_CARRIER': 'Large Strikecraft Carrier',
        'ARTILLERY_FRIGATE': 'Artillery Frigate',
        'ARTILLERY_BATTERY': 'Artillery Battery',
        'RANGED_MISSILE_FRIGATE': 'Ranged Missile Frigate',
        'RANGED_MISSILE_BATTERY': 'Ranged Missile Battery',
        'LOCAL_ANTIMATTER_HARVESTER': 'Local Antimatter Harvester',
        'LOCAL_ANTIMATTER_TRANSPORTER': 'Local Antimatter Transporter',
    }
    assert {key: entries[key]['name'] for key in names} == names

    key = 'COMBINED_BATTLESHIP'
    entry = entries[key]
    assert entry['resource_cost'] == {'credits': 7722, 'metal': 291, 'crystal': 96}
    result = issue(game, owner, Command('construct', (builder.id,), template_name=key,
                                       system_name='Sol', hex_coord=(0, 0), position=(200, 100)))
    assert result.accepted, result.errors
    assert (owner.credits, owner.metal, owner.crystal) == (2278, 9709, 9904)
    for _ in range(entry['turns']):
        builder.constructor_component.update(game.galaxy)
    built, = [unit for unit in game.galaxy.systems['Sol'].hexes[(0, 0)].units if unit is not builder]
    assert built.name == 'Combined Battleship'
    assert built.hull_size is HullSize.HUGE


def test_catalog_window_filters_build_dispatch_and_stale_context(pygame_context):
    import pygame
    import pygame_gui
    from gui.unit_catalog_window import UnitCatalogWindow, catalog_entries
    from gui.theme_loader import build_ui_manager
    game = campaign()
    builder = create(game, 'CONSTRUCTOR_MK1')
    builder.owner.credits = 10000
    events = []
    game.event_bus = SimpleNamespace(publish=events.append)
    manager = build_ui_manager(DisplayConfig(1280, 720))
    gui = SimpleNamespace(game_instance=game, screen_res=Vector(1280, 720), manager=manager)
    gui.display_config = DisplayConfig(int(Vector(1280, 720).x), int(Vector(1280, 720).y))
    window = UnitCatalogWindow(gui, [builder], Position(200, 200), system_name=([builder])[0].in_system, hex_coord=([builder])[0].in_hex)
    try:
        assert [e['template_name'] for e in catalog_entries(UNIT_TEMPLATES, search='counter-intelligence')] == ['INTELLIGENCE_SHIP']
        missile_support = catalog_entries(UNIT_TEMPLATES, search='ranged missile fire support')
        assert {entry['name'] for entry in missile_support} == {
            'Ranged Missile Cruiser', 'Ranged Missile Frigate', 'Ranged Missile Battery',
        }
        rows = catalog_entries(UNIT_TEMPLATES, affordable=True, budget={'credits': 1000, 'metal': 1000, 'crystal': 500})
        assert rows and all(e['credit_cost'] <= 1000 for e in rows)
        assert not catalog_entries(UNIT_TEMPLATES, affordable=True, budget={'credits': 1000, 'metal': 0, 'crystal': 0})
        assert not any(e['template_name'] in ('FIGHTER_WING', 'BOMBER_WING') for e in window.entries.values())
        assert {
            'Small · Scout (982c / 37m / 13x)',
            'Medium · Wormhole Stabilizer Station (1775c / 68m / 22x)',
            'Medium · Wormhole Destabilizer Tender (1790c / 68m / 22x)',
            'Medium · Wormhole Destabilizer Station (1775c / 68m / 22x)',
            'Titan · Titan Citadel (41012c / 1101m / 351x)',
        } <= {item['text'] for item in window.list.item_list}
        window.show_entry(describe_template('FLEET_CARRIER', UNIT_TEMPLATES['FLEET_CARRIER']))
        window.hull.selected_option = 'SMALL'
        window.process_event(pygame.event.Event(pygame_gui.UI_DROP_DOWN_MENU_CHANGED,
                                                ui_element=window.hull))
        assert {entry['template_name'] for entry in window.entries.values()} == {
            key for key, template in UNIT_TEMPLATES.items() if template['hull_size'] is HullSize.SMALL
        }
        assert window.list.get_single_selection() is None
        assert not window.build_button.is_enabled
        window.show_entry(describe_template('SCOUT', UNIT_TEMPLATES['SCOUT']))
        window.process_event(pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, ui_element=window.build_button))
        assert len(events) == 1
        assert events[0].shift_pressed is False
        assert not window.window.alive()
        window = UnitCatalogWindow(gui, [builder], Position(200, 200), system_name=([builder])[0].in_system, hex_coord=([builder])[0].in_hex)
        game.current_player_index = 1
        window.update()
        assert not window.window.alive()
    finally:
        window.kill()
        manager.clear_and_reset()


def test_catalog_consumes_game_hotkeys_and_camera_panning(pygame_context, monkeypatch):
    import pygame
    from unittest.mock import Mock
    from input_processor.processor import InputProcessor
    from gui.unit_catalog_window import UnitCatalogWindow
    from gui.theme_loader import build_ui_manager
    game = campaign()
    builder = create(game, 'CONSTRUCTOR_MK1')
    manager = build_ui_manager(DisplayConfig(1280, 720))
    gui = SimpleNamespace(game_instance=game, screen_res=Vector(1280, 720), manager=manager)
    gui.display_config = DisplayConfig(int(Vector(1280, 720).x), int(Vector(1280, 720).y))
    window = UnitCatalogWindow(gui, [builder], Position(200, 200), system_name=([builder])[0].in_system, hex_coord=([builder])[0].in_hex)
    gui.unit_catalog_window = window
    gui.process_event = lambda event: {'action': 'ui_handled'} if window.process_event(event) else None
    game.gui = gui
    game.handle_gui_action = Mock()
    processor = InputProcessor(game)
    processor.update_hover_states = Mock()
    hotkey = Mock()
    monkeypatch.setattr('input_processor.processor.handle_key_down', hotkey)
    key_state = Mock(side_effect=AssertionError('Camera polling must be blocked by the catalog'))
    monkeypatch.setattr(pygame.key, 'get_pressed', key_state)
    monkeypatch.setattr(pygame.event, 'get', lambda: [
        pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e),
        pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)])
    try:
        processor.handle_input()
        hotkey.assert_not_called()
        key_state.assert_not_called()
        assert not window.window.alive()
    finally:
        window.kill()
        manager.clear_and_reset()


@pytest.fixture(params=[(1280, 720), (1920, 1080)])
def construction_catalog(pygame_context, request):
    from events import EventBus, ConstructEvent
    from order_system import OrderSystem
    from gui.unit_catalog_window import UnitCatalogWindow
    from gui.theme_loader import build_ui_manager
    game = campaign()
    game.event_bus = EventBus()
    OrderSystem(game, game.event_bus)
    builders = [create(game, 'CONSTRUCTOR_MK1') for _ in range(2)]
    game.players[0].credits = 100000
    config = DisplayConfig(*request.param)
    manager = build_ui_manager(config)
    game.gui = SimpleNamespace(game_instance=game, screen_res=Vector(*request.param),
                               manager=manager, display_config=config)
    window = UnitCatalogWindow(game.gui, builders, Position(200, 200), system_name=(builders)[0].in_system, hex_coord=(builders)[0].in_hex)
    events = []
    game.event_bus.subscribe(ConstructEvent, events.append)
    try:
        yield game, builders, window, events
    finally:
        window.kill()
        manager.clear_and_reset()


def press_catalog(window, button):
    import pygame
    import pygame_gui
    window.process_event(pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, ui_element=button))


def test_catalog_queue_and_build_orders_close_window(construction_catalog):
    game, builders, window, events = construction_catalog
    window.show_entry(describe_template('SCOUT', UNIT_TEMPLATES['SCOUT']))
    press_catalog(window, window.queue_button)
    assert not window.window.alive()
    assert len(events) == 1 and events[0].shift_pressed is True
    for builder in builders:
        assert builder.commander_component.current_order.parameters['unit_template_name'] == 'SCOUT'
        assert builder.commander_component.current_order.parameters['target_position'] == Position(200, 200)

    from gui.unit_catalog_window import UnitCatalogWindow
    window2 = UnitCatalogWindow(game.gui, builders, Position(200, 200), system_name=(builders)[0].in_system, hex_coord=(builders)[0].in_hex)
    try:
        key = 'LOCAL_ANTIMATTER_TRANSPORTER'
        window2.search.set_text('local antimatter transport')
        window2.refresh()
        label = 'Medium · Local Antimatter Transporter (1745c / 67m / 21x)'
        window2.show_entry(window2.entries[label])
        press_catalog(window2, window2.build_button)
        assert not window2.window.alive()
        assert len(events) == 2 and events[-1].shift_pressed is False
        for builder in builders:
            assert builder.commander_component.current_order.parameters['unit_template_name'] == key
            assert not builder.commander_component.orders_queue
            for _ in range(18):
                builder.constructor_component.update(game.galaxy)
        built = [unit for unit in game.galaxy.systems['Sol'].hexes[(0, 0)].units if unit not in builders]
        assert [unit.name for unit in built] == ['Local Antimatter Transporter'] * 2
    finally:
        window2.kill()


@pytest.mark.parametrize("queue", [False, True])
def test_catalog_retains_clicked_sector_for_every_builder_after_view_change(construction_catalog, queue):
    import pygame
    import pygame_gui
    from gui.unit_catalog_window import UnitCatalogWindow
    game, builders, original, events = construction_catalog
    original.kill()
    point = Position(200, 200)
    window = UnitCatalogWindow(game.gui, builders, point, system_name="Sol", hex_coord=(1, 0))
    point.x = 999
    game.current_system_name, game.current_sector_coord = "Beta", (0, 0)
    try:
        window.search.set_text('Crystal Refinery Station')
        window.refresh()
        label = 'Medium · Crystal Refinery Station (2060c / 0m / 5x)'
        row = next(item for item in window.list.item_list if item['text'] == label)
        window.list.process_event(pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED,
                                                     ui_element=row['button_element']))
        selection, = pygame.event.get(pygame_gui.UI_SELECTION_LIST_NEW_SELECTION)
        window.process_event(selection)
        press_catalog(window, window.queue_button if queue else window.build_button)
        event, = events
        assert event.unit_template_name == 'CRYSTAL_REFINERY_STATION'
        assert event.shift_pressed is queue
        assert event.target_system_name == "Sol"
        assert event.target_hex_coord == (1, 0)
        for builder in builders:
            params = builder.commander_component.current_order.parameters
            assert params['unit_template_name'] == 'CRYSTAL_REFINERY_STATION'
            assert params['target_system_name'] == 'Sol'
            assert params['target_hex_coord'] == (1, 0)
            assert params['target_position'] == Position(200, 200)
    finally:
        window.kill()


def test_catalog_queue_order_execution_and_affordability(construction_catalog):
    game, builders, window, events = construction_catalog
    key = 'FLEET_CARRIER'
    window.search.set_text('carrier')
    window.refresh()
    window.show_entry(describe_template(key, UNIT_TEMPLATES[key]))
    window.gui.manager.update(.1)
    window.details.scroll_bar.set_scroll_from_start_percentage(.2)
    detail_scroll = window.details.scroll_bar.start_percentage
    selection = window.list.get_single_selection()
    assert window.search.get_text() == 'carrier'
    assert window.list.get_single_selection() == selection
    assert window.details.scroll_bar.start_percentage == pytest.approx(detail_scroll)
    assert window.build_button.is_enabled
    assert window.queue_button.is_enabled

    game.players[0].credits = UNIT_TEMPLATES[key]['build_cost'] * len(builders)
    press_catalog(window, window.queue_button)
    assert not window.window.alive()
    assert len(events) == 1 and events[0].shift_pressed is True
    assert game.players[0].credits == 0


def test_catalog_refresh_preserves_list_scroll_and_clears_filtered_selection(construction_catalog):
    game, builders, window, events = construction_catalog
    label = 'Huge · Fleet Carrier (6998c / 267m / 84x)'
    window.show_entry(describe_template('FLEET_CARRIER', UNIT_TEMPLATES['FLEET_CARRIER']))
    window.list.scroll_bar.set_scroll_from_start_percentage(.4)
    window.gui.manager.update(.1)
    scroll = window.list.scroll_bar.start_percentage
    game.players[0].credits -= 1
    window.update()
    assert window.list.scroll_bar.start_percentage == pytest.approx(scroll)
    assert window.list.get_single_selection() == label
    # A changed list must also retain the highlight and viewport where possible.
    window.affordability.selected_option = 'Affordable'
    game.players[0].credits = 15000
    window.update()
    assert window.list.scroll_bar.start_percentage == pytest.approx(scroll)
    assert window.list.get_single_selection() == label
    game.players[0].credits = 2 * UNIT_TEMPLATES['SCOUT']['build_cost']
    window.show_entry(describe_template('SCOUT', UNIT_TEMPLATES['SCOUT']))
    game.players[0].credits = 0
    window.update()
    assert window.window.alive()
    assert window.selected_key is None
    assert window.list.get_single_selection() is None
    assert not window.build_button.is_enabled and not window.queue_button.is_enabled


def test_catalog_details_escape_custom_text_and_reset_scroll_on_selection(construction_catalog, monkeypatch):
    from unit_templates import PRIVATE_TEMPLATES

    _, _, window, _ = construction_catalog
    key = "Survey <Team> & Co."
    summary = "Routes through <test> sectors & charts them."
    monkeypatch.setitem(PRIVATE_TEMPLATES, key, {
        "name": key, "description": summary, "is_custom": True, "hull_size": HullSize.SMALL,
        "roles": ["survey <test>", "scout & chart"],
    })
    window.refresh()
    entry = next(entry for entry in window.entries.values() if entry["template_name"] == key)
    window.show_entry(entry)
    assert window.details.html_text.startswith(
        "<b>Survey &lt;Team&gt; &amp; Co.</b><br>Routes through &lt;test&gt; sectors &amp; charts them."
        "<br><b>Roles:</b> survey &lt;test&gt;, scout &amp; chart<br><br><b>Hull and construction</b>"
    )
    assert "Support equipment" not in window.details.html_text

    monkeypatch.setitem(PRIVATE_TEMPLATES, key, {
        "name": key, "is_custom": True, "hull_size": HullSize.SMALL,
    })
    window.refresh()
    assert "A small station equipped with Antimatter Storage and baseline Sensors." in window.details.html_text
    assert "<b>Roles:</b>" not in window.details.html_text

    window.show_entry(describe_template("FLEET_CARRIER", UNIT_TEMPLATES["FLEET_CARRIER"]))
    window.details.scroll_bar.set_scroll_from_start_percentage(.15)
    window.gui.manager.update(.1)
    assert window.details.scroll_bar.start_percentage > 0
    window.show_entry(describe_template("TITAN_CITADEL", UNIT_TEMPLATES["TITAN_CITADEL"]))
    window.gui.manager.update(.1)
    assert window.details.html_text.startswith("<b>Titan Citadel</b><br>")
    assert window.details.scroll_bar.start_percentage == 0


def test_catalog_disabled_and_stale_actions(construction_catalog):
    game, builders, window, events = construction_catalog
    assert 'BOMBER_WING' not in [e['template_name'] for e in window.entries.values()]
    window.show_entry(None)
    assert window.details.html_text == 'Select a design to inspect its equipment.'
    for button in (window.build_button, window.queue_button):
        assert not button.is_enabled
        press_catalog(window, button)
    assert not events
    window.show_entry(describe_template('SCOUT', UNIT_TEMPLATES['SCOUT']))
    builders[0].owner = game.players[1]
    press_catalog(window, window.queue_button)
    assert not events and not window.window.alive()


@pytest.mark.parametrize('shift', [False, True])
def test_catalog_opening_shift_does_not_change_build(construction_catalog, monkeypatch, shift):
    from input_processor.context_actions import handle_context_menu_action
    game, builders, window, events = construction_catalog
    window.kill()
    game.selected_objects = builders
    monkeypatch.setattr('input_processor.context_actions._get_shift_pressed', lambda: shift)
    handle_context_menu_action(game, 'open_unit_catalog', Position(200, 200))
    opened = game.gui.unit_catalog_window
    try:
        opened.show_entry(describe_template('SCOUT', UNIT_TEMPLATES['SCOUT']))
        press_catalog(opened, opened.build_button)
        assert not opened.window.alive()
        assert len(events) == 1 and events[0].shift_pressed is False
    finally:
        opened.kill()


@pytest.mark.parametrize('resource', ['metal', 'crystal'])
def test_catalog_refreshes_mineral_shortages_and_group_affordability(construction_catalog, resource):
    from resource_costs import template_cost
    game, builders, window, events = construction_catalog
    price = template_cost(UNIT_TEMPLATES['SHIPYARD_MK1'])
    window.show_entry(describe_template('SHIPYARD_MK1', UNIT_TEMPLATES['SHIPYARD_MK1']))
    assert window.build_button.is_enabled and window.queue_button.is_enabled
    assert not window.build_button.tool_tip_text and not window.queue_button.tool_tip_text
    setattr(game.players[0], resource, getattr(price, resource) * len(builders) - .25)
    window.update()
    assert not window.build_button.is_enabled and not window.queue_button.is_enabled
    html = window.details.html_text
    assert window.window.window_display_title.endswith("Sol (0, 0) at (200, 200)")
    assert "Construction site" not in html
    assert html.index("Build price per unit:") < html.index("Build requires:")
    assert html.index("Build requires:") < html.index("Queue requires:") < html.index("Movement, fuel and sensors")
    before = [unit.commander_component.current_order for unit in builders]
    press_catalog(window, window.build_button)
    assert not events
    assert [unit.commander_component.current_order for unit in builders] == before
    setattr(game.players[0], resource, getattr(price, resource) * len(builders))
    window.update()
    assert window.build_button.is_enabled and window.queue_button.is_enabled
