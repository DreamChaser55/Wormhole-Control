from display_config import DEFAULT_DISPLAY_CONFIG
import math
import random
from geometry import distance, Position, Circle, is_point_in_circle, clamp_point_to_circle
from typing import Any
from constants import (
    HULL_BASE_ICON_SCALES,
    HullSize,
    ICON_DOT_RADIUS,
    ICON_DOT_SPACING,
    SECTOR_CIRCLE_RADIUS_LOGICAL,
    SECTOR_DEPLOYABLE_GHOST_RING_RADIUS_PX,
    SECTOR_MIN_CELESTIAL_ICON_RADIUS_PX,
    SECTOR_MIN_DEPLOYABLE_ICON_RADIUS_PX,
    SECTOR_MIN_MINEFIELD_RADIUS_PX,
    SECTOR_MIN_UNIT_ICON_RADIUS_PX,
    SECTOR_VIEW_BASE_ICON_SIZE,
)

# --- Sector Utility Functions ---

def move_towards_position(current: Position, target: Position, max_distance: float) -> Position:
    """Moves from current position towards target position, limited by max_distance.
    Returns the new position after movement."""
    dist = distance(current, target)
    
    # If we're already close enough, return the target position
    if dist <= max_distance:
        return target
    
    # Calculate the direction vector
    dx = target.x - current.x
    dy = target.y - current.y
    
    # Normalize and scale by max_distance
    scale = max_distance / dist
    return Position(current.x + dx * scale, current.y + dy * scale)

def random_point_in_circle(radius: float) -> Position:
    """Generates a random Position within a circle of the given radius."""
    # Use sqrt for uniform distribution
    r_val = math.sqrt(random.random()) * radius
    angle = random.random() * 2 * math.pi
    x = r_val * math.cos(angle)
    y = r_val * math.sin(angle)
    return Position(x, y)

def random_point_in_sector() -> Position:
    """Generates a random Position within a sector circle (in logical coordinates)."""
    return random_point_in_circle(SECTOR_CIRCLE_RADIUS_LOGICAL)

def get_sector_pixel_center(pan_offset: Position = None, *, display_config=DEFAULT_DISPLAY_CONFIG) -> Position:
    """Returns the center of the sector view circle in screen pixel coordinates, incorporating pan offset."""
    if pan_offset is None:
        pan_offset = Position(0, 0)
    return Position(display_config.center.x + pan_offset.x, display_config.center.y + pan_offset.y)

def get_sector_pixel_radius(zoom: float = 1.0, *, display_config=DEFAULT_DISPLAY_CONFIG) -> float:
    """Returns the radius of the sector view circle in screen pixel coordinates for a given zoom level."""
    return display_config.sector_radius * zoom

def get_sector_pixel_circle(zoom: float = 1.0, pan_offset: Position = None, *, display_config=DEFAULT_DISPLAY_CONFIG) -> Circle:
    """Returns a Circle object representing the sector view boundary in screen pixel coordinates."""
    return Circle(get_sector_pixel_center(pan_offset, display_config=display_config), get_sector_pixel_radius(zoom, display_config=display_config))

def sector_radius_to_pixels(logical_radius: float, zoom: float = 1.0, *, display_config=DEFAULT_DISPLAY_CONFIG) -> float:
    """Converts a logical sector distance/radius to screen pixels."""
    return logical_radius * (display_config.sector_radius * zoom) / SECTOR_CIRCLE_RADIUS_LOGICAL

def pixels_to_sector_radius(pixel_radius: float, zoom: float = 1.0, *, display_config=DEFAULT_DISPLAY_CONFIG) -> float:
    """Converts a screen pixel distance/radius to logical sector distance."""
    return (pixel_radius / (display_config.sector_radius * zoom)) * SECTOR_CIRCLE_RADIUS_LOGICAL

def sector_coords_to_pixels(sector_pos: Position, zoom: float = 1.0, pan_offset: Position = None, *, display_config=DEFAULT_DISPLAY_CONFIG) -> Position:
    """Converts logical sector coordinates (e.g., x,y from +-SECTOR_CIRCLE_RADIUS_LOGICAL) to screen pixel coordinates."""
    center = get_sector_pixel_center(pan_offset, display_config=display_config)
    scale = (display_config.sector_radius * zoom) / SECTOR_CIRCLE_RADIUS_LOGICAL
    pixel_x = int(center.x + sector_pos.x * scale)
    pixel_y = int(center.y + sector_pos.y * scale)
    return Position(pixel_x, pixel_y)

def pixels_to_sector_coords(pixel_pos: Position, zoom: float = 1.0, pan_offset: Position = None, *, display_config=DEFAULT_DISPLAY_CONFIG) -> Position:
    """Converts screen pixel coordinates to logical sector coordinates."""
    center = get_sector_pixel_center(pan_offset, display_config=display_config)
    relative_x = pixel_pos.x - center.x
    relative_y = pixel_pos.y - center.y
    scale = SECTOR_CIRCLE_RADIUS_LOGICAL / (display_config.sector_radius * zoom)
    logical_x = relative_x * scale
    logical_y = relative_y * scale
    return Position(logical_x, logical_y)

def is_pixel_in_sector(pixel_pos: Position, zoom: float = 1.0, pan_offset: Position = None, *, display_config=DEFAULT_DISPLAY_CONFIG) -> bool:
    """Checks if a screen pixel coordinate falls within the visible sector circle."""
    return is_point_in_circle(pixel_pos, get_sector_pixel_circle(zoom, pan_offset, display_config=display_config))

def is_position_in_sector(sector_pos: Position) -> bool:
    """Checks if a logical sector coordinate falls within the logical sector circle boundary."""
    return is_point_in_circle(sector_pos, Circle(Position(0, 0), SECTOR_CIRCLE_RADIUS_LOGICAL))

def clamp_position_to_sector(sector_pos: Position) -> Position:
    """Clamps logical sector coordinates to stay within SECTOR_CIRCLE_RADIUS_LOGICAL."""
    return clamp_point_to_circle(sector_pos, Circle(Position(0, 0), SECTOR_CIRCLE_RADIUS_LOGICAL))

def get_minefield_dot_pixel_positions(position: Position, mines_remaining: int, zoom: float = 1.0, pan_offset: Position = None, *, display_config=DEFAULT_DISPLAY_CONFIG) -> list[tuple[int, int]]:
    """Calculates screen pixel (x, y) coordinates for all mine count dots/diamonds of a minefield."""
    n_dots = max(0, mines_remaining)
    if n_dots <= 0:
        return []
    obj_pixel_pos = sector_coords_to_pixels(position, zoom, pan_offset, display_config=display_config)
    dynamic_radius = display_config.sector_radius * zoom
    icon_dot_spacing_px = max(5, int(ICON_DOT_SPACING * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL))
    total_width = (n_dots - 1) * icon_dot_spacing_px
    start_x = obj_pixel_pos.x - total_width / 2
    return [(int(start_x + di * icon_dot_spacing_px), int(obj_pixel_pos.y)) for di in range(n_dots)]

def get_minefield_dot_radius_px(zoom: float = 1.0, *, display_config=DEFAULT_DISPLAY_CONFIG) -> int:
    """Calculates screen pixel radius for mine count dots/diamonds."""
    dynamic_radius = display_config.sector_radius * zoom
    return max(2, int(ICON_DOT_RADIUS * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL))


def sector_unit_min_icon_radius_px(hull_size: HullSize) -> float:
    """Return the minimum rendered pixel radius for a unit or construction site icon."""
    scale_factor = HULL_BASE_ICON_SCALES.get(hull_size, 1.0)
    return SECTOR_MIN_UNIT_ICON_RADIUS_PX * (0.7 + 0.3 * scale_factor)


def sector_unit_icon_radius_px(hull_size: HullSize, dynamic_radius: float) -> float:
    """Return the rendered pixel radius for a unit or construction site in sector view."""
    scale_factor = HULL_BASE_ICON_SCALES.get(hull_size, 1.0)
    raw_radius_px = SECTOR_VIEW_BASE_ICON_SIZE * scale_factor * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
    return max(sector_unit_min_icon_radius_px(hull_size), raw_radius_px)


def sector_celestial_icon_radius_px(logical_radius: float, dynamic_radius: float) -> float:
    """Return the rendered pixel radius for a solid celestial body icon in sector view."""
    raw_radius_px = logical_radius * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
    return max(SECTOR_MIN_CELESTIAL_ICON_RADIUS_PX, raw_radius_px)


def sector_minefield_radius_px(logical_radius: float, dynamic_radius: float) -> float:
    """Return the rendered pixel radius for a minefield perimeter circle in sector view."""
    raw_radius_px = logical_radius * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
    return max(SECTOR_MIN_MINEFIELD_RADIUS_PX, raw_radius_px)


def sector_object_icon_radius_px(obj: Any, logical_radius: float, dynamic_radius: float) -> float:
    """Return the rendered pixel radius for any sector view object icon."""
    from domain.construction_job import ConstructionJob
    from domain.deployables import Deployable
    from domain.minefields import Minefield
    from domain.units import Unit

    if isinstance(obj, (Unit, ConstructionJob)):
        raw_radius_px = logical_radius * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
        return max(sector_unit_min_icon_radius_px(obj.hull_size), raw_radius_px)
    if isinstance(obj, Deployable):
        return (
            SECTOR_DEPLOYABLE_GHOST_RING_RADIUS_PX
            if getattr(obj, 'kind', None) == 'ghost_fleet'
            else SECTOR_MIN_DEPLOYABLE_ICON_RADIUS_PX
        )
    if isinstance(obj, Minefield):
        return sector_minefield_radius_px(logical_radius, dynamic_radius)
    if not getattr(obj, 'is_solid', True):
        return logical_radius * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
    return sector_celestial_icon_radius_px(logical_radius, dynamic_radius)


