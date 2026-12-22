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
from rendering.turn_scene import Camera, Scene, Timeline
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
def battle(game_factory):
    game = game_factory(display_config=DisplayConfig(1280, 720, False))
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
    actions = [(tr.event, tr.progress(progress)) for tr in stage.tracks]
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
    assert game.screen.get_at((center[0]+17, center[1]))[:3] == (255, 177, 82)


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
    assert not recorder.events
    advance(game, titan_ship)
    process(game, titan_ship.owner)
    assert [e.kind for e in recorder.events] == ['lance']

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
    from tests.test_planetary_warfare import world, vessel, issue, action, phase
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


def test_same_campaign_for_headless_watched_and_skipped_stages(battle, tmp_path):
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
            assert [s.phase for s in playback.timeline.stages] == [Phase.TRAVEL, Phase.MINES, Phase.VOLLEY]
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
        return saved, random.getstate()

    baseline = resolve('headless')
    for mode in ('watch', Phase.TRAVEL, Phase.MINES, Phase.VOLLEY):
        assert resolve(mode) == baseline
