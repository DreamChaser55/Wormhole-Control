"""Visible-name arbitration is separate from movement, selection and hit testing."""
import pygame

from display_config import DisplayConfig
from rendering.label_layout import LabelLayout
from tests.support.graphics import crowd, fleet, show
from turn_effects import Marker


def test_stacked_contacts_prioritize_focus_and_avoid_protected_marks(pygame_context):
    layout = LabelLayout()
    surface = pygame.Surface((440, 132))
    protected = pygame.Rect(155, 73, 140, 27)
    bounds = pygame.Rect(211, 49, 18, 19)
    config = DisplayConfig(1280, 720, False)

    def paint(order, focus):
        layout.begin(surface.get_rect(), 'viewer', [protected])
        for uid in order:
            layout.contact(uid, 'Patrol Escort', (0, 0, 0), bounds, config, 1 if uid == focus else 2)
        layout.draw(surface)
        rects = list(layout.placed.values())
        for i, rect in enumerate(rects):
            assert surface.get_rect().contains(rect)
            assert rect.collidelist([protected, bounds, *rects[:i]]) == -1
        return dict(layout.placed)

    first = paint(range(25), 24)
    assert 24 in first and 0 < len(first) < 25
    assert paint(reversed(range(25)), 24) == first
    hidden = next(uid for uid in range(25) if uid not in first)
    assert hidden in paint(range(25), hidden)
    layout.begin(surface.get_rect(), 'new campaign')
    assert not layout.previous


def test_sector_threshold_hover_and_public_name(game_factory, monkeypatch):
    game, actor, target, station = fleet(game_factory, monkeypatch)
    actor.name = 'A' * 30
    target.name, target.template_name = 'Patrol Escort', 'Covert Intelligence Ship'
    layout = game.renderer.sector_renderer.labels
    for zoom in (1.49, 1.50, 1.51):
        game.sector_zoom = zoom
        show(game, 'sector')
        assert (actor.id in layout.placed) == (zoom >= 1.5)
        if zoom >= 1.5:
            assert Marker.copy(target).name == 'Patrol Escort'
            assert target.id in layout.placed
    crowd(game, station)
    show(game, 'sector')
    assert layout.courses
    for uid, rect in layout.placed.items():
        if uid != actor.id:
            assert not any(rect.clipline(line) for line in layout.courses)
    units = game.galaxy.systems['Sol'].hexes[(0, 0)].units
    hidden = next(u for u in units if u.id in layout.requests and u.id not in layout.placed)
    game.sector_view_mouse_hover_object = hidden
    game.renderer.draw()
    assert hidden.id in layout.placed
    assert game.selected_objects == [actor]
    game.pending_ability = ('ion_bolt', True, False)
    game.renderer.draw()
    assert hidden.id not in layout.placed


def test_dark_and_repeated_player_colors_do_not_change_symbols(game_factory, monkeypatch):
    from rendering import tactical_style as style
    game, actor, target, _ = fleet(game_factory, monkeypatch)
    renderer = game.renderer.sector_renderer
    for color in [(0, 0, 0), (255, 255, 255)]:
        actor.owner.color = target.owner.color = color
        show(game, 'sector')
        assert game.gui.player_color_indicator.background_colour[:3] == color
        assert game.gui.top_bar_panel.background_colour[:3] == style.hud_colors(color).panel
        for unit in (actor, target):
            point = renderer.grid_renderer.coords_to_pixels(unit.position)
            center = int(point.x), int(point.y)
            box = pygame.Rect(0, 0, 10, 10)
            box.center = center
            pixels = {game.screen.get_at((x, y))[:3] for x in range(box.left, box.right)
                      for y in range(box.top, box.bottom)}
            assert color in pixels and len(pixels - {style.SEA}) > 1
            assert unit.id in renderer.labels.placed
