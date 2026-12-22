"""Ownership decoration from the same disclosure view used by observations."""
import math
import pygame

from planetary_intel import displayed_owner, presentation_view


def draw_ownership_ring(surface, game, body, center, radius):
    view = presentation_view(game, body)
    owner = displayed_owner(game, body)
    color = tuple(owner.color) if owner is not None else None
    current = view.status == 'current'
    layers = getattr(game, 'playback_layers', None)
    if layers is not None:
        # Remember the exact map geometry even for an unclaimed body.
        layers.rings[body.id] = (center, radius, color, current)
        return
    draw_ring(surface, center, radius, color, current)


def draw_ring(surface, center, radius, color, current):
    if color is None:
        return
    if current:
        pygame.draw.circle(surface, color, center, radius, 1)
    else:
        color = tuple(round(channel * 0.55) for channel in color)
        rect = pygame.Rect(center[0] - radius, center[1] - radius, 2 * radius, 2 * radius)
        for segment in range(12):
            start = segment * math.tau / 12
            pygame.draw.arc(surface, color, rect, start, start + math.tau / 24, 1)
