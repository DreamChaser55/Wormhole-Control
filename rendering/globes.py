"""Orthographic graticules and stylized surface features, in the physical disc."""
import math

import pygame

from rendering.tactical_style import SEA

# Coastlines in fractions of the projected disc. Pure decoration, independent of intel.
_COASTS = (
    ((-.89,-.27),(-.74,-.55),(-.5,-.69),(-.29,-.65),(-.24,-.48),
     (-.11,-.39),(-.14,-.19),(-.34,-.16),(-.38,.04),(-.56,.12),
     (-.64,-.03),(-.78,-.05)),
    ((-.55,.16),(-.39,.1),(-.27,.25),(-.06,.29),(-.02,.44),
     (-.19,.56),(-.24,.76),(-.39,.83),(-.44,.55),(-.57,.4)),
    ((-.04,-.77),(.35,-.84),(.63,-.63),(.64,-.51),(.83,-.4),
     (.87,-.22),(.69,-.17),(.61,.01),(.49,-.13),(.31,-.08),
     (.17,-.28),(.04,-.25),(.1,-.44),(-.09,-.54)),
    ((.16,-.12),(.42,-.01),(.47,.13),(.58,.2),(.46,.29),
     (.35,.53),(.17,.56),(.16,.27),(-.01,.22),(-.04,.05)),
    ((.65,.35),(.8,.32),(.73,.55),(.6,.64),(.5,.53)),
)


def _mix(a, b, t):
    return tuple(round(x+(y-x)*t) for x, y in zip(a, b))


def _paint(surface, center, radius, tint, terrain):
    cx, cy = center
    ocean = _mix(SEA, tint, .12)
    land = _mix(SEA, tint, .31)
    grid = _mix(SEA, tint, .48)
    pygame.draw.circle(surface, ocean, center, radius)
    if radius >= 12:
        def point(x, y):
            return cx + round((x*.951 + y*.309)*(radius-1)), cy + round((y*.951 - x*.309)*(radius-1))

        if terrain:
            for coast in _COASTS:
                points = [point(x, y) for x, y in coast]
                pygame.draw.polygon(surface, land, points)
                if radius >= 45:
                    pygame.draw.aalines(surface, grid, True, points)
        # Sample only the front hemisphere. Both families terminate at the limb.
        n = 6 if radius >= 65 else 3
        samples = [math.pi*i/48 for i in range(-24, 25)]
        for index in range(1-n, n):
            angle = index*math.pi/(2*n)
            a, b = math.sin(angle), math.cos(angle)
            pygame.draw.aalines(surface, grid, False, [
                point(a*math.cos(t), .98*math.sin(t) + .19*math.cos(angle)*math.cos(t))
                for t in samples])
            pygame.draw.aalines(surface, grid, False, [
                point(b*math.sin(t), .98*a + .19*b*math.cos(t)) for t in samples])
    pygame.draw.circle(surface, tint, center, radius, 1)
    if radius >= 22:
        pygame.draw.arc(surface, _mix(tint, (255, 255, 255), .5),
                        (cx-radius, cy-radius, radius*2, radius*2), .8, 2.85, 2)


def globe(surface, center, radius, tint, terrain=False, cache=None):
    """Reuse stationary bodies within the Sector cache. Never allocate a giant disc."""
    if radius <= 0 or not surface.get_clip().colliderect(
            center[0]-radius, center[1]-radius, radius*2, radius*2):
        return
    if cache is None or radius > 768:
        _paint(surface, center, radius, tint, terrain)
        return
    key = ('globe', radius, tuple(tint), terrain)
    sprite = cache.get(key)
    if sprite is None:
        sprite = pygame.Surface((radius*2+2, radius*2+2), pygame.SRCALPHA)
        _paint(sprite, (radius+1, radius+1), radius, tint, terrain)
        cache.put(key, sprite)
    surface.blit(sprite, sprite.get_rect(center=center))
