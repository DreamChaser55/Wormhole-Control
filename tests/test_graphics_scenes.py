"""Run with WORMHOLE_CAPTURES set to an absolute directory to export review frames."""
from dataclasses import replace
import json
import os
from pathlib import Path
import platform
from statistics import median
from time import perf_counter_ns

import pygame
import pygame_gui
import pytest

from game_settings import PLAYER_COLORS_BY_NAME
from geometry import Position
from gui.context_menu import open_context_menu, close_context_menu
from gui.theme_loader import create_player_scifi_theme_colors
from rendering import tactical_style as style
from rendering.turn_animation import draw_turn
from tests.support.graphics import crowd, fleet, show, storm, volley
from turn_effects import Effect, Marker, Phase


def test_player_theme_follows_turn_and_preserves_playback(game_factory, monkeypatch):
    game, actor, target, _ = fleet(game_factory, monkeypatch)
    actor.owner.color = PLAYER_COLORS_BY_NAME['Purple']
    target.owner.color = PLAYER_COLORS_BY_NAME['Green']
    gui = game.gui

    def check_hud(owner):
        bg, border = create_player_scifi_theme_colors(owner.color)
        for panel in (gui.top_bar_panel, gui.bottom_bar_panel, gui.side_bar_info_panel):
            assert panel.background_colour == bg
            assert panel.border_colour == border
        accent = style.hud_colors(owner.color).accent
        assert gui.player_color_indicator.background_colour[:3] == owner.color
        assert gui.end_turn_button.colours['normal_bg'][:3] == accent
        assert gui.player_turn_label.parser.default_style['font_colour'][:3] == accent
        return bg

    show(game, 'sector')
    outgoing = check_hud(actor.owner)
    gauges = [e for e in gui.side_bar_dynamic_elements if isinstance(e, pygame_gui.elements.UIStatusBar)]
    assert [bar.bar_filled_colour[:3] for bar in gauges] == [style.GOOD, style.hud_colors(actor.owner.color).accent]
    game.end_turn()
    assert game.turn_playback.active and game.current_player is target.owner
    game.renderer.draw()
    assert game.screen.get_at((3, 3)) == outgoing
    game.turn_playback.finish()
    show(game, 'sector')
    incoming = check_hud(target.owner)
    assert incoming != outgoing and game.screen.get_at((3, 3)) == incoming
    open_context_menu(gui, Position(300, 300), [('Move', 'move')], target)
    assert gui.context_menu_panel.background_colour == incoming
    assert gui.context_menu_buttons[0].colours['normal_bg'][:3] == style.hud_colors(target.owner.color).raised


def test_anonymous_radar_contact_does_not_disclose_a_decoy(game_factory, monkeypatch):
    from domain.deployables import Deployable
    game, actor, target, _ = fleet(game_factory, monkeypatch)
    sector = game.galaxy.systems['Sol'].hexes[(1, 0)]
    game.reset_system_camera()
    show(game, 'system')
    assert game.hex_has_presence('Sol', (1, 0))
    real = pygame.image.tobytes(game.screen, 'RGB')
    sector.units.clear()
    decoy = Deployable(target.owner, Position(0, 0), (1, 0), 'Sol', 'ghost_fleet', target.id, game.galaxy)
    sector.deployables.append(decoy)
    game.recompute_visibility()
    assert game.hex_has_presence('Sol', (1, 0)) and not game.is_unit_visible(decoy)
    game.renderer.draw()
    assert pygame.image.tobytes(game.screen, 'RGB') == real
    sector.deployables.clear()
    game.recompute_visibility()
    game.renderer.draw()
    assert pygame.image.tobytes(game.screen, 'RGB') != real


def test_maps_through_human_and_automated_turn(game_factory, monkeypatch):
    from game_actions.turn_presentation import ai_summary_snapshot
    from game_ai.adapters.fake import FakePlanningProvider
    from game_ai.contracts import CommandBatch, TurnPlan
    from game_ai.coordinator import AgentTurnCoordinator
    from player_controller import PlayerController
    from tests.support.ai import EMPTY_PATCH

    game, actor, target, _ = fleet(game_factory, monkeypatch)
    target.owner.controller = PlayerController.OPENAI
    game.ai_coordinator.shutdown()
    game.ai_coordinator = AgentTurnCoordinator(
        game, provider=FakePlanningProvider([TurnPlan((), CommandBatch((), True), EMPTY_PATCH)]),
        on_progress=game.turn_presentation.present_ai_progress)
    game.reset_system_camera()
    for mode in ('galaxy', 'system', 'sector'):
        show(game, mode)
    assert actor.commander_component.current_order
    game.end_turn()
    assert game.turn_playback.active and game.current_player is target.owner
    game.renderer.draw()
    assert game.turn_playback.timeline.scene.player == actor.owner.name
    game.turn_playback.finish()
    game.renderer.draw()
    assert game.ai_coordinator.start_current_turn()
    game.ai_coordinator._future.result(timeout=5)
    game.ai_coordinator.update()
    game.renderer.draw()
    assert game.current_player is actor.owner
    assert ai_summary_snapshot(game).player_name == target.owner.name


def _memory_kib():
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [('size', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
                (f'value{i}', ctypes.c_size_t) for i in range(8)]
        info = Counters()
        info.size = ctypes.sizeof(info)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(-1), ctypes.byref(info), info.size):
            raise ctypes.WinError()
        return info.value0 // 1024
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // (1024 if platform.system() == 'Darwin' else 1)


def _benchmark(game, render):
    for i in range(30):
        render(i)
    runs = []
    for _ in range(3):
        times = []
        for i in range(300):
            start = perf_counter_ns()
            render(i)
            times.append((perf_counter_ns() - start) / 1e6)
        runs.append(dict(median_ms=median(times), p95_ms=sorted(times)[284],
                         peak_process_kib=_memory_kib(),
                         cache=dict(game.renderer.sector_renderer.zoom_render_stats)))
    return runs


@pytest.mark.parametrize('size', [(1280, 720), (1920, 1080), (2560, 1440)])
def test_composed_maps(game_factory, monkeypatch, size):
    game, actor, target, station = fleet(game_factory, monkeypatch, size)
    root = os.environ.get('WORMHOLE_CAPTURES')
    export = Path(root) / str(size[1]) if root else None
    if export:
        export.mkdir(exist_ok=True, parents=True)
    stats = dict(size=size, python=platform.python_version(), pygame=pygame.version.ver)
    measure = export and os.environ.get('WORMHOLE_BENCHMARK') == str(size[1])

    def capture(name):
        if name in ('galaxy', 'system', 'sector'):
            area = game.gui.galaxy_generation_rect
            assert game.screen.get_at((area.x + 8, area.y + 8))[:3] == (0, 0, 0)
        if export:
            pygame.image.save(game.screen, export / f'{name}.png')

    show(game, 'sector')
    capture('sector')
    assert game.selected_objects == [actor] and game.is_unit_visible(target)
    if export:
        for zoom in (.8, 1., 1.49, 1.50, 1.51, 15.):
            game.sector_zoom = zoom
            game.renderer.draw()
            capture(f'sector-{zoom:.2f}')
        game.sector_zoom = 2.7
        open_context_menu(game.gui, Position(5, size[1]-3),
                          [('Back', 'back'), ('Move to this location', 'move'),
                           ('Transfer antimatter to another ship', [('Foundry', 'transfer')])], actor)
        game.gui.update(.1)
        game.renderer.draw()
        capture('menu')
        close_context_menu(game.gui)
        game.gui.update(.1)
    game.turn_playback.clock = lambda: 10.
    marker = Marker.copy(actor)
    game.turn_playback.add_immediate([Effect(Phase.TRAVEL, 'move', replace(marker, x=-2700), marker)])
    game.turn_playback.clock = lambda: 10.45
    game.renderer.draw()
    capture('move')
    labels = game.renderer.sector_renderer.labels
    assert actor.id in labels.placed and len(labels.requests) == 4
    game.turn_playback.clear()
    game.turn_playback.add_immediate([Effect(Phase.VOLLEY, 'flak', None, marker)])
    game.turn_playback.clock = lambda: 10.55
    game.renderer.draw()
    capture('hidden-source')
    game.turn_playback.clear()
    timeline = volley(game, actor, target)
    assert timeline.seconds == .8 and draw_turn(game.screen, timeline, .35)
    capture('volley')
    assert target.id in timeline.scene.layers.labels.requests
    draw_turn(game.screen, timeline, .68)
    assert target.id not in timeline.scene.layers.labels.requests
    capture('loss')
    if measure:
        stats['volley'] = _benchmark(game, lambda i: draw_turn(game.screen, timeline, .8*(i % 60)/60))
    crowd(game, station)
    show(game, 'sector')
    capture('crowd')
    if measure:
        stats['crowd'] = _benchmark(game, lambda _: game.renderer.draw())
    game.reset_system_camera()
    show(game, 'system')
    capture('system')
    show(game, 'galaxy')
    capture('galaxy')
    if export:
        from tests.support.campaigns import ship
        from unit_components.enums import TurretType
        from unit_components.weapons import Turret
        for i in range(18):
            actor.weapons_component.add_turret(Turret(TurretType.MASS_DRIVER, 12+i, 880, 2, actor))
        actor.name = 'Vanguard of the Southern Reach'
        ship(game, 'Outside sensor range', owner=1).position = Position(4400, 0)
        game.recompute_visibility()
        assert game.hex_has_presence('Sol', game.current_sector_coord)
        game.pending_ability = ('ion_bolt', True, False)
        game.sector_view_mouse_hover_object = target
        monkeypatch.setattr(pygame.mouse, 'get_pos', lambda: (size[0]*.655, size[1]*.33))
        game.sidebar_needs_update = True
        show(game, 'sector')
        assert game.gui.side_bar_scroll_container.vert_scroll_bar_active
        capture('targeting')
        game.pending_ability = game.sector_view_mouse_hover_object = None
    storm(game)
    show(game, 'sector')
    capture('storm')
    if measure:
        stats['storm'] = _benchmark(game, lambda _: game.renderer.draw())
        (export / 'timings.json').write_text(json.dumps(stats, indent=2), encoding='utf8')
