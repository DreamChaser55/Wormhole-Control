from display_config import DisplayConfig
from player_controller import PlayerController
import pytest
from domain.players import Player
from domain.units import Unit
from domain.minefields import Minefield
from constants import HullSize
from geometry import Position
from constants import (
    MINEFIELD_CREDIT_COST, MINEFIELD_ANTIMATTER_COST
)
from unit_components.minelayer import MinelayerComponent
from unit_components.antimatter import AntimatterStorage
from unit_components.sensors import Sensors
from unit_orders.minelayer import LayMinefieldOrder
from unit_orders.base import OrderStatus
from visibility import VisibilityService, is_minefield_visible
from galaxy import StarSystem, Galaxy
from turn_processor import TurnProcessor
import save_manager
from unit_components.movement import Engines
from unit_orders.movement import MoveOrder
from tests.support.campaigns import campaign, ship


class MockGame:
    display_config = DisplayConfig()
    def __init__(self):
        self.campaign_id = "minefield-test"
        self.system_zoom = 1.0
        self.system_pan_offset = Position(0, 0)
        self.players = [
            Player("Player 1", (0, 0, 255), controller=PlayerController.HUMAN),
            Player("Player 2", (255, 0, 0), controller=PlayerController.OPENAI)
        ]
        self.current_player_index = 0
        self.turn_number = 1
        self.view_mode = "system"
        self.galaxy = Galaxy()
        sys1 = StarSystem("Sol", Position(100.0, 100.0), radius=3)
        self.galaxy.systems["Sol"] = sys1
        self.current_system_name = "Sol"
        self.current_sector_coord = (0, 0)
        self.visibility_snapshot = None
        self.selected_objects = []

    def deselect_object(self, obj):
        if obj in self.selected_objects:
            self.selected_objects.remove(obj)

    def is_minefield_visible(self, mf):
        return True

    def is_unit_visible(self, u):
        return True


def test_minelayer_component_and_resource_cost():
    game = MockGame()
    player1 = game.players[0]
    player1.credits = 3000.0
    system = game.galaxy.systems["Sol"]

    unit = Unit(owner=player1, position=Position(100.0, 100.0), in_hex=(0, 0), in_system="Sol", name="Minelayer Ship", hull_size=HullSize.MEDIUM, game=game)
    unit.antimatter_component.current_amount = 300.0
    
    minelayer = MinelayerComponent(unit)
    unit.add_component(minelayer)

    # Test checking capacity & resource availability
    can_lay, reason = minelayer.can_lay_mine(game.galaxy, "Sol", (0, 0))
    assert can_lay is True

    # Lay first minefield
    mf1 = minelayer.deploy_mine(game.galaxy, "Sol", (0, 0), Position(100.0, 100.0))
    assert mf1 is not None
    assert isinstance(mf1, Minefield)
    assert len(system.hexes[(0, 0)].minefields) == 1
    assert player1.credits == 3000.0 - MINEFIELD_CREDIT_COST
    assert unit.antimatter_component.current_amount == 300.0 - MINEFIELD_ANTIMATTER_COST

    # Lay until limit (MAX_MINEFIELDS_PER_HEX = 8)
    for i in range(2, 9):
        mf = minelayer.deploy_mine(game.galaxy, "Sol", (0, 0), Position(100.0 + i * 10, 100.0))
        assert mf is not None
    assert len(system.hexes[(0, 0)].minefields) == 8

    # Attempting to lay a 9th minefield should be rejected due to MAX_MINEFIELDS_PER_HEX = 8
    can_lay, reason = minelayer.can_lay_mine(game.galaxy, "Sol", (0, 0))
    assert can_lay is False
    assert "limit" in reason.lower()

    mf9 = minelayer.deploy_mine(game.galaxy, "Sol", (0, 0), Position(190.0, 100.0))
    assert mf9 is None


def test_lay_minefield_order():
    game = MockGame()
    player1 = game.players[0]
    player1.credits = 500.0
    
    unit = Unit(owner=player1, position=Position(0.0, 0.0), in_hex=(0, 0), in_system="Sol", name="Minelayer Ship", hull_size=HullSize.MEDIUM, game=game)
    unit.antimatter_component.current_amount = 50.0
    unit.add_component(MinelayerComponent(unit))

    order = LayMinefieldOrder(unit)
    status = order.execute(game.galaxy)

    assert status == OrderStatus.COMPLETED
    hex_obj = game.galaxy.systems["Sol"].hexes[(0, 0)]
    assert len(hex_obj.minefields) == 1
    assert hex_obj.minefields[0].owner == player1


def test_minefield_stealth_and_visibility():
    game = MockGame()
    p1, p2 = game.players[0], game.players[1]
    
    # Place P1 minefield
    mf = Minefield(owner=p1, position=Position(0.0, 0.0), in_hex=(0, 0), in_system="Sol")
    game.galaxy.systems["Sol"].hexes[(0, 0)].add_minefield(mf)

    # Place P2 enemy sensor ship in same hex with short range sensors
    enemy_scout = Unit(owner=p2, position=Position(10.0, 10.0), in_hex=(0, 0), in_system="Sol", name="Enemy Scout", hull_size=HullSize.SMALL, game=game)
    enemy_scout.add_component(Sensors(enemy_scout, short_range_radius=5000.0, long_range_hexes=2))
    game.galaxy.systems["Sol"].hexes[(0, 0)].add_unit(enemy_scout)

    # Compute visibility snapshot for P2
    snapshot_p2 = VisibilityService.compute(game.galaxy, p2)

    # P2 snapshot should NOT see P1 minefield
    assert is_minefield_visible(snapshot_p2, mf) is False

    # P1 snapshot should see P1 minefield
    snapshot_p1 = VisibilityService.compute(game.galaxy, p1)
    assert is_minefield_visible(snapshot_p1, mf) is True


def test_minefield_contact_detonation():
    game = MockGame()
    p1, p2 = game.players[0], game.players[1]
    tp = TurnProcessor(game)

    system = game.galaxy.systems["Sol"]

    # Place minefield owned by P1
    mf = Minefield(owner=p1, position=Position(100.0, 100.0), in_hex=(0, 0), in_system="Sol", mines_remaining=1, mine_damage=40.0, detonation_radius=250.0)
    system.hexes[(0, 0)].add_minefield(mf)

    # Place enemy unit inside detonation radius
    enemy_unit = Unit(owner=p2, position=Position(120.0, 100.0), in_hex=(0, 0), in_system="Sol", name="Enemy Cruiser", hull_size=HullSize.MEDIUM, game=game)
    system.hexes[(0, 0)].add_unit(enemy_unit)
    initial_hp = enemy_unit.current_hit_points

    # Trigger turn processing detonations
    tp._process_minefield_detonations(p2)

    # Enemy unit should have taken damage
    assert enemy_unit.current_hit_points < initial_hp
    # Minefield had 1 mine; after detonation it should be depleted and removed
    assert len(system.hexes[(0, 0)].minefields) == 0


def test_minefield_save_and_load():
    game = MockGame()
    p1 = game.players[0]

    system = game.galaxy.systems["Sol"]
    mf = Minefield(owner=p1, position=Position(150.0, 200.0), in_hex=(1, 1), in_system="Sol", mines_remaining=4, mine_damage=45.0)
    system.hexes[(1, 1)].add_minefield(mf)

    minelayer_unit = Unit(owner=p1, position=Position(150.0, 200.0), in_hex=(1, 1), in_system="Sol", name="Minelayer Ship", hull_size=HullSize.LARGE, game=game)
    minelayer_unit.add_component(MinelayerComponent(minelayer_unit))
    system.hexes[(1, 1)].add_unit(minelayer_unit)

    # Serialize game state
    state_dict = save_manager.serialize_game_state(game)

    # Deserialize game state
    players_by_id = {p.id: p for p in game.players}
    restored_galaxy = save_manager.deserialize_galaxy(state_dict["galaxy"], players_by_id, game)

    restored_hex = restored_galaxy.systems["Sol"].hexes[(1, 1)]
    assert len(restored_hex.minefields) == 1
    restored_mf = restored_hex.minefields[0]

    assert restored_mf.owner.id == p1.id
    assert restored_mf.position.x == 150.0
    assert restored_mf.position.y == 200.0
    assert restored_mf.mines_remaining == 4
    assert restored_mf.mine_damage == 45.0


def test_gui_lay_minefield_action():
    from events import EventBus
    from order_system import OrderSystem

    game = MockGame()
    game.event_bus = EventBus()
    game.order_system = OrderSystem(game, game.event_bus)
    game.sidebar_needs_update = False

    p1 = game.players[0]
    p1.credits = 1000.0

    unit = Unit(owner=p1, position=Position(100.0, 100.0), in_hex=(0, 0), in_system="Sol", name="Minelayer Ship", hull_size=HullSize.MEDIUM, game=game)
    unit.antimatter_component.current_amount = 50.0
    unit.add_component(MinelayerComponent(unit))
    game.galaxy.systems["Sol"].hexes[(0, 0)].add_unit(unit)

    from game import Game
    Game.handle_gui_action(game, {'action': 'lay_minefield', 'unit_id': unit.id, 'shift_pressed': False})


    # Verify order was queued and executed for unit, creating a minefield
    assert len(game.galaxy.systems["Sol"].hexes[(0, 0)].minefields) == 1
    assert p1.credits == 1000.0 - MINEFIELD_CREDIT_COST


def test_minefield_subtypes_targeting():
    from unit_components.enums import MinefieldType
    game = MockGame()
    p1, p2 = game.players[0], game.players[1]
    tp = TurnProcessor(game)
    system = game.galaxy.systems["Sol"]

    # 1. Anti-ship minefield
    anti_ship_mf = Minefield(
        owner=p1, position=Position(100.0, 100.0), in_hex=(0, 0), in_system="Sol",
        mines_remaining=2, mine_damage=40.0, detonation_radius=250.0,
        minefield_type=MinefieldType.ANTI_SHIP
    )
    system.hexes[(0, 0)].add_minefield(anti_ship_mf)

    # Place enemy strikecraft wing near anti-ship minefield
    strikecraft_wing = Unit(
        owner=p2, position=Position(110.0, 100.0), in_hex=(0, 0), in_system="Sol",
        name="Enemy Fighter Wing", hull_size=HullSize.STRIKECRAFT_WING, game=game
    )
    system.hexes[(0, 0)].add_unit(strikecraft_wing)

    # Process detonations -> Anti-ship minefield MUST IGNORE strikecraft wing
    tp._process_minefield_detonations(p2)
    assert strikecraft_wing.current_hit_points == strikecraft_wing.max_hit_points
    assert anti_ship_mf.mines_remaining == 2

    # Place enemy cruiser near anti-ship minefield
    cruiser = Unit(
        owner=p2, position=Position(110.0, 100.0), in_hex=(0, 0), in_system="Sol",
        name="Enemy Cruiser", hull_size=HullSize.MEDIUM, game=game
    )
    system.hexes[(0, 0)].add_unit(cruiser)

    # Process detonations -> Anti-ship minefield MUST ATTACK cruiser
    tp._process_minefield_detonations(p2)
    assert cruiser.current_hit_points < cruiser.max_hit_points
    assert anti_ship_mf.mines_remaining == 1

    # Clear hex
    system.hexes[(0, 0)].minefields.clear()
    system.hexes[(0, 0)].units.clear()

    # 2. Anti-strikecraft minefield
    anti_sc_mf = Minefield(
        owner=p1, position=Position(200.0, 200.0), in_hex=(1, 1), in_system="Sol",
        mines_remaining=2, mine_damage=40.0, detonation_radius=250.0,
        minefield_type=MinefieldType.ANTI_STRIKECRAFT
    )
    system.hexes[(1, 1)].add_minefield(anti_sc_mf)

    # Place enemy cruiser near anti-strikecraft minefield
    cruiser2 = Unit(
        owner=p2, position=Position(210.0, 200.0), in_hex=(1, 1), in_system="Sol",
        name="Enemy Battleship", hull_size=HullSize.LARGE, game=game
    )
    system.hexes[(1, 1)].add_unit(cruiser2)

    # Process detonations -> Anti-strikecraft minefield MUST IGNORE cruiser
    tp._process_minefield_detonations(p2)
    assert cruiser2.current_hit_points == cruiser2.max_hit_points
    assert anti_sc_mf.mines_remaining == 2

    # Place enemy strikecraft near anti-strikecraft minefield
    sc_wing2 = Unit(
        owner=p2, position=Position(210.0, 200.0), in_hex=(1, 1), in_system="Sol",
        name="Enemy Bomber Wing", hull_size=HullSize.STRIKECRAFT_WING, game=game
    )
    system.hexes[(1, 1)].add_unit(sc_wing2)

    # Process detonations -> Anti-strikecraft minefield MUST ATTACK strikecraft
    tp._process_minefield_detonations(p2)
    assert sc_wing2.current_hit_points < sc_wing2.max_hit_points
    assert anti_sc_mf.mines_remaining == 1


def test_minefield_subtypes_serialization():
    from unit_components.enums import MinefieldType
    game = MockGame()
    p1 = game.players[0]

    system = game.galaxy.systems["Sol"]
    mf_ship = Minefield(owner=p1, position=Position(150.0, 200.0), in_hex=(1, 1), in_system="Sol", minefield_type=MinefieldType.ANTI_SHIP)
    mf_sc = Minefield(owner=p1, position=Position(160.0, 200.0), in_hex=(1, 1), in_system="Sol", minefield_type=MinefieldType.ANTI_STRIKECRAFT)
    system.hexes[(1, 1)].add_minefield(mf_ship)
    system.hexes[(1, 1)].add_minefield(mf_sc)

    state_dict = save_manager.serialize_game_state(game)
    players_by_id = {p.id: p for p in game.players}
    restored_galaxy = save_manager.deserialize_galaxy(state_dict["galaxy"], players_by_id, game)

    restored_mfs = restored_galaxy.systems["Sol"].hexes[(1, 1)].minefields
    assert len(restored_mfs) == 2
    types = {mf.minefield_type for mf in restored_mfs}
    assert MinefieldType.ANTI_SHIP in types
    assert MinefieldType.ANTI_STRIKECRAFT in types


def test_minefield_single_circle_rendering():
    import pygame
    from unittest.mock import MagicMock, patch
    from rendering.system_renderer import SystemViewRenderer
    from rendering.sector_renderer.sector_entity_renderer import SectorEntityRenderer
    from unit_components.enums import MinefieldType

    game = MockGame()
    p1 = game.players[0]
    game.visibility = None # Spectator mode: all minefields visible
    game.screen = pygame.Surface((800, 600))
    game.overlay_surface = pygame.Surface((800, 600))
    game.camera_offset_x = 0
    game.camera_offset_y = 0
    game.zoom_level = 1.0
    game.hex_has_presence = MagicMock(return_value=False)
    game.system_view_mouse_hover_hex = None

    mf_sc = Minefield(owner=p1, position=Position(100.0, 100.0), in_hex=(0, 0), in_system="Sol", minefield_type=MinefieldType.ANTI_STRIKECRAFT)
    game.galaxy.systems["Sol"].hexes[(0, 0)].add_minefield(mf_sc)

    # 1. Test System View draws a single circle
    sys_renderer = SystemViewRenderer(game)
    with patch("rendering.system_renderer.pygame.draw.circle") as mock_draw_circle:
        sys_renderer.draw_system_view()
        circle_calls = [call for call in mock_draw_circle.call_args_list if call.args[1] == p1.color]
        assert len(circle_calls) == 1

    # 2. Test Sector View draws a single outer boundary circle
    mock_parent = MagicMock()
    mock_parent.game = game
    mock_parent.screen = pygame.Surface((800, 600))
    sector_entity_renderer = SectorEntityRenderer(mock_parent)

    with patch("pygame.draw.circle") as mock_sec_circle:
        sector_entity_renderer.draw_minefield(mf_sc, Position(400, 300), 200.0)
        circle_calls = [call for call in mock_sec_circle.call_args_list if call.args[1] == p1.color]
        # Anti-Strikecraft uses polygon diamonds for dots, so only the 1 boundary circle is drawn
        assert len(circle_calls) == 1


def test_galaxy_and_system_remove_minefield():
    galaxy = Galaxy(num_systems=0)
    sys = StarSystem("Vega", Position(0, 0), radius=2)
    galaxy.systems["Vega"] = sys
    player = Player("Tester", (0, 255, 0))

    mf = Minefield(owner=player, position=Position(10.0, 10.0), in_hex=(1, 0), in_system="Vega")
    sys.hexes[(1, 0)].add_minefield(mf)
    assert mf in sys.hexes[(1, 0)].minefields
    assert galaxy.get_minefield_by_id(mf.id) == mf

    # Test removing via galaxy
    removed = galaxy.remove_minefield(mf)
    assert removed is True
    assert mf not in sys.hexes[(1, 0)].minefields
    assert galaxy.get_minefield_by_id(mf.id) is None

    # Removing again should return False
    assert galaxy.remove_minefield(mf) is False


def test_remove_minefield_via_game_action():
    from game_actions import handle_gui_action
    game = MockGame()
    player = game.players[0]
    sys = game.galaxy.systems["Sol"]
    hex_obj = sys.hexes[(0, 0)]

    mf = Minefield(owner=player, position=Position(50.0, 50.0), in_hex=(0, 0), in_system="Sol")
    hex_obj.add_minefield(mf)
    game.selected_objects = [mf]
    game.sidebar_needs_update = False

    handle_gui_action(game, {'action': 'remove_minefield', 'minefield_id': mf.id})

    assert mf not in hex_obj.minefields
    assert mf not in game.selected_objects
    assert game.sidebar_needs_update is True


@pytest.mark.parametrize('players', [2, 3, 6])
@pytest.mark.parametrize('moving', [False, True])
def test_mine_damage_once_per_owner_turn(players, moving):
    game = campaign()
    game.players = [Player(str(i), (10, 20, 30), team_id=i+1) for i in range(players)]
    victim = ship(game, owner=0)
    victim.position = Position(0, 0)
    field = Minefield(game.players[1], Position(0, 0), (0, 0), 'Sol', mines_remaining=20, mine_damage=20)
    game.galaxy.systems['Sol'].hexes[(0, 0)].minefields.append(field)
    processor = TurnProcessor(game)
    if moving:
        victim.position = Position(1000, 0)
        processor._process_movement = lambda player: setattr(victim, 'position', Position(0, 0)) if player is victim.owner else None
    else:
        processor._process_movement = lambda player: None
    hp = victim.current_hit_points
    for _ in range(2):
        for player in game.players:
            processor.process_player_turn(player)
    assert hp - victim.current_hit_points == 40
    assert field.mines_remaining == 18


def test_mines_overlap_alliances_and_stored_units(atmosphere):
    from unit_components.hangar import HangarComponent
    game, giant, hidden = atmosphere
    victim = ship(game, hull=HullSize.HUGE)
    carrier = ship(game, name='carrier')
    carrier.position = Position(1500, 0)
    docked = ship(game, name='docked', hull=HullSize.TINY)
    carrier.add_component(HangarComponent(carrier, max_slots=1))
    assert carrier.hangar_component.dock(docked, game.galaxy)
    assert giant.hide_unit(hidden, game.galaxy)
    hidden_hp, docked_hp, victim_hp = hidden.current_hit_points, docked.current_hit_points, victim.current_hit_points
    sector = game.galaxy.systems['Sol'].hexes[(0, 0)]
    hostile = [Minefield(game.players[1], Position(0, 0), (0, 0), 'Sol', mines_remaining=5, mine_damage=20) for _ in range(2)]
    ally = Player('Ally', (20, 30, 40), team_id=victim.owner.team_id)
    friendly = Minefield(ally, Position(0, 0), (0, 0), 'Sol', mines_remaining=5)
    sector.minefields.extend([*hostile, friendly])
    TurnProcessor(game)._process_minefield_detonations(victim.owner)
    assert victim.current_hit_points == victim_hp - 40
    assert [field.mines_remaining for field in sector.minefields] == [4, 4, 5]
    assert hidden.current_hit_points == hidden_hp and docked.current_hit_points == docked_hp


def test_mine_crossing_without_final_contact_and_lethal_overlap():
    game = campaign()
    victim = ship(game, hull=HullSize.TINY)
    sector = game.galaxy.systems['Sol'].hexes[(0, 0)]
    fields = [Minefield(game.players[1], Position(0, 0), (0, 0), 'Sol', mines_remaining=2, mine_damage=10000) for _ in range(2)]
    sector.minefields.extend(fields)
    victim.position = Position(-1000, 0)
    victim.add_component(Engines(victim, speed=2000))
    victim.add_component(AntimatterStorage(victim, max_capacity=1000))
    victim.antimatter_component.current_amount = 1000
    victim.commander_component.add_order(MoveOrder(victim, {
        'destination_system_name': 'Sol', 'destination_hex_coord': (0, 0),
        'destination_position': Position(1000, 0)}))
    processor = TurnProcessor(game)
    # The complete engine movement crosses the field but ends outside it.
    processor._process_movement(victim.owner)
    assert victim.position == Position(1000, 0)
    processor._process_minefield_detonations(victim.owner)
    assert [field.mines_remaining for field in fields] == [2, 2]
    victim.position = Position(0, 0)
    processor._process_minefield_detonations(victim.owner)
    assert victim.current_hit_points == 0 and victim not in sector.units
    assert [field.mines_remaining for field in fields] == [1, 2]


def test_mine_options_preflight_and_safe_terminal_reasons():
    from tests.support.campaigns import campaign, ship
    from tests.support.commands import issue
    from game_ai.contracts import Command
    from game_ai.observation import build_observation
    game = campaign()
    game.galaxy.game = game
    unit = ship(game)
    unit.add_component(MinelayerComponent(unit))
    unit.owner.credits = 3000
    tank = unit.antimatter_component
    tank.current_amount = 8
    sector = game.galaxy.systems['Sol'].hexes[(0, 0)]
    command = Command('lay_minefield', (unit.id,))
    def view():
        return build_observation(game, unit.owner)['units'][0]
    quote = view()['command_options']['lay_minefield']
    assert quote['shortfall']['antimatter'] == MINEFIELD_ANTIMATTER_COST - 8
    assert 'lay_minefield' not in view()['legal_commands']
    assert issue(game, unit.owner, command).errors[0].code == 'insufficient_antimatter'
    unit.commander_component.add_order(LayMinefieldOrder(unit))
    assert unit.owner.order_history[-1]['reason'] == 'insufficient_antimatter'
    tank.current_amount = 50
    for _ in range(8):
        sector.add_minefield(Minefield(game.players[1], Position(0, 0), (0, 0), 'Sol'))
    assert view()['command_options']['lay_minefield']['visible_fields'] == 0
    assert issue(game, unit.owner, command).accepted
    assert unit.owner.order_history[-1]['reason'] == 'deployment_unavailable'
    for field in sector.minefields:
        field.reveal_to(unit.owner)
    assert issue(game, unit.owner, command).errors[0].code == 'sector_minefield_limit'
    unit.commander_component.clear_explicit_orders()
    unit.commander_component.add_order(LayMinefieldOrder(unit))
    assert unit.owner.order_history[-1]['reason'] == 'sector_minefield_limit'
    assert unit.owner.credits == 3000 and tank.current_amount == 50
    # A queued deployment behind travel is checked in its arrival sector.
    from unit_components.movement import Engines
    unit.add_component(Engines(unit, speed=100))
    move = Command('move', (unit.id,), system_name='Sol', hex_coord=(0, 0), position=(600, 0))
    assert issue(game, unit.owner, move, Command('lay_minefield', (unit.id,), queue=True)).accepted
    tank.current_amount = 8
    unit.commander_component.cancel_order(unit.commander_component.current_order.local_order_id)
    assert unit.owner.order_history[-1]['reason'] == 'insufficient_antimatter'
