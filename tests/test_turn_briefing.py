"""Turn windows, authoritative events, disclosure, retention and persistence."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from campaign_persistence import prepare_campaign
from domain.players import Player
from game_ai.commands import CommandGateway
from game_ai.contracts import Command, CommandBatch
from game_ai.observation import build_observation
from geometry import Position
from save_manager import serialize_game_state, deserialize_game_state
from tests.support.campaigns import campaign, ship
from turn_briefing import (
    MAX_CHARACTERS, MAX_ENTRIES, begin_window, economy_snapshot, finish_window, initialize_campaign,
    record, refresh_discoveries, state_from_dict, summary_view, unit_event,
)
from turn_processor import TurnProcessor


def setup(count=2):
    game = campaign()
    game.turn_number = 1
    game.galaxy.game = game
    for i in range(2, count):
        game.players.append(Player(f"Player {i}", (10, 20, 30)))
    return game


def test_low_antimatter_list_uses_exact_tank_fraction_and_owned_deployed_ships():
    from constants import HullSize, PlanetType
    from domain.celestials import Planet
    from unit_components.antimatter import AntimatterStorage
    from unit_components.hangar import HangarComponent
    from unit_components.movement import Engines

    game = setup(3)
    game.players[0].team_id = game.players[1].team_id = 1
    game.players[2].team_id = 2

    def fueled_ship(name, amount, capacity=100, **location):
        unit = ship(game, name=name, **location)
        unit.add_component(Engines(unit, speed=100))
        storage = AntimatterStorage(unit, max_capacity=capacity)
        storage.current_amount = amount
        unit.add_component(storage)
        return unit

    boundary = fueled_ship("At cutoff", 10)
    tied = fueled_ship("Same percentage", 20, 200, system="Beta", sector=(1, 0))
    soon_empty = fueled_ship("Lower percentage", 9.999)
    wing = fueled_ship("Empty wing", 0, 40, hull=HullSize.STRIKECRAFT_WING)
    fueled_ship("Above cutoff", 10.001)
    ally = fueled_ship("Allied ship", 0, owner=1)
    fueled_ship("Enemy ship", 0, owner=2)
    fueled_ship("Destroyed ship", 0).current_hit_points = 0
    fueled_ship("Destroyed tank", 0).antimatter_component.current_hit_points = 0
    fueled_ship("Missing tank", 0).remove_component(AntimatterStorage)
    fueled_ship("Zero-capacity tank", 0, 0)
    station = ship(game, name="Station")
    station.antimatter_component.current_amount = 0
    hangar = HangarComponent(station, max_slots=1)
    station.add_component(hangar)
    assert hangar.dock(fueled_ship("Docked ship", 0, hull=HullSize.TINY), game.galaxy)
    planet = Planet((0, 0), "Sol", PlanetType.GAS_GIANT)
    game.galaxy.systems["Sol"].hexes[(0, 0)].celestial_bodies.append(planet)
    assert planet.hide_unit(fueled_ship("Submerged ship", 0), game.galaxy)

    rows = summary_view(game.players[0], game)["low_antimatter_ships"]
    assert [row["unit_id"] for row in rows] == [wing.id, soon_empty.id, boundary.id, tied.id]
    assert rows[-1] == {
        "unit_id": tied.id,
        "name": "Same percentage",
        "system_name": "Beta",
        "hex_coord": [1, 0],
        "antimatter": {"current": 20, "maximum": 200},
    }
    assert [row["unit_id"] for row in summary_view(ally.owner, game)["low_antimatter_ships"]] == [ally.id]


def test_current_format_save_without_low_antimatter_tracking_starts_with_empty_baseline():
    from unit_components.movement import Engines

    game = setup()
    unit = ship(game)
    unit.add_component(Engines(unit, speed=100))
    unit.antimatter_component.current_amount = 0
    initialize_campaign(game)
    data = serialize_game_state(game)
    del data["players"][0]["briefing"]["low_antimatter_at_turn_start"]

    restored = prepare_campaign(data).state
    owner = restored.players[0]
    assert owner.briefing.low_antimatter_at_turn_start == {}
    assert summary_view(owner, restored)["low_antimatter_ships"][0]["unit_id"] == unit.id
    begin_window(restored, owner)
    restored.turn_number += 1
    finish_window(restored, owner)
    assert owner.briefing.low_antimatter_at_turn_start == {str(unit.id): True}


def test_unchanged_fuel_wait_is_quiet_across_turns_and_save_load_then_reports_recovery():
    from game_ai.order_view import public_journey_progress
    from unit_components.antimatter import AntimatterStorage
    from unit_components.movement import Engines
    game = setup()
    unit = ship(game)
    unit.add_component(Engines(unit, speed=100))
    unit.add_component(AntimatterStorage(unit, max_capacity=500))
    unit.antimatter_component.current_amount = 0
    initialize_campaign(game)
    assert CommandGateway(game).apply_batch(unit.owner, CommandBatch((
        Command('move', (unit.id,), system_name='Sol', hex_coord=(0, 0), position=(2000, 0)),
    ))).accepted
    for turn in range(1, 4):
        game.turn_number = turn
        begin_window(game, unit.owner)
        TurnProcessor(game)._process_movement(unit.owner)
        finish_window(game, unit.owner)
        problems = [e for e in summary_view(unit.owner)['entries'] if 'blocked:' in e['detail']]
        assert len(problems) == (1 if turn == 1 else 0)
        assert public_journey_progress(game, unit.owner, unit)['waiting_reason'] == 'insufficient_antimatter'
        if turn == 1:
            uid = unit.id
            data = json.loads(json.dumps(serialize_game_state(game)))
            assert deserialize_game_state(game, data)
            unit = game.galaxy.get_unit_by_id(uid)
    game.turn_number += 1
    begin_window(game, unit.owner)
    unit.antimatter_component.current_hit_points = 0
    TurnProcessor(game)._process_movement(unit.owner)
    assert any('storage unavailable' in e.detail for e in unit.owner.briefing.pending)
    unit.antimatter_component.current_hit_points = unit.antimatter_component.max_hit_points
    unit.antimatter_component.current_amount = 100
    TurnProcessor(game)._process_movement(unit.owner)
    assert unit.position.x > 100
    assert any('resumed after fuel wait' in e.detail for e in unit.owner.briefing.pending)
    assert not unit.owner.briefing.fuel_waits
    assert not any(e.category == 'problem' for e in game.players[1].briefing.pending)


@pytest.mark.parametrize("count", [2, 6])
def test_window_starts_before_resolution_and_wraps_round(count, monkeypatch):
    game = setup(count)
    for index in range(count):
        ship(game, owner=index)
    initialize_campaign(game)
    owner = game.players[0]
    record(game, owner, "problem", "already seen while planning")
    processor = TurnProcessor(game)
    def resolve(player):
        if player is owner:
            record(game, player, "problem", "own resolution")
            player.credits += 20
        else:
            record(game, owner, "communications", "incoming", name=player.name)
    monkeypatch.setattr(processor, "process_player_turn", resolve)
    for _ in range(count):
        processor.end_turn()
    report = summary_view(owner)
    assert (report["from_turn"], report["to_turn"]) == (1, 2)
    assert len(report["entries"]) == count
    assert report["economy"]["credits"] == 20
    assert "already seen" not in json.dumps(report)
    assert not owner.briefing.collecting
    record(game, owner, "problem", "new planning phase")
    assert summary_view(owner) == report


def test_first_turn_seeds_starters_but_waiting_players_receive_events():
    game = setup()
    ship(game, owner=0)
    target = ship(game, owner=1)
    initialize_campaign(game)
    assert not game.players[0].briefing.current.entries
    assert not game.players[1].briefing.pending
    target.take_damage(3)
    finish_window(game, game.players[1])
    assert game.players[1].briefing.current.from_turn == 0
    assert any(e.amount == 3 for e in game.players[1].briefing.current.entries)


def test_real_new_game_turn_handoff_and_save_load(game_factory, tmp_path):
    from game_settings import GameSettings
    game = game_factory()
    assert game.start_new_game(GameSettings())
    assert not game.current_player.briefing.current.entries
    old_owner = game.current_player
    game.end_turn()
    assert game.current_player is not old_owner
    path = tmp_path / "campaign.json"
    path.write_text(json.dumps(serialize_game_state(game)))
    assert game.load_game(str(path))
    assert game.current_player.briefing.initialized


def test_damage_is_aggregated_even_after_repair_and_zero_damage_is_ignored():
    game = setup()
    unit = ship(game)
    initialize_campaign(game)
    begin_window(game, unit.owner)
    unit.take_damage(3)
    unit.take_damage(4)
    unit.take_damage(0)
    unit.heal_hull(7)
    finish_window(game, unit.owner)
    events = unit.owner.briefing.current.entries
    assert len(events) == 1
    assert (events[0].count, events[0].amount) == (2, 7)


def test_loss_survives_destruction_and_order_cancellation_is_not_duplicated():
    from unit_orders.movement import MoveOrder
    game = setup()
    unit = ship(game, name="Lost ship")
    order = MoveOrder(unit, {"destination_position": Position(200, 0)})
    order._journal_root = True
    order._issuing_player = unit.owner
    unit.commander_component.orders_queue.append(order)
    initialize_campaign(game)
    begin_window(game, unit.owner)
    unit.destroy()
    unit.destroy()
    finish_window(game, unit.owner)
    assert [(e.category, e.name) for e in unit.owner.briefing.current.entries] == [("friendly_and_allied_losses", "Lost ship")]


def test_capture_and_carrier_cargo_losses_and_temporary_expiry():
    from unit_components.abilities.capture_unit import CaptureUnitAbility
    from unit_components.marines import MarinesComponent
    from unit_components.strikecraft import StrikecraftBayComponent
    game = setup()
    carrier = ship(game)
    bay = StrikecraftBayComponent(carrier, max_slots=2)
    carrier.add_component(bay)
    bay.slots[0]['production_template_name'] = "FIGHTER_WING"
    bay.construction_slot_index = 0
    bay.finish_auto_construction(game.galaxy)
    wing = bay.docked_units[0]
    captor = ship(game, owner=1)
    captor.add_component(MarinesComponent(captor, marines_count=1000))
    target = ship(game, name="Prize")
    temporary = ship(game, name="Expired platform")
    temporary.lifetime = 0
    initialize_campaign(game)
    begin_window(game, carrier.owner)
    assert CaptureUnitAbility().on_activate(SimpleNamespace(unit=captor), game.galaxy, target_unit_id=target.id)
    carrier.destroy()
    temporary.destroy()
    finish_window(game, game.players[0])
    events = game.players[0].briefing.current.entries
    assert any(e.category == "capture" and e.subject_id == target.id for e in events)
    losses = {e.subject_id for e in events if e.category == "friendly_and_allied_losses"}
    assert losses == {carrier.id, wing.id}


def test_shared_tactical_events_but_private_production():
    game = setup(3)
    game.players[2].team_id = game.players[0].team_id
    unit = ship(game)
    initialize_campaign(game)
    begin_window(game, unit.owner)
    unit.take_damage(5)
    unit_event(unit, "development", "Construction completed", private=True)
    assert any(e.category == "combat" for e in game.players[2].briefing.pending)
    assert not any(e.category == "development" for e in game.players[2].briefing.pending)
    assert not game.players[1].briefing.pending  # No sensors for this observer.


def test_hidden_attacker_and_covert_equipment_do_not_leak():
    from tactical_abilities import combat_hit
    from unit_components.intelligence import IntelligenceComponent
    game = setup()
    own = ship(game, name="Defender")
    hidden = ship(game, name="SECRET", owner=1)
    hidden.position = Position(4500, 0)
    initialize_campaign(game)
    begin_window(game, own.owner)
    combat_hit(own, 4, attacker=hidden)
    assert "SECRET" not in json.dumps([e.__dict__ for e in own.owner.briefing.pending])
    assert any("unknown attacker" in e.detail for e in own.owner.briefing.pending)
    hidden.position = own.position
    hidden.add_component(IntelligenceComponent(hidden))
    refresh_discoveries(game)
    before = len(own.owner.briefing.pending)
    hidden.take_component_damage(IntelligenceComponent, 999)
    assert len(own.owner.briefing.pending) == before


def test_hazard_component_damage_does_not_leak_to_enemy_briefing():
    from unit_components.defenses import Defenses
    game = setup(3)
    game.players[2].team_id = game.players[0].team_id
    carrier = ship(game, name="Carrier", owner=0)
    defenses = Defenses(carrier, shields=10)
    carrier.add_component(defenses)
    defenses.max_hit_points = 50
    defenses.current_hit_points = 50
    enemy_observer = ship(game, name="Observer", owner=1)
    enemy_observer.position = carrier.position
    ally_observer = ship(game, name="Ally", owner=2)
    ally_observer.position = carrier.position
    initialize_campaign(game)
    for player in game.players:
        begin_window(game, player)
    carrier.take_component_damage(Defenses, 24, cause="wormhole instability")
    assert any("Defenses damage" in e.detail and e.amount == 24 for e in game.players[0].briefing.pending)
    assert any("Defenses damage" in e.detail and e.amount == 24 for e in game.players[2].briefing.pending)
    assert not any("Defenses damage" in e.detail for e in game.players[1].briefing.pending)
    # Component destruction remains observable for public components.
    carrier.take_component_damage(Defenses, 100, cause="wormhole instability")
    assert any("Defenses destroyed" in e.detail for e in game.players[1].briefing.pending)


def test_homeworld_sector_not_reported_newly_explored_and_simultaneous_sectors_aggregate():
    from constants import PlanetType
    from domain.celestials import Planet
    game = setup()
    sector_cls = type(game.galaxy.systems['Sol'].hexes[(0, 0)])
    game.galaxy.systems['Sol'].hexes[(0, 1)] = sector_cls(0, 1, 'Sol')
    owner = game.players[0]
    home = Planet((0, 0), 'Sol', planet_type=PlanetType.TERRAN)
    home.owner = owner
    game.galaxy.systems['Sol'].add_celestial_body(home)
    starter = ship(game, name="Shipyard", owner=0, sector=(0, 0))
    starter.sensors_component.long_range_hexes = 0
    initialize_campaign(game)
    begin_window(game, owner)
    scout = ship(game, name="Scout", owner=0, sector=(0, 0))
    scout.sensors_component.long_range_hexes = 1
    refresh_discoveries(game)
    finish_window(game, owner)
    discoveries = [e for e in summary_view(owner)['entries'] if e['category'] == 'discovery']
    assert len(discoveries) == 1
    assert '[0, 0]' not in discoveries[0]['detail']
    assert 'Newly explored' in discoveries[0]['detail'] and 'sectors:' in discoveries[0]['detail']


def test_deflected_zero_damage_attack_is_explicitly_labeled_in_briefing(monkeypatch):
    from tactical_abilities import combat_hit
    from unit_components.enums import TurretType
    game = setup()
    defender = ship(game, name="Escort", owner=0)
    defender.damage_reduction = 1.0
    attacker = ship(game, name="Bomber", owner=1)
    attacker.position = defender.position
    initialize_campaign(game)
    begin_window(game, defender.owner)
    combat_hit(defender, 5, TurretType.BEAM, attacker=attacker)
    finish_window(game, defender.owner)
    entries = summary_view(defender.owner)['entries']
    assert any('deflected; 0 damage' in e['detail'] for e in entries)


def test_fuel_wait_recovery_is_development_and_clears_silently_on_order_replacement():
    from unit_components.antimatter import AntimatterStorage
    from unit_components.movement import Engines
    game = setup()
    unit = ship(game, name="Kinetic Frigate")
    unit.add_component(Engines(unit, speed=100))
    unit.add_component(AntimatterStorage(unit, max_capacity=500))
    unit.antimatter_component.current_amount = 0
    initialize_campaign(game)
    assert CommandGateway(game).apply_batch(unit.owner, CommandBatch((
        Command('move', (unit.id,), system_name='Sol', hex_coord=(0, 0), position=(2000, 0)),
    ))).accepted
    begin_window(game, unit.owner)
    TurnProcessor(game)._process_movement(unit.owner)
    assert str(unit.id) in unit.owner.briefing.fuel_waits
    # Replacing the order clears the wait silently without emitting a spurious recovery event.
    unit.antimatter_component.current_amount = 100
    assert CommandGateway(game).apply_batch(unit.owner, CommandBatch((
        Command('move', (unit.id,), system_name='Sol', hex_coord=(0, 0), position=(500, 0)),
    ))).accepted
    assert str(unit.id) not in unit.owner.briefing.fuel_waits
    TurnProcessor(game)._process_movement(unit.owner)
    assert not any('resumed after fuel wait' in e.detail for e in unit.owner.briefing.pending)


def test_same_batch_rename_updates_subsequent_command_receipts():
    from unit_components.movement import Engines
    from unit_components.weapons import Weapons, Turret
    from unit_components.enums import TurretType
    game = setup()
    unit = ship(game, name="Kinetic Frigate")
    unit.add_component(Engines(unit, speed=100))
    weapons = Weapons(unit)
    weapons.turrets.append(Turret(turret_type=TurretType.BEAM, damage=10, range=300, cooldown=2, parent_unit=unit))
    unit.add_component(weapons)
    result = CommandGateway(game).apply_batch(unit.owner, CommandBatch((
        Command('rename_unit', (unit.id,), new_name='Beam Frigate Alpha'),
        Command('set_stance', (unit.id,), stance='attack_same_sector'),
    )))
    assert result.accepted, result.errors
    assert result.receipts[0] == f"Renamed unit {unit.id} to Beam Frigate Alpha."
    assert result.receipts[1] == "Set Beam Frigate Alpha stance to attack_same_sector."


def test_anonymous_presence_has_no_identity_and_vanishing_is_not_a_loss():
    game = setup()
    observer = ship(game)
    observer.sensors_component.short_range_radius = 1
    observer.sensors_component.long_range_hexes = 2
    initialize_campaign(game)
    begin_window(game, observer.owner)
    enemy = ship(game, name="Secret", owner=1, sector=(1, 0))
    refresh_discoveries(game)
    presence = next(e for e in observer.owner.briefing.pending if "radar" in e.detail)
    assert presence.subject_id is None and presence.name == "" and presence.count == 1
    enemy.is_hidden_in_gas_giant = True
    refresh_discoveries(game)
    assert not any(e.category == "enemy_losses" for e in observer.owner.briefing.pending)
    assert "Secret" not in json.dumps(summary_view(observer.owner))


def test_intelligence_discovery_is_shared_but_not_sent_to_infiltrator():
    from unit_components.intelligence import Agent
    game = setup(3)
    game.players[2].team_id = game.players[0].team_id
    host = ship(game)
    spy = Agent(game.players[1], source_unit_id=999, target_type="UNIT", target_id=host.id)
    host.infiltrating_agents.append(spy)
    initialize_campaign(game)
    begin_window(game, host.owner)
    spy.is_discovered = True
    refresh_discoveries(game)
    assert any(e.category == "intelligence" for e in host.owner.briefing.pending)
    assert any(e.category == "intelligence" for e in game.players[2].briefing.pending)
    assert not any(e.category == "intelligence" for e in game.players[1].briefing.pending)
    assert "999" not in json.dumps([e.__dict__ for e in host.owner.briefing.pending])


def test_failed_order_is_recorded_directly_without_historical_target_data():
    from unit_orders.movement import MoveOrder
    from order_history import record_outcome
    game = setup()
    unit = ship(game)
    initialize_campaign(game)
    begin_window(game, unit.owner)
    order = MoveOrder(unit, {"target_name": "secret", "target_id": 9000})
    order._journal_root = True
    order._issuing_player = unit.owner
    record_outcome(order, "failed", "path_unavailable")
    record_outcome(order, "failed", "path_unavailable")
    assert len(unit.owner.briefing.pending) == 1
    assert "secret" not in unit.owner.briefing.pending[0].detail
    assert "path unavailable" in unit.owner.briefing.pending[0].detail


def test_production_colony_and_mines_record_authoritative_results():
    from domain.celestials import Planet
    from domain.minefields import Minefield
    from constants import PlanetType
    from unit_components.colony import ColonyComponent
    from unit_components.constructor import Constructor
    from unit_components.strikecraft import StrikecraftBayComponent
    game = setup()
    unit = ship(game)
    constructor = Constructor(unit)
    unit.add_component(constructor)
    colony = ColonyComponent(unit)
    unit.add_component(colony)
    colony.population_cargo = 10
    body = Planet((1, 0), "Sol", planet_type=PlanetType.TERRAN)
    game.galaxy.systems["Sol"].add_celestial_body(body)
    bay = StrikecraftBayComponent(unit, max_slots=2)
    unit.add_component(bay)
    bay.slots[0]['production_template_name'] = "FIGHTER_WING"
    initialize_campaign(game)
    begin_window(game, unit.owner)
    constructor.create_unit_from_template(game.galaxy, "SCOUT", unit.owner, "Sol", (0, 0), Position(1000, 0))
    bay.construction_slot_index = 0
    bay.finish_auto_construction(game.galaxy)
    assert colony.unload_population(body, 10)
    details = [e.detail for e in unit.owner.briefing.pending]
    assert "Construction completed" in details
    assert "Wing construction completed" in details
    assert "Colony established" in details
    mine = Minefield(game.players[1], Position(100, 0), (0, 0), "Sol")
    mine.detonate_against(unit)
    assert any(e.category == "hazard" for e in unit.owner.briefing.pending)


def test_retention_prioritizes_loss_and_counts_omissions():
    game = setup()
    initialize_campaign(game)
    player = game.players[0]
    begin_window(game, player)
    record(game, player, "loss", "Destroyed", subject_id=1)
    for i in range(200):
        record(game, player, "discovery", "x" * 500, subject_id=i + 2)
    finish_window(game, player)
    report = summary_view(player)
    assert report["entries"][0]["category"] == "loss"
    assert len(report["entries"]) <= MAX_ENTRIES
    assert len(json.dumps(report, ensure_ascii=False)) <= MAX_CHARACTERS
    assert len(report["entries"]) + report["omitted_count"] == 201


@pytest.mark.parametrize("acknowledged", [True, False])
def test_save_round_trip_keeps_frozen_and_pending_reports(acknowledged):
    game = setup()
    unit = ship(game)
    initialize_campaign(game)
    begin_window(game, unit.owner)
    unit.take_damage(2)
    finish_window(game, unit.owner)
    unit.owner.briefing.acknowledged = acknowledged
    record(game, game.players[1], "problem", "Pending next turn")
    before = [p.briefing.to_dict() for p in game.players]
    restored = prepare_campaign(serialize_game_state(game)).state
    assert [p.briefing.to_dict() for p in restored.players] == before


@pytest.mark.parametrize("mutation", [
    lambda b: b.update(sequence=True),
    lambda b: b.update(acknowledged="yes"),
    lambda b: b["baseline"].update(credits=float("nan")),
    lambda b: b["current"].update(from_turn=100),
    lambda b: b["current"].update(omitted_count=-1),
    lambda b: b.update(seen={"hidden": []}),
    lambda b: b.update(low_antimatter_at_turn_start={"01": True}),
    lambda b: b.update(low_antimatter_at_turn_start={"1": 1}),
])
def test_invalid_briefing_rejects_transactionally(mutation):
    game = setup()
    initialize_campaign(game)
    data = serialize_game_state(game)
    original_players = game.players
    mutation(data["players"][0]["briefing"])
    assert not deserialize_game_state(game, data)
    assert game.players is original_players


def test_observations_and_rejected_preflight_do_not_consume_or_create_reports():
    game = setup()
    unit = ship(game)
    initialize_campaign(game)
    begin_window(game, unit.owner)
    record(game, unit.owner, "problem", "Existing issue")
    finish_window(game, unit.owner)
    state = deepcopy(unit.owner.briefing.to_dict())
    first = build_observation(game, unit.owner)
    first["turn_summary"]["entries"].clear()
    second = build_observation(game, unit.owner)
    assert second["turn_summary"]["entries"]
    result = CommandGateway(game).apply_batch(unit.owner, CommandBatch((Command(type="attack", unit_ids=(unit.id,), target_id=999),)))
    assert not result.accepted
    assert unit.owner.briefing.to_dict() == state
    assert state_from_dict(state).to_dict() == state


def test_revealed_mines_and_disabled_operations_are_reported():
    from domain.minefields import Minefield
    game = setup()
    unit = ship(game)
    field = Minefield(game.players[1], Position(100, 0), (0, 0), "Sol")
    game.galaxy.systems["Sol"].hexes[(0, 0)].minefields.append(field)
    initialize_campaign(game)
    begin_window(game, unit.owner)
    field.reveal_to(unit.owner)
    unit.is_disabled = True
    TurnProcessor(game)._process_movement(unit.owner)
    refresh_discoveries(game)
    assert any(e.category == "problem" for e in unit.owner.briefing.pending)
    assert any(e.subject_id == field.id and e.category == "discovery" for e in unit.owner.briefing.pending)


def test_refit_success_has_one_personal_completion():
    from unit_components.constructor import Constructor
    game = setup()
    builder, target = ship(game), ship(game, name="Refit target")
    target.antimatter_component.max_capacity = 200
    constructor = Constructor(builder)
    builder.add_component(constructor)
    initialize_campaign(game)
    begin_window(game, builder.owner)
    assert constructor.start_refit(target, "ADD", "Engines", {"speed": 100})
    constructor.finish_refit(game.galaxy)
    constructor.finish_refit(game.galaxy)
    assert target.engines_component is not None
    assert len([e for e in builder.owner.briefing.pending if e.detail == "Refit completed"]) == 1


def test_deployable_damage_and_destruction_are_visible_but_cleanup_is_not_a_loss():
    from domain.deployables import Deployable
    game = setup()
    owner = game.players[0]
    ship(game)
    sector = game.galaxy.systems["Sol"].hexes[(0, 0)]
    cache = Deployable(owner, Position(100, 0), (0, 0), "Sol", "ghost_fleet", 900, game.galaxy)
    recovered = Deployable(owner, Position(200, 0), (0, 0), "Sol", "ghost_fleet", 900, game.galaxy)
    sector.deployables.extend([cache, recovered])
    initialize_campaign(game)
    begin_window(game, owner)
    cache.take_damage(999, cause="plasma")
    recovered.destroy(reason="cleanup")
    assert any(e.category == "hazard" and e.subject_id == cache.id for e in owner.briefing.pending)
    assert [e.subject_id for e in owner.briefing.pending if e.category == "friendly_and_allied_losses"] == [cache.id]


@pytest.mark.parametrize("field,value", [("event_id", 900), ("category", []), ("hex_coord", [True, 0]), ("amount", -1), ("turn", 999)])
def test_invalid_event_payload_is_rejected(field, value):
    game = setup()
    initialize_campaign(game)
    player = game.players[0]
    begin_window(game, player)
    record(game, player, "problem", "Existing issue")
    finish_window(game, player)
    raw = player.briefing.to_dict()
    raw["current"]["entries"][0][field] = value
    with pytest.raises(ValueError):
        state_from_dict(raw)


def test_population_growth_and_economy_snapshot():
    from domain.celestials import Planet, Moon
    from constants import PlanetType
    game = setup()
    p1 = game.players[0]
    p2 = game.players[1]
    system = game.galaxy.systems["Sol"]
    planet = Planet((0, 0), "Sol", planet_type=PlanetType.TERRAN)
    planet.population = 50.0
    planet.owner = p1
    moon = Moon((1, 0), "Sol")
    moon.population = 10.0
    moon.owner = p2
    system.add_celestial_body(planet)
    system.add_celestial_body(moon)

    assert economy_snapshot(game, p1)["population"] == 50.0
    assert economy_snapshot(game, p2)["population"] == 10.0

    initialize_campaign(game)
    processor = TurnProcessor(game)
    # End p1's turn
    processor.end_turn()
    # End p2's turn (triggers global end-of-round population growth and cycles back to p1)
    processor.end_turn()

    report = summary_view(p1)
    # Terran growth rate is 0.02, so 50.0 grows by 1.0 to 51.0
    assert report["economy"]["population"] == 1.0



def test_loss_section_follows_each_viewers_relationship():
    from turn_briefing import begin_window, unit_event

    game = campaign()
    victim = ship(game, 'Lost vessel')
    enemy = ship(game, 'Observer', owner=1)
    for player in game.players:
        begin_window(game, player)
    unit_event(victim, 'loss', 'Destroyed')
    assert victim.owner.briefing.pending[-1].category == 'friendly_and_allied_losses'
    entry = enemy.owner.briefing.pending[-1]
    assert entry.category == 'enemy_losses'
    assert entry.owner_name == victim.owner.name
    assert entry.to_dict()['owner_id'] == victim.owner.id


def test_briefing_reports_idle_transition_once():
    from game_ai.contracts import Command
    from tests.support.commands import issue
    from unit_components.antimatter import AntimatterStorage
    from unit_components.movement import Engines

    game = campaign()
    unit = ship(game, 'Moving ship')
    unit.add_component(Engines(unit, speed=100))
    unit.add_component(AntimatterStorage(unit, max_capacity=200))
    assert issue(game, unit.owner, Command(
        'move', (unit.id,), system_name='Sol', hex_coord=(0, 0), position=(150, 0),
    )).accepted
    for expected in (1, 0):
        begin_window(game, unit.owner)
        TurnProcessor(game).process_player_turn(unit.owner)
        finish_window(game, unit.owner)
        events = unit.owner.briefing.current.entries
        assert sum(e.detail == 'Idle after finishing orders' for e in events) == expected
        game.turn_number += 1


def test_opening_delta_keeps_planning_debits_across_save_and_resolution():
    game = setup()
    owner = game.players[0]
    owner.credits = 20000
    initialize_campaign(game)
    assert summary_view(owner)['opening_delta'] is None
    owner.credits -= 2082
    begin_window(game, owner)
    restored = prepare_campaign(serialize_game_state(game)).state
    owner = restored.players[0]
    owner.credits += 23.59125
    restored.turn_number += 1
    finish_window(restored, owner)
    report = summary_view(owner)
    assert report['economy_window'] == 'previous_end_turn_to_opening'
    assert report['economy']['credits'] == 23.59125
    assert report['opening_delta']['credits'] == -2058.40875
    owner.credits = 0
    assert summary_view(owner) == report
