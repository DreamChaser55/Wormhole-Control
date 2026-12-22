"""Short outcome labels and map glyphs shared by the two strategic views."""
from __future__ import annotations

from collections import defaultdict
from math import cos, sin, pi

import pygame

from rendering.turn_scene import REVEAL
from rendering import tactical_style as style

CYAN = style.ACTIVE
MINT = style.GOOD
AMBER = style.CAUTION
WHITE = (244, 251, 255)
RED = (255, 99, 64)
VIOLET = (190, 149, 255)

# Text, accent, and sidebar priority. Distinct outlines carry the meaning without color.
RESULTS = {
    'capture': ('Colony captured', MINT, 0),
    'repulse': ('Invasion repelled', AMBER, 0),
    'capture_unit': ('Ship captured', MINT, 0),
    'loss': ('Unit destroyed', RED, 0),
    'found': ('Colony founded', MINT, 1),
    'build': ('Ship completed', CYAN, 1),
    'station': ('Station completed', CYAN, 1),
    'wing': ('Wing ready', CYAN, 2),
    'ion_bolt': ('Ship disabled', VIOLET, 1),
    'battery': ('Batteries deployed', MINT, 2),
    'cluster': ('Cluster blast', AMBER, 1),
    'scan_mines': ('Scan complete', CYAN, 2),
    'discovery': ('Minefield revealed', AMBER, 1),
    'deep_scan': ('Deep Scan active', CYAN, 2),
    'lance_charge': ('Lance charging', VIOLET, 1),
    'aegis_field': ('Aegis active', MINT, 2),
}


def outcome(event):
    if event.destroyed:
        return 'loss'
    if event.kind == 'build' and not event.end.mobile:
        return 'station'
    if event.kind == 'scan_mines' and event.revealed:
        return 'discovery'
    return event.kind


def captions(camera, events):
    """Newest first within each priority. Preserve opposite results at a shared star."""
    rows = {}
    for event in reversed(events):
        marker = event.subject
        if not camera.contains(marker):
            continue
        kind = outcome(event)
        place = marker.system if camera.mode == 'galaxy' else f'{marker.sector[0]}, {marker.sector[1]}'
        text, color, priority = RESULTS[kind]
        rows.setdefault((event.phase, place, kind), (priority, place, text, color, kind))
    return sorted(rows.values(), key=lambda row: row[0])


def glyph(surface, center, kind, size, tint):
    """Stroke a symbol on a 16-unit grid, also usable on the local map."""
    x, y = center
    width = max(1, round(size / 4))

    def point(dx, dy):
        return round(x + dx * size / 8), round(y + dy * size / 8)

    def line(*points, close=False):
        pygame.draw.lines(surface, tint, close, [point(*p) for p in points], width)

    def circle(dx, dy, r, fill=False):
        pygame.draw.circle(surface, tint, point(dx, dy), max(1, round(r * size / 8)), 0 if fill else width)

    if kind == 'capture':
        line((-5, 7), (-5, -7), (6, -4), (-5, 0))
        line((-7, 7), (0, 7))
    elif kind == 'found':
        line((-7, 6), (-7, 0), (0, -6), (7, 0), (7, 6), close=True)
        line((0, 6), (0, 1))
    elif kind in ('repulse', 'aegis_field'):
        line((0, 8), (-6, 2), (-6, -5), (0, -7), (6, -5), (6, 2), close=True)
        line((-3, -1), (3, -1))
        if kind == 'aegis_field':
            line((0, -4), (0, 2))
    elif kind == 'capture_unit':
        line((-3, -6), (-7, -6), (-7, 6), (-3, 6))
        line((3, -6), (7, -6), (7, 6), (3, 6))
        line((-3, 0), (-1, 3), (4, -3))
    elif kind == 'ion_bolt':
        line((2, -8), (-5, 1), (1, 1), (-2, 8), (6, -2), (0, -2))
    elif kind == 'station':
        line((-6, -6), (6, -6), (6, 6), (-6, 6), close=True)
        circle(0, 0, 2, True)
    elif kind == 'build':
        line((0, -7), (-6, 6), (0, 3), (6, 6), close=True)
    elif kind == 'wing':
        for offset in (-4, 3):
            line((-7, offset), (0, offset + 4), (7, offset))
    elif kind in ('cluster', 'battery'):
        for dx, dy in ((0, -4), (-5, 4), (5, 4)):
            if kind == 'cluster':
                circle(dx, dy, 3, True)
            else:
                line((dx-2, dy+2), (dx, dy-2), (dx+2, dy+2))
    elif kind in ('deep_scan', 'scan_mines', 'discovery'):
        circle(0, 0, 7)
        if kind == 'discovery':
            line((0, -4), (0, 0))
            circle(0, 3, 1, True)
        elif kind == 'deep_scan':
            line((-6, 0), (0, 0), (4, -5))
            circle(0, 0, 2, True)
        else:
            line((-4, 0), (-1, 3), (4, -3))
    elif kind == 'lance_charge':
        line((-7, 7), (4, -4))
        line((-3, -5), (5, -5), (5, 3))
    elif kind == 'loss':
        line((-5, -5), (5, 5))
        line((-5, 5), (5, -5))


def draw_symbols(surface, camera, actions, scale, impacts):
    groups = defaultdict(dict)
    for event, t in actions:
        if not (event.destroyed or event.kind in REVEAL) or not camera.contains(event.subject):
            continue
        at = impacts[event.subject.id] if event.destroyed else REVEAL[event.kind]
        if t < at:
            continue
        group = groups[camera.point(event.subject)]
        group[outcome(event)] = ((t-at) / (1-at), camera.clearance(event.subject))

    occupied = []
    for (x, y), group in groups.items():
        for kind in sorted(group, key=lambda k: RESULTS[k][2]):
            t, clearance = group[kind]
            tint = RESULTS[kind][1]
            r = max(9, round(scale * (12 + 2 * sin(pi * min(1., t * 1.8)))))
            # Prefer the upper right, then try the other corners and edges. Keep
            # home rings and adjacent symbols clear wherever the viewport permits.
            box = pygame.Rect(0, 0, 2*r + 4, 2*r + 4)
            distance = max(31*scale, clearance + r + 5*scale)
            if camera.mode == 'system':
                # The fleet icon packer fills the center of the hex at high zoom.
                distance = max(distance, camera.config.hex_size * camera.zoom)
            for i in range(8):
                angle = (-1 + 3*i) * pi / 4
                d = distance + 4*scale*(1.-t)**3
                box.center = (round(x + cos(angle)*d), round(y + sin(angle)*d))
                box.clamp_ip(camera.rect)
                if ((box.centerx-x)**2 + (box.centery-y)**2 >= (clearance+r)**2
                        and box.collidelist(occupied) < 0):
                    break
            else:
                continue
            occupied.append(box)
            center = box.center
            pygame.draw.circle(surface, (6, 18, 30), center, r)
            pygame.draw.circle(surface, tint, center, r, max(1, round(scale)))
            glyph(surface, center, kind, r * .64, tint)
