"""Playback through actual owner turns, sampled without sleeps or a provider."""
from unittest.mock import Mock

import pygame
import pygame_gui
import pytest

from display_config import DisplayConfig
from game_actions.turn_playback import planning_effects
from geometry import Position
from gui.turn_briefing_window import is_open
from player_controller import PlayerController
from rendering.turn_animation import sector_icons
from rendering.turn_symbols import AMBER
from rendering.turn_scene import Camera, Scene, Timeline
from tests.support.assaults import action, issue, phase, vessel, world
from tests.support.campaigns import campaign, ship
from tests.support.pygame_runtime import drain_events
from turn_briefing import initialize_campaign, finish_window
from turn_effects import Effect, Marker, Phase, Recorder
from unit_components.movement import Engines
from unit_components.enums import TurretType
from unit_components.weapons import Turret, Weapons
from unit_orders.base import OrderStatus
from unit_orders.combat import AttackOrder
from unit_orders.movement import ReachWaypointOrder


@pytest.fixture
def battle(game_factory, request):
    game = game_factory(display_config=DisplayConfig(*getattr(request, 'param', (1280, 720)), False))
    for key, value in vars(campaign()).items():
        if key != 'display_config':
            setattr(game, key, value)
    game.galaxy.game = game
    attacker = ship(game, 'Vanguard')
    attacker.position = Position(-1300, 0)
    attacker.add_component(Engines(attacker, speed=600))
    attacker.sensors_component.short_range_radius = 4000
    target = ship(game, 'Target', owner=1)
    target.position = Position(1200, 0)
    initialize_campaign(game)
    finish_window(game, game.current_player)
    game.gui.show_game_ui()
    game.recompute_visibility()
    game.turn_playback.clock = Mock(return_value=10.)
    drain_events()
    return game, attacker, target


def move(unit, x, sector=(0, 0)):
    unit.commander_component.clear_explicit_orders()
    order = ReachWaypointOrder(unit, {'destination_system_name': 'Sol',
        'destination_hex_coord': sector, 'destination_position': Position(x, 0)})
    unit.commander_component.add_order(order)
    assert order.status == OrderStatus.IN_PROGRESS


def fire(unit, target, weapons, reach=3000):
    component = Weapons(unit)
    for kind in weapons:
        component.add_turret(Turret(kind, 10, reach, 2, unit))
    unit.add_component(component)
    order = AttackOrder(unit, {'target_unit_id': target.id})
    unit.commander_component.add_order(order)
    assert order.status == OrderStatus.IN_PROGRESS


def key(code):
    return pygame.event.Event(pygame.KEYDOWN, key=code, mod=0, unicode='')


def sample(game, t):
    timeline = game.turn_playback.timeline
    stage, progress = timeline.sample(t)
    actions = stage.actions(progress)
    return {i.marker.id: i.point for i in sector_icons(timeline.scene.camera, stage.markers, actions)}


@pytest.mark.parametrize('button', [True, False])
def test_one_turn_one_ship_and_private_handoff(battle, monkeypatch, button):
    game, actor, target = battle
    move(actor, -700)
    hidden = ship(game, 'Confidential', owner=1)
    hidden.position = Position(4000, 0)
    call = Mock(wraps=game.turn_processor.end_turn)
    monkeypatch.setattr(game.turn_processor, 'end_turn', call)
    if button:
        pygame.event.post(pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, ui_element=game.gui.end_turn_button))
    else:
        pygame.event.post(key(pygame.K_e))
    game.handle_input(.01)
    assert game.current_player is target.owner and call.call_count == 1
    assert actor.position == Position(-700, 0)
    playback = game.turn_playback
    assert playback.active and playback.timeline.seconds == 1
    assert game._turn_effects is None
    assert hidden.id not in playback.timeline.scene.markers
    assert sample(game, 0)[actor.id] == (546, 360)
    assert sample(game, .5)[actor.id] == (568, 360)
    assert sample(game, .999)[actor.id] == (589, 360)
    gui_draw = Mock()
    monkeypatch.setattr(game.gui, 'draw', gui_draw)
    playback.clock.return_value = 200
    game.draw()
    assert playback.started == 200 and not gui_draw.called
    playback.clock.return_value = 200.5
    game.draw()
    assert not gui_draw.called and playback.active
    if button:
        playback.clock.return_value = 202
        game.draw()
        assert gui_draw.called
    else:
        from gui.turn_briefing_window import show_briefing
        show_briefing(game.gui, game.current_player, automatic=False)
        for event in (key(pygame.K_g), key(pygame.K_e), key(pygame.K_RETURN),
                      key(pygame.K_e), key(pygame.K_RETURN)):
            pygame.event.post(event)
        game.handle_input(.01)
        assert is_open(game.gui) and game.view_mode == 'sector'
    assert not playback.active and call.call_count == 1


@pytest.mark.parametrize('hp,expected', [(400, 2), (5, 1)])
def test_fire_spends_only_real_fuel_and_delays_loss(battle, hp, expected):
    game, unit, target = battle
    fire(unit, target, [TurretType.MISSILE, TurretType.BEAM, TurretType.MASS_DRIVER])
    unit.antimatter_component.current_amount = 2.5
    target.current_hit_points = hp
    game.end_turn()
    timeline = game.turn_playback.timeline
    assert timeline.seconds == .8
    tracks = timeline.stages[0].tracks
    assert len(tracks) == expected
    assert tracks[0].event.destroyed == (hp == 5)
    assert target.id in sample(game, .5)
    assert (target.id in sample(game, .7)) == (hp != 5)
    for delta in (0, .1, .31, .62, .78):
        game.turn_playback.clock.return_value = 10 + delta
        game.draw()
        assert game.turn_playback.active
    if hp == 5:
        assert game.turn_playback.notices and not game.defeat_notice[1]
        pygame.event.post(key(pygame.K_RETURN))
        game.handle_input(.01)
        assert game.defeat_notice[1] == (target.owner.name,)


def test_pursuit_and_parallel_mixed_volley(battle):
    game, unit, target = battle
    fire(unit, target, list(TurretType), reach=2000)
    other = ship(game)
    other.add_component(Engines(other, speed=100))
    move(other, 200)
    game.end_turn()
    timeline = game.turn_playback.timeline
    assert timeline.seconds == pytest.approx(1.8)
    travel, volley = timeline.stages
    assert len(travel.tracks) == 2 and travel.phase == Phase.TRAVEL
    assert {t.event.kind for t in volley.tracks} == {'mass_driver', 'missile', 'beam'}
    assert all(t.event.start.x == unit.position.x != -1300 for t in volley.tracks)
    assert all(t.progress(.5) == .5 for t in travel.tracks + volley.tracks)
    for delta in (0, .5, 1.1, 1.29, 1.63):
        game.turn_playback.clock.return_value = 10 + delta
        game.draw()
        assert game.turn_playback.active


@pytest.mark.parametrize('mode', ['system', 'galaxy'])
def test_scale_and_camera_locked_while_playing(battle, mode):
    game, actor, target = battle
    game.view_mode = mode
    game.galaxy.systems['Sol'].position = Position(1280, 720)
    setattr(game, mode + '_zoom', 1.4)
    setattr(game, mode + '_pan_offset', Position(30, 20))
    fire(actor, target, [TurretType.BEAM])
    game.end_turn()
    playback = game.turn_playback
    assert playback.active and playback.timeline.seconds == .8
    scene = playback.timeline.scene
    center = scene.camera.point(Marker.copy(target))
    assert scene.camera.rect.collidepoint(center)
    game.draw()
    game.update(.1)
    playback.clock.return_value += .4
    game.draw()
    assert getattr(game, mode + '_zoom') == 1.4
    assert getattr(game, mode + '_pan_offset') == Position(30, 20)
    assert playback.active and game.screen.get_clip() == game.screen.get_rect()
    assert any(game.screen.get_at((center[0]+r, center[1]))[:3] == AMBER
               for r in range(14, 26))


def test_offscreen_and_empty_phases_have_no_delay(battle):
    game, unit, target = battle
    game.sector_pan_offset = Position(1100, 0)
    move(unit, -700)
    game.end_turn()
    assert not game.turn_playback.active
    game.end_turn()
    assert not game.turn_playback.active


def test_crossing_path_and_independent_jump_ends(battle):
    game, actor, target = battle
    game.sector_zoom = 10
    camera = Camera(game)
    a, b = Marker.copy(actor), Marker.copy(target)
    assert not camera.contains(a) and not camera.contains(b)
    assert camera.shows(Effect(Phase.VOLLEY, 'missile', a, b))
    assert camera.shows(Effect(Phase.TRAVEL, 'move', a, b))
    assert not camera.shows(Effect(Phase.TRAVEL, 'jump', a, b))
    target.position = Position(0, 0)
    assert camera.shows(Effect(Phase.TRAVEL, 'jump', a, Marker.copy(target)))
    game.view_mode = 'galaxy'
    assert not Camera(game).shows(Effect(Phase.TRAVEL, 'jump', a, b))


@pytest.mark.parametrize('sector', [(0, 0), (1, 0)])
def test_jump_only_draws_the_current_sector(battle, sector):
    from unit_components.movement import Hyperdrive
    from unit_components.enums import HyperdriveType
    game, actor, _ = battle
    actor.add_component(Hyperdrive(actor, drive_type=HyperdriveType.ADVANCED, jump_range=4))
    move(actor, 1000, (1, 0))
    game.current_sector_coord = sector
    game.end_turn()
    assert actor.in_hex == (1, 0)
    timeline = game.turn_playback.timeline
    event = timeline.stages[0].tracks[0].event
    assert event.kind == 'jump' and event.start.sector == (0, 0) and event.end.sector == (1, 0)
    assert timeline.seconds == .4
    assert (actor.id in sample(game, 0.)) == (sector == (0, 0))
    assert actor.id in sample(game, .2)
    game.draw()
    game.turn_playback.clock.return_value += .25
    game.draw()
    assert game.turn_playback.active


def test_wormhole_map_only_marks_systems_within_the_viewport(battle):
    game, unit, _ = battle
    game.view_mode = 'galaxy'
    game.galaxy.systems['Sol'].position = Position(640, 720)
    game.galaxy.systems['Beta'].position = Position(1920, 720)
    recorder = Recorder(game, game.current_player)
    scene = Scene.capture(game, recorder)
    a = Marker.copy(unit)
    other = ship(game, system='Beta')
    b = Marker.copy(other)
    recorder.add('wormhole', a, b)
    timeline = Timeline(scene, recorder)
    from rendering.turn_animation import draw_turn
    for t, marker in ((.2, a), (.6, b)):
        assert draw_turn(game.screen, timeline, t)
        x, y = scene.camera.point(marker)
        assert any(game.screen.get_at((x+r, y))[:3] != scene.background.get_at((x+r, y))[:3]
                   for r in range(14, 20))


def test_hidden_source_does_not_contribute_geometry_or_intel(battle):
    from tactical_abilities import combat_hit
    game, actor, hidden = battle
    actor.sensors_component.short_range_radius = 20
    before = dict(actor.owner.sector_intel)
    with planning_effects(game):
        combat_hit(actor, 5, TurretType.MASS_DRIVER, attacker=hidden, effect_kind='flak')
        combat_hit(hidden, 5, TurretType.BEAM, attacker=actor)
    (_, visible), = game.turn_playback.immediate
    assert visible.kind == 'flak' and visible.start is None and visible.end.id == actor.id
    assert hidden.name not in repr(visible)
    assert actor.owner.sector_intel == before


def test_hidden_impacts_are_local_and_share_one_light(battle, monkeypatch):
    from rendering import turn_animation
    game, actor, _ = battle
    camera = Camera(game)
    victim = Marker.copy(actor)
    point = camera.point(victim)
    hits = [(Effect(Phase.VOLLEY, 'beam', None, victim), .12) for _ in range(49)]
    glow = Mock(wraps=turn_animation._glow)
    monkeypatch.setattr(turn_animation, '_glow', glow)
    surface = pygame.Surface(game.screen.get_size())
    turn_animation.draw_actions(surface, camera, hits, None)
    assert glow.call_count == 1 and glow.call_args.args[1] == point
    lit = pygame.mask.from_threshold(surface, (0, 0, 0), (1, 1, 1, 255))
    lit.invert()
    bounds = pygame.Rect(0, 0, 56, 56)
    bounds.center = point
    assert lit.count() and all(bounds.contains(rect) for rect in lit.get_bounding_rects())
    assert turn_animation._falloff.cache_info().currsize <= 96


def test_lethal_mine_prevents_volley_and_unrelated_removal_has_no_blast(battle):
    from domain.minefields import Minefield
    game, unit, target = battle
    game.galaxy.systems['Sol'].hexes[(0, 0)].minefields.append(
        Minefield(target.owner, unit.position, unit.in_hex, unit.in_system, mine_damage=10000))
    fire(unit, target, [TurretType.BEAM])
    spare = ship(game)
    with planning_effects(game):
        spare.remove_for_dismantling()
    assert not game.turn_playback.immediate
    game.end_turn()
    stage, = game.turn_playback.timeline.stages
    track, = stage.tracks
    assert stage.phase == Phase.MINES and track.event.kind == 'mine' and track.event.destroyed
    assert unit.id not in sample(game, .3)
    assert game._turn_effects is None


def test_immediate_microjump_stays_interactive_and_does_not_repeat(battle):
    from unit_components.abilities import AbilityComponent
    from unit_components.enums import AbilityType, HyperdriveType
    from unit_components.movement import Hyperdrive
    from unit_orders.abilities import UseAbilityOrder
    game, actor, _ = battle
    actor.add_component(Hyperdrive(actor, drive_type=HyperdriveType.BASIC, jump_range=3))
    actor.add_component(AbilityComponent(actor, [AbilityType.MICROJUMP]))
    order = UseAbilityOrder(actor, {'ability_type': 'microjump', 'target_position': Position(0, 0),
                                   'target_system_name': 'Sol', 'target_hex_coord': (0, 0)})
    with planning_effects(game):
        actor.commander_component.add_order(order)
    assert order.status == OrderStatus.COMPLETED
    assert not game.is_ai_input_locked() and not game.turn_playback.active
    assert len(game.turn_playback.immediate) == 1
    game.draw()
    move(actor, 500)
    game.end_turn()
    assert not game.turn_playback.immediate
    track, = game.turn_playback.timeline.stages[0].tracks
    assert track.event.kind == 'move' and track.event.start.x == 0


def test_live_carrier_launch_then_move_and_failed_launch(battle, monkeypatch):
    from constants import HullSize
    from unit_components.hangar import HangarComponent
    game, carrier, _ = battle
    craft = ship(game, hull=HullSize.TINY)
    craft.add_component(Engines(craft, speed=200))
    bay = HangarComponent(carrier, max_slots=1)
    carrier.add_component(bay)
    assert bay.dock(craft, game.galaxy)
    action = {'action': 'deploy_ship', 'carrier_id': carrier.id, 'docked_unit_id': craft.id}
    with monkeypatch.context() as context:
        context.setattr('unit_components.hangar.find_deployment_position', lambda *args: None)
        game.handle_gui_action(action)
    assert craft in bay.docked_units and not game.turn_playback.immediate
    carrier.commander_component.clear_explicit_orders()
    game.handle_gui_action(action)
    assert craft not in bay.docked_units and len(game.turn_playback.immediate) == 1
    _, effect = game.turn_playback.immediate[0]
    assert effect.kind == 'launch' and effect.end.id == craft.id
    game.draw()
    move(craft, 0)
    game.end_turn()
    track, = game.turn_playback.timeline.stages[0].tracks
    assert track.event.kind == 'move' and track.event.start == effect.end


def test_quit_and_ai_delay_during_playback(battle, monkeypatch):
    game, unit, target = battle
    target.owner.controller = PlayerController.OPENAI
    start = Mock(return_value=True)
    monkeypatch.setattr(game.ai_coordinator, 'start_current_turn', start)
    ticks = Mock(return_value=100)
    monkeypatch.setattr('pygame.time.get_ticks', ticks)
    move(unit, -700)
    game.end_turn()
    assert game.pending_ai_turn_end_time == 600
    ticks.return_value = 2000
    game.update(.1)
    assert not start.called
    pygame.event.post(key(pygame.K_RETURN))
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    game.handle_input(.01)
    assert not game.is_running
    game.update(.1)
    start.assert_called_once()


def test_codex_can_advance_and_does_not_replace_the_human_clip(battle):
    game, unit, target = battle
    target.owner.controller = PlayerController.CODEX
    move(unit, -700)
    game.end_turn()
    assert game.control_service._public_state()['codex_ready']
    timeline = game.turn_playback.timeline
    assert timeline is not None
    game.end_turn()
    assert game.current_player is unit.owner and game.turn_playback.timeline is timeline
    game.turn_playback.finish()
    assert game.current_player is unit.owner and not game.turn_playback.active


def test_drawing_failure_releases_input_without_replay(battle, monkeypatch):
    game, unit, _ = battle
    move(unit, -700)
    game.end_turn()
    monkeypatch.setattr('rendering.turn_animation.draw_turn', Mock(side_effect=RuntimeError('test')))
    game.draw()
    assert not game.turn_playback.active and game.current_player_index == 1
    assert not game.is_ai_input_locked() and unit.position == Position(-700, 0)


@pytest.mark.parametrize('affordable', [True, False])
def test_record_clipped_travel_after_payment_even_on_failed_order(affordable):
    from constants import FieldDensity
    from domain.celestials import AsteroidField
    from tests.test_movement_payment import moving_campaign
    from turn_processor import TurnProcessor
    game, actor, order, cost = moving_campaign('sublight')
    field = AsteroidField((0, 0), 'Sol', FieldDensity.HIGH)
    field.position, field.radius = Position(400, 0), 250
    game.galaxy.systems['Sol'].add_celestial_body(field)
    actor.antimatter_component.current_amount = cost if affordable else 0
    recorder = Recorder(game, actor.owner)
    TurnProcessor(game).end_turn(effects=recorder)
    if affordable:
        travel = [e for e in recorder.events if e.kind == 'move']
        assert [(e.start.x, e.end.x) for e in travel] == [(100, 149)]
        assert order.status == OrderStatus.FAILED
    else:
        assert not recorder.events and actor.position == Position(100, 0)
    assert game._turn_effects is None


@pytest.mark.parametrize('mode,kind', [('hex_jump', 'jump'), ('system_jump', 'wormhole')])
@pytest.mark.parametrize('pay', [True, False])
def test_paid_jumps_capture_both_committed_locations(mode, kind, pay):
    from tests.test_movement_payment import moving_campaign
    from turn_processor import TurnProcessor
    game, unit, _, cost = moving_campaign(mode)
    unit.antimatter_component.current_amount = cost if pay else 0
    recorder = Recorder(game, unit.owner)
    TurnProcessor(game).end_turn(effects=recorder)
    if pay:
        jump, = recorder.events
        assert jump.kind == kind and jump.start.system == 'Sol' and jump.start.x == 100
        assert jump.end == Marker.copy(unit)
    else:
        assert not recorder.events


def test_titan_discharge_runs_before_travel_and_formation_records_each_ship():
    from tests.test_titans import command, titan, advance, process
    game = campaign()
    titan_ship = titan(game)
    titan_ship.sensors_component.short_range_radius = 4000
    target = ship(game, owner=1)
    target.position = Position(2900, 0)
    target.current_hit_points = target.max_hit_points = 1000
    recorder = game._turn_effects = Recorder(game, titan_ship.owner)
    assert command(game, titan_ship, 'siege_lance', target_id=target.id).accepted
    process(game, titan_ship.owner)
    assert [e.kind for e in recorder.events] == ['lance_charge']
    assert recorder.events[0].end.id == titan_ship.id
    advance(game, titan_ship)
    process(game, titan_ship.owner)
    assert [e.kind for e in recorder.events] == ['lance_charge', 'lance']

    game = campaign()
    titan_ship = titan(game)
    escort = ship(game)
    escort.add_component(Engines(escort, speed=100))
    escort.position = Position(150, 0)
    titan_ship.owner.record_sector_intel('Sol', (1, 0), 1)
    recorder = game._turn_effects = Recorder(game, titan_ship.owner)
    assert command(game, titan_ship, 'fleet_jump', system_name='Sol', hex_coord=(1, 0),
                   position=(100, 400)).accepted
    assert not recorder.events
    process(game, titan_ship.owner)
    assert {e.end.id for e in recorder.events if e.kind == 'jump'} == {titan_ship.id, escort.id}
    assert {e.end.x for e in recorder.events} == {100, 250}


def test_bombardment_triggers_at_the_planet_only_on_success():
    game = campaign()
    planet = world(game, owner=1)
    unit = vessel(game, planet, siege=True)
    recorder = game._turn_effects = Recorder(game, unit.owner)
    assert issue(game, action(unit, planet, 'bombard_planet')).accepted
    assert not recorder.events
    phase(game)
    phase(game)
    event, = recorder.events
    assert event.kind == 'bombard' and event.end.id == planet.id


def test_tractor_displacement_flak_and_deflection():
    from tests.test_tactical_abilities import equipped, activate, process_pulls
    from tests.test_carrier_abilities import scenario, issue, process_flak
    from tactical_abilities import combat_hit
    from constants import HullSize
    game = campaign()
    source = equipped(game)
    actor = ship(game, hull=HullSize.SMALL)
    actor.add_component(Engines(actor, speed=100))
    actor.engines_component.current_hit_points = 0
    actor.position = Position(450, 0)
    recorder = game._turn_effects = Recorder(game, actor.owner)
    assert activate(source, 'tractor_tether', game.galaxy, actor.id)
    process_pulls(game.galaxy, source.owner, game.turn_number)
    pull, = recorder.events
    assert pull.tug == Marker.copy(source)
    assert pull.kind == 'pull' and (pull.start.x, pull.end.x) == (450, 250)

    game, carrier, _, _, _, wing = scenario()
    assert issue(game, carrier, 'flak_barrage').accepted
    recorder = game._turn_effects = Recorder(game, wing.owner)
    process_flak(game.galaxy, wing.owner, game.turn_number)
    combat_hit(wing, 0, TurretType.BEAM, attacker=carrier)
    flak, shield = recorder.events
    assert flak.kind == 'flak' and flak.subject.id == wing.id
    assert shield.deflected and not shield.destroyed


def test_gas_giant_entry_and_safe_emergence(battle):
    from constants import PlanetType
    from domain.celestials import Planet
    game, unit, _ = battle
    giant = Planet((0, 0), 'Sol', PlanetType.GAS_GIANT)
    game.galaxy.systems['Sol'].add_celestial_body(giant)
    with planning_effects(game):
        assert giant.hide_unit(unit, game.galaxy)
    _, event = game.turn_playback.immediate[0]
    assert event.kind == 'hide' and event.start.x == -1300
    with planning_effects(game):
        position = giant.release_unit(unit, game.galaxy)
    (_, event), = game.turn_playback.immediate
    assert event.kind == 'emerge' and event.end.x == position.x


def test_playback_does_not_change_gameplay_rng_or_campaign(battle):
    import random
    from constants import NebulaType
    from domain.celestials import Nebula
    from save_manager import serialize_game_state
    game, unit, _ = battle
    nebula = Nebula((0, 0), 'Sol', NebulaType.HYDROGEN)
    nebula.position = Position(400, 1000)
    game.galaxy.systems['Sol'].add_celestial_body(nebula)
    before = random.getstate()
    for mode in ('sector', 'system', 'galaxy'):
        game.view_mode = mode
        Scene.capture(game, Recorder(game, game.current_player))
        assert random.getstate() == before
    game.view_mode = 'sector'
    move(unit, -700)
    game.end_turn()
    saved = serialize_game_state(game)
    before = random.getstate()
    for _ in range(5):
        game.draw()
        game.turn_playback.clock.return_value += .1
    game.turn_playback.finish()
    assert before == random.getstate()
    after = serialize_game_state(game)
    for data in (saved, after):
        data.pop('timestamp')
    assert saved == after
    assert game.turn_playback.timeline is None


def test_rejected_load_keeps_playback_and_new_campaign_clears_it(battle, monkeypatch):
    game, unit, _ = battle
    move(unit, -700)
    game.end_turn()
    monkeypatch.setattr('save_manager.load_game_from_file', Mock(return_value=False))
    assert not game.load_game('missing.json') and game.turn_playback.active
    monkeypatch.setattr('save_manager.load_game_from_file', Mock(return_value=True))
    assert game.load_game('accepted.json') and not game.turn_playback.active


@pytest.mark.parametrize('assault', [True, False])
def test_same_campaign_for_headless_watched_and_skipped_stages(battle, tmp_path, assault):
    import json
    import random
    from domain.minefields import Minefield
    from gui.turn_briefing_window import close_briefing
    from save_manager import serialize_game_state

    game, actor, target = battle
    target.current_hit_points = 25
    fire(actor, target, list(TurretType), reach=2000)
    field = Minefield(target.owner, Position(-750, 0), (0, 0), 'Sol', mine_damage=10)
    game.galaxy.systems['Sol'].hexes[(0, 0)].minefields.append(field)
    phases = [Phase.TRAVEL, Phase.MINES, Phase.VOLLEY]
    if assault:
        body = world(game, owner=1)
        body.position = Position(0, 1000)
        transport = vessel(game, body, troops=40)
        transport.position.y = 1000
        game.invasion_rng = random.Random(1)
        assert issue(game, action(transport, body)).accepted
        phases.append(Phase.PLANETARY)
    original = tmp_path / 'original.json'
    original.write_text(json.dumps(serialize_game_state(game)), encoding='utf-8')

    def resolve(mode):
        assert game.load_game(str(original))
        close_briefing(game.gui, acknowledge=True)
        random.seed(771)
        playback = game.turn_playback
        playback.clock.return_value = 10.
        if mode == 'headless':
            game.turn_processor.end_turn()
        else:
            game.end_turn()
            assert [s.phase for s in playback.timeline.stages] == phases
            game.draw()
            for stage in playback.timeline.stages:
                playback.clock.return_value = 10 + stage.start + stage.seconds / 2
                game.draw()
                if mode == stage.phase:
                    pygame.event.post(key(pygame.K_RETURN))
                    game.handle_input(.01)
                    break
            else:
                playback.clock.return_value += 2
                game.draw()
        assert not playback.active
        saved = serialize_game_state(game)
        saved.pop('timestamp')
        return saved, random.getstate(), game.invasion_rng.getstate() if assault else None

    baseline = resolve('headless')
    for mode in ('watch', *phases):
        assert resolve(mode) == baseline


@pytest.mark.parametrize('battle', [(1280, 720), (1920, 1080)], indirect=True)
@pytest.mark.parametrize('mode', ['sector', 'system', 'galaxy'])
@pytest.mark.parametrize('seed,kind', [(19, 'capture'), (2, 'repulse')])
def test_assault_timing_and_followup_order(battle, mode, seed, kind):
    import random
    from rendering.turn_animation import draw_turn
    from rendering.turn_symbols import captions
    from unit_components.abilities import AbilityComponent
    from unit_components.enums import AbilityType
    from unit_orders.abilities import UseAbilityOrder

    game, actor, target = battle
    game.view_mode = mode
    game.galaxy.systems['Sol'].position = Position(1280, 720)
    game.galaxy.systems['Beta'].position = Position(580, 420)
    body = world(game, owner=1)
    transport = vessel(game, body, troops=40)
    battery = vessel(game, body, siege=True)
    transport.add_component(AbilityComponent(transport, [AbilityType.SCAN_FOR_MINEFIELDS]))
    game.invasion_rng = random.Random(seed)
    assert issue(game, action(transport, body), action(battery, body, 'bombard_planet')).accepted
    transport.commander_component.add_order(UseAbilityOrder(transport, {'ability_type': 'scan_for_minefields'}))
    game.end_turn()
    timeline = game.turn_playback.timeline
    assault, followup = timeline.stages
    assert (assault.phase, followup.phase) == (Phase.PLANETARY, Phase.RECOVERY)
    assert assault.label == 'Planetary actions'
    assert assault.seconds == pytest.approx(1.4)
    assert [track.event.kind for track in assault.tracks] == ['bombard', kind]
    assert [track.event.kind for track in followup.tracks] == ['scan_mines']
    assert [e.kind for e, _ in assault.actions(.5)] == ['bombard']
    assert [e.kind for e, _ in assault.actions(.7)] == [kind]
    assert not timeline.revealed(1.)
    result, = timeline.revealed(1.2)
    assert result.prior.color == target.owner.color
    assert result.end.color == body.owner.color
    assert (body.owner == actor.owner) == (kind == 'capture')
    scene = timeline.scene
    rng_state = game.invasion_rng.getstate()
    for seconds in (.3, .92, 1.24, 1.56):
        assert draw_turn(game.screen, timeline, seconds)
        if mode != 'galaxy':
            (x, y), radius, *_ = scene.layers.rings[body.id]
            # Sample part of the actual ring away from the incoming transport.
            if seconds in (.3, 1.56):
                expected = result.prior.color if seconds < 1 else result.end.color
                assert game.screen.get_at((int(x)-int(radius), int(y)))[:3] == expected
        if mode != 'sector':
            rows = captions(scene.camera, timeline.revealed(seconds))
            assert bool(rows) == (seconds > 1.1)
            if rows:
                assert rows[0][2] == ('Colony captured' if kind == 'capture' else 'Invasion repelled')
    assert game.invasion_rng.getstate() == rng_state


def test_parallel_assaults_and_different_results_at_one_star(battle):
    from rendering.turn_symbols import captions
    from rendering.turn_animation import draw_turn
    game, actor, target = battle
    game.view_mode = 'galaxy'
    game.galaxy.systems['Sol'].position = Position(1280, 720)
    recorder = Recorder(game, actor.owner)
    scene = Scene.capture(game, recorder)
    recorder.next_phase(Phase.PLANETARY)
    for result, body in [('repulse', target), ('capture', target), ('capture', actor)]:
        recorder.add(result, Marker.copy(actor), Marker.copy(body))
    timeline = Timeline(scene, recorder)
    assert timeline.seconds == .6
    assert len(timeline.stages[0].actions(.2)) == 2
    assert [e.kind for e in timeline.revealed(.2)] == ['repulse']
    assert draw_turn(game.screen, timeline, .54)
    rows = captions(scene.camera, timeline.revealed(.54))
    assert [r[2] for r in rows] == ['Colony captured', 'Invasion repelled']


def test_founding_only_on_first_delivery(battle):
    from unit_components.colony import ColonyComponent
    game, unit, _ = battle
    body = world(game, population=0)
    body.owner = None
    colony = ColonyComponent(unit)
    unit.add_component(colony)
    colony.population_cargo = 20
    with planning_effects(game):
        assert colony.unload_population(body, 10)
        assert colony.unload_population(body, 10)
    (_, event), = game.turn_playback.immediate
    assert event.kind == 'found' and event.end.color == unit.owner.color
    assert body.id in game.turn_playback.live_frame()[2]
    game.draw()
    game.turn_playback.clock.return_value += .4
    assert body.id not in game.turn_playback.live_frame()[2]
    game.draw()
    assert game.turn_playback.immediate and not game.is_ai_input_locked()


@pytest.mark.parametrize('mode', ['sector', 'system'])
@pytest.mark.parametrize('template,result', [('ARTILLERY_DREADNOUGHT', 'build'), ('SHIPYARD_MK1', 'station')])
def test_completed_build_replaces_only_its_site_after_firing(battle, mode, template, result):
    from rendering.turn_animation import draw_turn
    from rendering.turn_symbols import outcome
    from unit_components.constructor import Constructor
    game, actor, target = battle
    game.view_mode = mode
    builder = ship(game, 'Builder')
    other = ship(game, 'Second')
    builder.owner.credits = builder.owner.crystal = builder.owner.metal = 100000
    for unit, y in ((builder, 0), (other, 1200)):
        unit.position = Position(100, y)
        constructor = Constructor(unit)
        unit.add_component(constructor)
        assert constructor.start_construction(template, Position(200, y), game.galaxy,
                                              system_name='Sol', hex_coord=(0, 0))
        if unit is builder:
            constructor.construction_progress = constructor.time_to_build - 1
    fire(actor, target, [TurretType.BEAM])
    game.end_turn()
    timeline = game.turn_playback.timeline
    volley, operations = timeline.stages
    assert (volley.phase, operations.phase) == (Phase.VOLLEY, Phase.OPERATIONS)
    track, = operations.tracks
    event = track.event
    assert event.kind == 'build' and (event.end.x, event.end.y) == (200, 0)
    assert outcome(event) == result
    assert event.end.id not in sample(game, .5)
    assert event.end.id not in sample(game, .85)
    assert event.end.id in sample(game, 1.26)
    layers = timeline.scene.layers
    if mode == 'sector':
        assert set(layers.sites) == {builder.id, other.id}
    else:
        assert layers.badges[0][0] == {builder.id, other.id}
    for t in (.5, .85, 1.26):
        assert draw_turn(game.screen, timeline, t)
    assert [e.start.id for e in timeline.revealed(1.3)] == [builder.id]


def test_bay_completion_stays_docked(battle):
    from unit_components.strikecraft import StrikecraftBayComponent
    game, carrier, _ = battle
    bay = StrikecraftBayComponent(carrier, max_slots=1)
    carrier.add_component(bay)
    bay.slots[0]['production_template_name'] = 'FIGHTER_WING'
    bay.construction_slot_index = 0
    with planning_effects(game):
        bay.finish_auto_construction(game.galaxy)
    (_, cue), = game.turn_playback.immediate
    assert cue.kind == 'wing' and cue.subject.id == carrier.id
    assert bay.docked_units[0].id != cue.subject.id and not bay.launched_units
    game.turn_playback.clock.return_value += .3
    game.draw()
    assert game.turn_playback.immediate


@pytest.mark.parametrize('ability,kind', [('deep_scan', 'deep_scan'), ('aegis_field', 'aegis_field'),
                                          ('siege_lance', 'lance_charge')])
def test_titan_activation_details_on_the_correct_hex(battle, ability, kind):
    from domain.minefields import Minefield
    from game_ai.contracts import Command
    from rendering.turn_animation import draw_turn
    from tests.support.commands import issue as submit
    from titan_balance import AEGIS_RADIUS
    from unit_components.constructor import instantiate_unit_from_template

    game, actor, target = battle
    titan = instantiate_unit_from_template('TITAN_FLAGSHIP', actor.owner, 'Sol', (0, 0),
                                           Position(0, 0), game.galaxy, game)
    kwargs = {}
    if ability == 'deep_scan':
        kwargs = dict(system_name='Sol', hex_coord=(1, 0))
        game.current_sector_coord = (1, 0)
        enemy = ship(game, 'Discovery', owner=1, sector=(1, 0))
        sector = game.galaxy.systems['Sol'].hexes[(1, 0)]
        sector.minefields.append(Minefield(target.owner, Position(500, 300), (1, 0), 'Sol'))
    if ability == 'siege_lance':
        kwargs = dict(target_id=target.id)
    if ability == 'aegis_field':
        move(actor, -950)
    command = Command(type='use_ability', unit_ids=(titan.id,), ability=ability, **kwargs)
    assert submit(game, titan.owner, command).accepted
    game.end_turn()
    timeline = game.turn_playback.timeline
    first = timeline.stages[0]
    assert first.phase == Phase.TITAN
    event = first.tracks[0].event
    assert event.kind == kind and event.subject.sector == game.current_sector_coord
    if ability == 'deep_scan':
        assert enemy.id not in sample(game, .03)
        assert [m.id for m in event.revealed] == [enemy.id]
        assert enemy.id in sample(game, .52)
    if ability == 'aegis_field':
        assert event.radius == AEGIS_RADIUS
        assert draw_turn(game.screen, timeline, .9)
    for t in (.05, .32, .64):
        assert draw_turn(game.screen, timeline, t)


@pytest.mark.parametrize('kind', ['ion_bolt', 'capture_unit', 'missile_batteries', 'cluster_warhead'])
def test_live_ability_commits_once_without_duplicate_stationary_icons(battle, kind):
    from unit_components.abilities import AbilityComponent
    from unit_components.enums import AbilityType
    from unit_components.marines import MarinesComponent
    game, actor, target = battle
    target.position = Position(-1250, 0)
    actor.add_component(Weapons(actor))
    actor.add_component(MarinesComponent(actor, marines_count=100))
    actor.add_component(AbilityComponent(actor, [AbilityType(kind)]))
    kwargs = {}
    if kind in ('ion_bolt', 'capture_unit'):
        kwargs = dict(target_unit_id=target.id)
    if kind == 'cluster_warhead':
        second = ship(game, 'Splash', owner=1)
        second.position = Position(-1100, 0)
        kwargs = dict(target_position=target.position, target_system_name='Sol', target_hex_coord=(0, 0))
    with planning_effects(game):
        assert actor.ability_component.activate(AbilityType(kind), game.galaxy, **kwargs)
    playback = game.turn_playback
    camera, actions, hidden = playback.live_frame()
    events = [e for e, _ in actions]
    if kind == 'capture_unit':
        assert hidden == {target.id}
        assert sector_icons(camera, None, actions)[0].marker.color == game.players[1].color
        assert sector_icons(camera, None, [(events[0], .7)])[0].marker.color == actor.owner.color
    elif kind == 'cluster_warhead':
        from rendering.turn_scene import impact_time
        assert [e.kind for e in events] == ['cluster', 'splash', 'splash']
        assert all(hit.parent is events[0] for hit in events[1:])
        assert impact_time(events[1]) < impact_time(events[2])
    elif kind == 'missile_batteries':
        assert hidden == {e.end.id for e in events} and len(hidden) == 3
        assert not sector_icons(camera, None, actions)
    else:
        assert len(events) == 1 and events[0].kind == 'ion_bolt'
    for mode in ('sector', 'system', 'galaxy'):
        game.view_mode = mode
        game.galaxy.systems['Sol'].position = Position(1280, 720)
        for t in (.1, .34, .58):
            playback.clock.return_value = 10 + t
            game.draw()
            assert playback.immediate and not playback.active
    playback.clock.return_value = 11
    assert playback.live_frame() is None


def test_scan_marks_only_new_discoveries_and_clips_by_radius(battle):
    from domain.minefields import Minefield
    from rendering.turn_symbols import outcome
    from unit_components.abilities import AbilityComponent
    from unit_components.enums import AbilityType
    game, actor, target = battle
    fields = game.galaxy.systems['Sol'].hexes[(0, 0)].minefields
    for owner, x in [(target.owner, -500), (target.owner, -900), (actor.owner, -800), (target.owner, 3400)]:
        fields.append(Minefield(owner, Position(x, 0), (0, 0), 'Sol'))
    fields[1].reveal_to(actor.owner)
    for i in range(2):
        caster = actor if not i else ship(game)
        caster.position = actor.position
        ability = AbilityType.SCAN_FOR_MINEFIELDS
        caster.add_component(AbilityComponent(caster, [ability]))
        with planning_effects(game):
            assert caster.ability_component.activate(ability, game.galaxy)
    (_, first), (_, repeat) = game.turn_playback.immediate
    assert [m.id for m in first.revealed] == [fields[0].id]
    assert outcome(first) == 'discovery' and outcome(repeat) == 'scan_mines'
    assert not repeat.revealed and first.radius == 1500
    game.sector_zoom = 10
    camera = Camera(game)
    assert not camera.contains(first.end) and camera.shows(first)
    game.sector_pan_offset = Position(3800, 0)
    assert not Camera(game).shows(first)


def test_scan_cannot_inherit_an_explosion(battle):
    from turn_effects import destroyed
    game, actor, _ = battle
    recorder = game._turn_effects = Recorder(game, actor.owner)
    scan = recorder.add('scan_mines', None, Marker.copy(actor), radius=1500)
    destroyed(actor)
    assert not scan.destroyed and recorder.events[-1].kind == 'loss'


@pytest.mark.parametrize('mode', ['sector', 'system', 'galaxy'])
@pytest.mark.parametrize('zoom', [.8, 15.])
def test_crowded_volley_has_one_loss_at_last_contact(battle, mode, zoom, monkeypatch):
    from dataclasses import replace
    from rendering.turn_animation import draw_turn
    from rendering.turn_symbols import captions
    game, actor, target = battle
    game.view_mode = mode
    game.galaxy.systems['Sol'].position = Position(1280, 720)
    game.players[0].name = 'One' * 40
    monkeypatch.setattr('rendering.galaxy_renderer.get_home_systems_mapping',
                        lambda *args, **kwargs: {'Sol': game.players})
    setattr(game, mode + '_zoom', zoom)
    target.position = Position(125, 0)
    actor.position = Position(-150, 0)
    sector = game.galaxy.systems['Sol'].hexes[(0, 0)]
    recorder = Recorder(game, actor.owner, sector if mode == 'sector' else None)
    scene = Scene.capture(game, recorder)
    source, victim = Marker.copy(actor), Marker.copy(target)
    recorder.next_phase(Phase.VOLLEY)
    for i in range(48):
        start = replace(source, id=500+i, y=-210+i*9, x=-110 - i%4*40, name=f'Scout {i}')
        scene.markers[start.id] = start
        recorder.add(('beam', 'mass_driver', 'missile')[i % 3], start, victim)
    recorder.add('beam', source, victim).destroyed = True
    timeline = Timeline(scene, recorder)
    assert timeline.seconds == .8
    assert not timeline.revealed(.5)
    assert len(timeline.revealed(.65)) == 1
    assert victim.id in {icon.marker.id for icon in sector_icons(scene.camera, scene.markers,
                                                                 timeline.stages[0].actions(.5))}
    before = game.screen.get_clip()
    for seconds in (.08, .35, .57, .62, .77):
        assert draw_turn(game.screen, timeline, seconds)
        assert before == game.screen.get_clip()
        if mode == 'galaxy':
            center = scene.camera.point(victim)
            radius = scene.camera.clearance(victim)
            assert radius == round(8 * zoom)
            for dx in range(radius):
                point = center[0] + dx, center[1]
                assert game.screen.get_at(point) == scene.background.get_at(point)
        if mode != 'sector':
            assert len(captions(scene.camera, timeline.revealed(seconds))) == int(seconds > .576)
    assert victim.id not in {icon.marker.id for icon in sector_icons(scene.camera, scene.markers,
                                                                     timeline.stages[0].actions(.9))}


def test_mixed_phase_timing_and_offscreen_actions_are_free(battle):
    from dataclasses import replace
    from rendering.turn_animation import draw_turn
    game, actor, target = battle
    body = world(game, owner=1)
    actor.position = Position(-1800, 0)
    recorder = Recorder(game, actor.owner, game.galaxy.systems['Sol'].hexes[(0, 0)])
    scene = Scene.capture(game, recorder)
    source, end = Marker.copy(actor), Marker.copy(target)
    far = replace(end, sector=(1, 0))
    recorder.next_phase(Phase.TITAN)
    recorder.add('deep_scan', None, far, radius=5000)
    recorder.next_phase(Phase.TRAVEL)
    recorder.add('move', source, replace(source, x=-1100))
    recorder.next_phase(Phase.VOLLEY)
    recorder.add('missile', source, end)
    recorder.next_phase(Phase.PLANETARY)
    recorder.add('bombard', source, Marker.copy(body))
    recorder.add('repulse', source, Marker.copy(body), radius=body.collision_radius)
    timeline = Timeline(scene, recorder)
    assert timeline.seconds == pytest.approx(3.2)
    assert len(timeline.stages) == 3
    for t in (0., .45, 1.12, 1.6, 2.2, 2.66, 3.1):
        assert draw_turn(game.screen, timeline, t)
    assert [e.kind for e in timeline.revealed(3.1)] == ['repulse']
