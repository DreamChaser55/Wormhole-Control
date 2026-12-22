"""Shared screen-space styling for the three tactical maps, playback and HUD."""
from functools import lru_cache
from typing import NamedTuple

import pygame

from constants import BLACK
from utils import resource_path

SEA = BLACK
RULE = (40, 68, 87)
LINK = (88, 140, 180)
PRIMARY = (231, 242, 250)
SECONDARY = (159, 185, 202)
ACTIVE = (103, 231, 255)
GOOD = (108, 237, 191)
CAUTION = (255, 197, 107)
DANGER = (255, 129, 116)
SENSOR = (76, 158, 187)
WEAPON = (227, 140, 101)
LABEL_SIZE = 12
LABEL_ZOOM = 1.5


class HudColors(NamedTuple):
    panel: tuple
    border: tuple
    raised: tuple
    rule: tuple
    accent: tuple


@lru_cache(maxsize=32)
def hud_colors(rgb):
    """Derive the HUD from the active player's RGB, keeping the original panel tint."""
    # Preserve the old slate blend and its baked opacity independently of the map.
    panel = tuple(round((int(base * .82 + value * .18) * 200 + backing * 55) / 255)
                  for base, value, backing in zip((12, 18, 30), rgb, (4, 4, 8)))
    border = tuple((base + value) // 2 for base, value in zip((50, 90, 140), rgb))
    # Lift dark hues for small text and the End Turn fill. The badge stays exact.
    r, g, b = rgb
    brightness = (3*r + 6*g + b) / 10
    lift = (160 - brightness) / (255 - brightness) if brightness < 160 else 0
    accent = tuple(round(c + (255-c)*lift) for c in rgb)
    raised = pygame.Color(panel).lerp(accent, .11)[:3]
    rule = pygame.Color(panel).lerp(accent, .33)[:3]
    return HudColors(panel, border, raised, rule, accent)


def hex_color(rgb):
    return '#%02X%02X%02X' % tuple(rgb[:3])


def ink(color):
    """Keep exact faction strokes. Lift only illegible text and annotation colors."""
    r, g, b = color[:3]
    if 3*r + 6*g + b < 1000:
        return tuple(round(c + (255-c)*.55) for c in (r, g, b))
    return r, g, b


@lru_cache(maxsize=2)
def _font_path(bold):
    face = 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
    return resource_path('fonts/dejavu-sans/' + face)


def font(size, bold=False):
    from rendering.drawing_utils import get_cached_font
    return get_cached_font(_font_path(bold), size)


@lru_cache(maxsize=512)
def text_image(text, color, face):
    """Measured type on a narrow opaque backing so grid and course lines recede."""
    return face.render(text, True, color, SEA)


def label(text, color, config, bold=False):
    return text_image(text, ink(color), font(max(11, round(LABEL_SIZE * config.text_scale)), bold))


def cloud(radius, color):
    """Feather each small cached weather particle before scaling the visible crop."""
    surface = pygame.Surface((radius*2, radius*2), pygame.SRCALPHA)
    for r in range(radius, 0, -max(1, radius//24)):
        opacity = round(color[3] * .64 * (1-(r/radius)**2)**2)
        pygame.draw.circle(surface, (*color[:3], opacity), (radius, radius), r)
    return surface


def viewport(game):
    rect = getattr(getattr(game, 'gui', None), 'galaxy_generation_rect', None)
    if isinstance(rect, pygame.Rect):
        return rect
    screen = getattr(game, 'screen', None)
    screen = screen.get_rect() if screen is not None else None
    return screen if isinstance(screen, pygame.Rect) else pygame.Rect(0, 0, 0, 0)
