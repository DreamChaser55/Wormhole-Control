"""Tests verifying minimum on-screen icon sizes and alignment in Sector View."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pygame
import pytest

from constants import (
    BLUE,
    HullSize,
    HULL_BASE_ICON_SCALES,
    NEBULA_RADIUS,
    NebulaType,
    PlanetType,
    SECTOR_CIRCLE_RADIUS_LOGICAL,
    SECTOR_DEPLOYABLE_GHOST_RING_RADIUS_PX,
    SECTOR_MIN_CELESTIAL_ICON_RADIUS_PX,
    SECTOR_MIN_CLICK_RADIUS_PX,
    SECTOR_VIEW_BASE_ICON_SIZE,
    SECTOR_ZOOM_MIN,
    StarType,
)
from display_config import DisplayConfig
from domain.celestials import (
    ColonizableAsteroid,
    Comet,
    MetalAsteroid,
    Moon,
    Nebula,
    Planet,
    Star,
    Wormhole,
)
from domain.construction_job import ConstructionJob
from domain.deployables import Deployable
from domain.minefields import Minefield
from domain.players import Player
from domain.units import Unit
from galaxy import Galaxy, Hex, StarSystem
from geometry import Position
from input_processor import InputProcessor, get_units_under_mouse
from rendering.sector_renderer.sector_celestial_renderer import SectorCelestialRenderer
from rendering.sector_renderer.sector_entity_renderer import SectorEntityRenderer
from rendering.sector_renderer.sector_overlay_renderer import SectorOverlayRenderer
from sector_utils import (
    get_sector_pixel_radius,
    sector_celestial_icon_radius_px,
    sector_coords_to_pixels,
    sector_object_icon_radius_px,
    sector_radius_to_pixels,
    sector_unit_icon_radius_px,
    sector_unit_min_icon_radius_px,
)
from tactical_ui import draw_deployable
from unit_components.constructor import Constructor
from unit_components.enums import MinefieldType
from unit_components.movement import Engines
from unit_components.sensors import Sensors

pytestmark = pytest.mark.usefixtures("pygame_context")

RESOLUTIONS = [
    DisplayConfig(1280, 720, False),
    DisplayConfig(1920, 1080, False),
    DisplayConfig(2560, 1440, False),
]


def _make_parent(display: DisplayConfig, zoom: float, owner: Player, selected=None, hovered=None):
    screen = pygame.Surface((display.width, display.height), pygame.SRCALPHA)
    overlay = pygame.Surface((display.width, display.height), pygame.SRCALPHA)
    galaxy = Galaxy(num_systems=0)
    game = SimpleNamespace(
        display_config=display,
        sector_zoom=zoom,
        sector_pan_offset=Position(0, 0),
        selected_objects=list(selected or []),
        sector_view_mouse_hover_object=hovered,
        players=[owner],
        current_player_index=0,
        current_player=owner,
        galaxy=galaxy,
    )
    grid_renderer = SimpleNamespace(
        is_circle_off_screen=lambda center, radius: False,
        draw_range_ring=MagicMock(),
    )
    return SimpleNamespace(
        game=game,
        screen=screen,
        overlay_surface=overlay,
        _font_cache={},
        grid_renderer=grid_renderer,
    )


def _make_unit(owner: Player, hull: HullSize, *, mobile: bool) -> Unit:
    unit = Unit(owner, Position(0, 0), (0, 0), "Sol", f"{hull.name} Unit", hull, None)
    if mobile and hull != HullSize.STRIKECRAFT_WING:
        unit.add_component(Engines(unit))
    return unit


@pytest.mark.parametrize("display", RESOLUTIONS)
@pytest.mark.parametrize("zoom", [0.1, SECTOR_ZOOM_MIN])
@pytest.mark.parametrize("hull", list(HullSize))
@pytest.mark.parametrize("mobile", [True, False])
def test_unit_icons_meet_minimum_raster_size_when_zoomed_out(display, zoom, hull, mobile):
    if hull == HullSize.STRIKECRAFT_WING and not mobile:
        return
    owner = Player("Blue", BLUE)
    unit = _make_unit(owner, hull, mobile=mobile)
    parent = _make_parent(display, zoom, owner)
    center = Position(display.width // 2, display.height // 2)
    dynamic_radius = get_sector_pixel_radius(zoom, display_config=display)

    SectorEntityRenderer(parent).draw_unit(unit, center, dynamic_radius)

    bounds = parent.screen.get_bounding_rect()
    assert bounds.width >= 5
    assert bounds.height >= 5


def test_unit_icon_min_radius_preserves_hull_hierarchy_and_scales_linearly_zoomed_in():
    ordered_hulls = sorted(HullSize, key=lambda h: HULL_BASE_ICON_SCALES[h])
    min_radii = [sector_unit_min_icon_radius_px(h) for h in ordered_hulls]
    assert min_radii == sorted(min_radii)
    assert min_radii[-1] > min_radii[0]

    # Zoomed-out radii remain monotonic across hull classes.
    display = DisplayConfig(1280, 720, False)
    zoomed_out_dynamic = get_sector_pixel_radius(SECTOR_ZOOM_MIN, display_config=display)
    zoomed_out_radii = [sector_unit_icon_radius_px(h, zoomed_out_dynamic) for h in ordered_hulls]
    assert zoomed_out_radii == sorted(zoomed_out_radii)

    # Zoomed-in radii transition smoothly to the unclamped logical formula.
    zoomed_in_dynamic = get_sector_pixel_radius(10.0, display_config=display)
    for hull in ordered_hulls:
        expected = SECTOR_VIEW_BASE_ICON_SIZE * HULL_BASE_ICON_SCALES[hull] * zoomed_in_dynamic / SECTOR_CIRCLE_RADIUS_LOGICAL
        assert sector_unit_icon_radius_px(hull, zoomed_in_dynamic) == pytest.approx(expected)


@pytest.mark.parametrize("template_name", ["Missile Frigate", "Shipyard"])
@pytest.mark.parametrize("zoom", [0.1, SECTOR_ZOOM_MIN])
def test_construction_job_wireframe_meets_minimum_size(template_name, zoom):
    owner = Player("Blue", BLUE)
    builder = _make_unit(owner, HullSize.MEDIUM, mobile=True)
    constructor = Constructor(builder, hull_cost=10)
    builder.add_component(constructor)
    constructor.current_construction_target = {
        "template_name": template_name,
        "system_name": "Sol",
        "hex_coord": (0, 0),
        "position": Position(0, 0),
    }
    constructor.construction_progress = 2
    constructor.time_to_build = 10
    job = ConstructionJob(builder)

    display = DisplayConfig(1280, 720, False)
    parent = _make_parent(display, zoom, owner, selected=[job], hovered=job)
    center = Position(display.width // 2, display.height // 2)
    dynamic_radius = get_sector_pixel_radius(zoom, display_config=display)

    with patch("rendering.sector_renderer.sector_entity_renderer.draw_wireframe_shape") as wireframe:
        logical_radius = SectorEntityRenderer(parent).draw_construction_job(job, center, dynamic_radius)

    drawn_radius = wireframe.call_args.args[4]
    assert drawn_radius >= sector_unit_min_icon_radius_px(job.hull_size)

    with patch("pygame.draw.circle") as hover_circle:
        SectorOverlayRenderer(parent).draw_hover_highlight(job, center, dynamic_radius, logical_radius)
    assert hover_circle.call_args.args[3] == int(drawn_radius) + 3


@pytest.mark.parametrize(
    "body_factory",
    [
        lambda: Star("Sol", StarType.G_TYPE),
        lambda: Planet((0, 0), "Sol", PlanetType.TERRAN),
        lambda: Moon((0, 0), "Sol"),
        lambda: ColonizableAsteroid((0, 0), "Sol"),
        lambda: MetalAsteroid((0, 0), "Sol"),
        lambda: Comet((0, 0), "Sol"),
        lambda: Wormhole((0, 0), "Sol", "Alpha"),
    ],
)
def test_solid_celestial_icons_meet_minimum_size_at_extreme_zoom_out(body_factory):
    owner = Player("Blue", BLUE)
    body = body_factory()
    body.position = Position(0, 0)
    display = DisplayConfig(1280, 720, False)
    parent = _make_parent(display, 0.05, owner, hovered=body)
    center = Position(display.width // 2, display.height // 2)
    dynamic_radius = get_sector_pixel_radius(0.05, display_config=display)

    with patch("pygame.draw.circle", wraps=pygame.draw.circle) as circles:
        _, logical_radius = SectorCelestialRenderer(parent).draw_celestial_object(body, center, dynamic_radius)

    drawn_radii = [call.args[3] for call in circles.call_args_list if call.args[0] is parent.screen]
    assert drawn_radii
    assert min(drawn_radii) >= int(SECTOR_MIN_CELESTIAL_ICON_RADIUS_PX)

    with patch("pygame.draw.circle") as hover_circle:
        SectorOverlayRenderer(parent).draw_hover_highlight(body, center, dynamic_radius, logical_radius)
    assert hover_circle.call_args.args[3] == int(sector_celestial_icon_radius_px(logical_radius, dynamic_radius)) + 3


def test_minefield_and_deployable_overlays_enclose_rendered_icons():
    owner = Player("Blue", BLUE)
    display = DisplayConfig(1280, 720, False)
    zoom = 0.1
    dynamic_radius = get_sector_pixel_radius(zoom, display_config=display)
    center = Position(display.width // 2, display.height // 2)

    mf = Minefield(owner=owner, position=Position(0, 0), in_hex=(0, 0), in_system="Sol",
                   minefield_type=MinefieldType.ANTI_SHIP, mines_remaining=3)
    parent_mf = _make_parent(display, zoom, owner, selected=[mf], hovered=mf)
    mf_logical = SectorEntityRenderer(parent_mf).draw_minefield(mf, center, dynamic_radius)
    mf_bounds = parent_mf.screen.get_bounding_rect()
    assert mf_bounds.width >= 10 and mf_bounds.height >= 10
    with patch("pygame.draw.circle") as mf_hover:
        SectorOverlayRenderer(parent_mf).draw_hover_highlight(mf, center, dynamic_radius, mf_logical)
    assert mf_hover.call_args.args[3] == 5 + 3

    deployable = Deployable(owner, Position(0, 0), (0, 0), "Sol", "ghost_fleet", deploying_ship_id=1)
    parent_dep = _make_parent(display, zoom, owner, selected=[deployable], hovered=deployable)
    dep_logical = draw_deployable(parent_dep, deployable, center)
    dep_bounds = parent_dep.screen.get_bounding_rect()
    assert dep_bounds.width >= 12 and dep_bounds.height >= 12

    with patch("rendering.sector_renderer.sector_overlay_renderer.draw_selection_brackets") as brackets:
        SectorOverlayRenderer(parent_dep).draw_selection_brackets(deployable, center, dynamic_radius, dep_logical)
    left, top, width, height = brackets.call_args.args[2]
    bracket_rect = pygame.Rect(int(left), int(top), int(width), int(height))
    assert bracket_rect.contains(dep_bounds)

    with patch("pygame.draw.circle") as hover_circle:
        SectorOverlayRenderer(parent_dep).draw_hover_highlight(deployable, center, dynamic_radius, dep_logical)
    assert hover_circle.call_args.args[3] == int(SECTOR_DEPLOYABLE_GHOST_RING_RADIUS_PX) + 3


def test_selected_unit_health_bar_and_brackets_enclose_floored_icon():
    owner = Player("Blue", BLUE)
    display = DisplayConfig(1280, 720, False)
    zoom = SECTOR_ZOOM_MIN
    dynamic_radius = get_sector_pixel_radius(zoom, display_config=display)
    center = Position(display.width // 2, display.height // 2)

    for hull in (HullSize.TINY, HullSize.MEDIUM, HullSize.TITAN):
        ship = _make_unit(owner, hull, mobile=True)
        parent = _make_parent(display, zoom, owner, selected=[ship], hovered=ship)
        with patch("pygame.draw.rect", wraps=pygame.draw.rect) as rects:
            logical_radius = SectorEntityRenderer(parent).draw_unit(ship, center, dynamic_radius)
        assert len(rects.call_args_list) == 2
        health_bar = pygame.Rect(rects.call_args_list[0].args[2])
        assert health_bar.width >= 6

        with patch("rendering.sector_renderer.sector_overlay_renderer.draw_selection_brackets") as brackets:
            SectorOverlayRenderer(parent).draw_selection_brackets(ship, center, dynamic_radius, logical_radius)
        left, top, width, height = brackets.call_args.args[2]
        expected_r = int(sector_unit_icon_radius_px(hull, dynamic_radius)) + 5
        assert width == 2 * expected_r
        assert height == 2 * expected_r
        assert left == center.x - expected_r
        assert top == center.y - expected_r


def test_hover_and_click_picking_cover_floored_titan_and_deployable():
    display = DisplayConfig(1280, 720, False)
    zoom = SECTOR_ZOOM_MIN
    owner = Player("Blue", BLUE)

    galaxy = Galaxy(num_systems=0)
    system = StarSystem("Sol", Position(0, 0))
    hex_obj = Hex(0, 0, "Sol")
    system.hexes[(0, 0)] = hex_obj
    galaxy.systems["Sol"] = system

    gui = MagicMock()
    gui.display_config = display
    gui.is_mouse_over_context_menu = MagicMock(return_value=False)
    gui.is_mouse_over_gui_panels = MagicMock(return_value=False)

    game = MagicMock()
    game.display_config = display
    game.view_mode = "sector"
    game.current_system_name = "Sol"
    game.current_sector_coord = (0, 0)
    game.sector_zoom = zoom
    game.sector_pan_offset = Position(0, 0)
    game.selected_objects = []
    game.sector_view_mouse_hover_object = None
    game.is_unit_visible = MagicMock(return_value=True)
    game.is_minefield_visible = MagicMock(return_value=True)
    game.players = [owner]
    game.current_player_index = 0
    game.current_player = owner
    game.galaxy = galaxy
    game.gui = gui

    titan = _make_unit(owner, HullSize.TITAN, mobile=True)
    titan.position = Position(-1500, 0)
    deployable = Deployable(owner, Position(1500, 0), (0, 0), "Sol", "ghost_fleet", deploying_ship_id=titan.id)
    hex_obj.units = [titan]
    hex_obj.deployables = [deployable]

    ip = InputProcessor(game)
    dynamic_radius = get_sector_pixel_radius(zoom, display_config=display)
    titan_px = sector_coords_to_pixels(titan.position, zoom, game.sector_pan_offset, display_config=display)
    titan_radius = sector_unit_icon_radius_px(HullSize.TITAN, dynamic_radius)
    assert titan_radius > SECTOR_MIN_CLICK_RADIUS_PX

    # Outer edge of the floored Titan icon must still be pickable.
    edge_point = Position(titan_px.x + titan_radius - 0.5, titan_px.y)
    ip.update_hover_states(edge_point)
    assert game.sector_view_mouse_hover_object is titan
    assert get_units_under_mouse(game, edge_point) == [titan]

    # Outer ring of the ghost_fleet deployable must be hoverable.
    dep_px = sector_coords_to_pixels(deployable.position, zoom, game.sector_pan_offset, display_config=display)
    dep_edge = Position(dep_px.x + SECTOR_DEPLOYABLE_GHOST_RING_RADIUS_PX - 1.0, dep_px.y)
    ip.update_hover_states(dep_edge)
    assert game.sector_view_mouse_hover_object is deployable


def test_range_circles_and_non_solid_regions_are_not_inflated_by_icon_floor():
    owner = Player("Blue", BLUE)
    display = DisplayConfig(1280, 720, False)
    zoom = 0.02
    dynamic_radius = get_sector_pixel_radius(zoom, display_config=display)

    # Non-solid nebula uses exact unclamped logical-to-pixel scaling.
    nebula = Nebula((0, 0), "Sol", NebulaType.HYDROGEN)
    nebula.radius = NEBULA_RADIUS
    expected_nebula_px = sector_radius_to_pixels(NEBULA_RADIUS, zoom, display_config=display)
    assert sector_object_icon_radius_px(nebula, NEBULA_RADIUS, dynamic_radius) == pytest.approx(expected_nebula_px)

    # Sensor range circle draws at exact logical scale, not clamped to icon floors.
    unit = _make_unit(owner, HullSize.TINY, mobile=True)
    unit.add_component(Sensors(unit, short_range_radius=200.0))
    parent = _make_parent(display, zoom, owner, selected=[unit])
    SectorOverlayRenderer(parent).draw_unit_range_circles(unit, Position(640, 360), dynamic_radius)
    expected_sensor_px = int(200.0 * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL)
    parent.grid_renderer.draw_range_ring.assert_called_once_with(640, 360, expected_sensor_px, (76, 158, 187))
