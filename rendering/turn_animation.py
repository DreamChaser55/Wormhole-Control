"""Draw turn effects from a sampled timeline. No game rules, live objects or random draws."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import cos, sin, pi, hypot

import pygame

from constants import HullSize, HULL_BASE_ICON_SCALES
from geometry import Position
from rendering.drawing_utils import draw_selection_brackets, draw_shape, hull_dots
from rendering.label_layout import LabelLayout
from rendering import tactical_style as style
from rendering.turn_scene import (Camera, FIRE, IMPACT, JUMPS, LANDINGS, MOTION, REVEAL,
                                  Timeline, impact_time, last_impacts)
from rendering.turn_symbols import (AMBER, CYAN, MINT, RED, RESULTS, VIOLET, WHITE, captions,
                                    draw_symbols, glyph, outcome)
from sector_utils import sector_celestial_icon_radius_px, sector_unit_icon_radius_px
from turn_effects import Marker

INK = style.PRIMARY
MUTED = style.SECONDARY
COLORS = {'beam': CYAN, 'lance': VIOLET, 'mass_driver': (255, 225, 146),
          'missile': AMBER, 'flak': AMBER, 'bombard': RED, 'redirect': VIOLET,
          'environment': VIOLET, 'instability': VIOLET, 'mine': RED}


def _mix(a, b, t):
    return round(a[0] + (b[0] - a[0]) * t), round(a[1] + (b[1] - a[1]) * t)


def _shade(color, intensity):
    return tuple(round(c * min(1., max(0., intensity))) for c in color)


def _ray(center, angle, radius):
    return round(center[0] + radius * cos(angle)), round(center[1] + radius * sin(angle))


@lru_cache(maxsize=96)
def _falloff(color, radius):
    # At most 4 MiB even if every cached light uses the maximum radius.
    image = pygame.Surface((2*radius, 2*radius))
    for r in range(radius, 0, -1):
        intensity = .44 * (1-r/radius)**2
        pygame.draw.circle(image, _shade(color, intensity), (radius, radius), r)
    return image


def _glow(surface, point, color, size):
    radius = min(48, round(size))
    if radius < 3 or not surface.get_clip().colliderect(
            point[0]-radius, point[1]-radius, 2*radius, 2*radius):
        return
    image = _falloff(color, radius)
    surface.blit(image, image.get_rect(center=point), special_flags=pygame.BLEND_RGB_ADD)


def _flash(surface, point, t, color, size, *, explosion=False, shield=False):
    """Expanding shock front and ballistic sparks, or the arc of a deflection."""
    if t < 0 or t >= 1:
        return
    radius = size * (0.18 + .82 * (1 - (1 - t) ** 3))
    fade = 1 - t * t
    if shield:
        box = pygame.Rect(0, 0, radius * 2, radius * 2)
        box.center = point
        pygame.draw.arc(surface, _shade(CYAN, fade), box, -.7, 3.9, max(1, round(3 * fade)))
        return
    tint = _shade(color, fade)
    pygame.draw.circle(surface, tint, point, max(2, round(radius)), 1)
    if explosion:
        _glow(surface, point, color, size*1.35*fade)
        pygame.draw.circle(surface, _shade(RED, fade), point, round(radius * .72), 2)
    for i in range(15 if explosion else 6):
        angle = i * 2.4 + .3
        r = radius * (.86 + (i * 7 % 11) * .062)
        pygame.draw.aaline(surface, tint, _ray(point, angle, r * (.34 + .55*t)), _ray(point, angle, r))
    core = round(size * .45 * (1-t) ** 2)
    if core:
        pygame.draw.circle(surface, tint, point, core)
        pygame.draw.circle(surface, WHITE, point, max(1, round(core * .58)))


def _portal(surface, point, t, scale, arrival):
    if not 0 <= t <= 1:
        return
    color = MINT if arrival else CYAN
    strength = sin(pi*t) ** .5
    radius = (8 + 20 * (t if arrival else 1 - t)) * scale
    if strength < .02:
        return
    _glow(surface, point, color, 31*scale*strength)
    for ring in range(2):
        r = radius + 5 * ring * scale
        box = pygame.Rect(0, 0, r*2, r*2)
        box.center = point
        for arm in range(3):
            a = 2*pi*arm/3 + t * (2 if ring else -2)
            pygame.draw.arc(surface, _shade(color, strength), box, a, a + 1.53, max(1, round(scale*1.6)))
    half = round(scale * 37 * strength)
    x, y = point
    pygame.draw.line(surface, _shade(color, strength), (x-half, y), (x+half, y), 1)
    pygame.draw.circle(surface, _shade(WHITE, strength), point, round(5 * scale * strength))


def _weapon(surface, kind, a, b, t, scale):
    color = COLORS[kind]
    travel = IMPACT[kind]
    if kind in ('beam', 'lance'):
        power = min(1., t / .09, (.81-t)/.37)
        if power <= 0:
            return
        width = scale * power * (2 if kind == 'lance' else 1)
        _glow(surface, a, color, 17*width)
        for weight, tint in ((5, _shade(color, .24*power)), (2, _shade(color, .78*power)), (1, _shade(WHITE, power))):
            pygame.draw.line(surface, tint, a, b, max(1, round(weight * width)))
        pygame.draw.circle(surface, _shade(WHITE, power), a, round(4 * width))
    elif t < travel:
        u = t / travel
        if kind in ('missile', 'bombard'):
            u = .35 * u + .65 * u * u
        head = _mix(a, b, u)
        length = .32 if kind == 'missile' else .14
        _glow(surface, head, color, scale * (15 if kind == 'missile' else 9))
        for i in range(6):
            tail = _mix(a, b, max(0, u - length * (6-i)/6))
            tip = _mix(a, b, max(0, u - length * (5-i)/6))
            pygame.draw.line(surface, _shade(color, .16 + .14*i), tail, tip, max(1, round(scale * 2)))
        pygame.draw.circle(surface, color, head, max(2, round(scale * (4 if kind == 'missile' else 2))))
        pygame.draw.circle(surface, WHITE, head, max(1, round(scale * 1.6)))
    if t < .16:
        _glow(surface, a, color, 15*scale*(1-t/.16))
        pygame.draw.circle(surface, color, a, round(4 * scale * (1 - t / .16)))


def _wake(surface, a, b, point, t, scale, color):
    """A short engine plume keeps small motions visible on a zoomed out map."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    distance = hypot(dx, dy)
    if distance < 1 or t <= 0 or t >= 1:
        return
    dx, dy = dx/distance, dy/distance
    strength = sin(pi*t) ** .5
    x, y = point
    # Sample the past trajectory with the same easing as the icon. The wake
    # cannot run behind the departure point, even on a clipped, short move.
    tail = max(0., t - .42)
    previous = _mix(a, b, tail * tail * (3 - 2*tail))
    for i in range(1, 10):
        u = tail + (t - tail)*i/9
        sample = _mix(a, b, u*u*(3 - 2*u))
        pygame.draw.aaline(surface, _shade(color, strength * i/12), previous, sample)
        previous = sample
    extent = min(hypot(x-a[0], y-a[1]), 22 * scale * strength)
    tip = (round(x - dx * extent), round(y - dy * extent))
    _glow(surface, _mix(point, tip, .34), color, 15*scale*strength)
    _glow(surface, _mix(point, tip, .8), color, 9*scale*strength)
    for sign in (-1, 1):
        side = sign * 2.5 * scale * strength
        edge = (round(x + dy*side), round(y - dx*side))
        pygame.draw.aaline(surface, _shade(color, strength * .7), edge, tip)
    pygame.draw.aaline(surface, _shade(WHITE, strength), point, _mix(point, tip, .62))


@dataclass(frozen=True)
class Icon:
    marker: Marker
    point: tuple[int, int]
    size: float = 1.


def _motion(camera, event, t):
    """Return one icon at the current position. Never interpolate a jump across space."""
    a, b = camera.point(event.start), camera.point(event.end)
    kind = event.kind
    if kind in JUMPS:
        if t < .5:
            return Icon(event.start, a, 1 - 2*t) if a else None
        return Icon(event.end, b, 2*t - 1) if b else None
    if kind == 'hide' or b is None:
        return Icon(event.start, a, 1-t) if a else None
    if kind == 'emerge' or a is None:
        return Icon(event.end, b, t)
    # Ease to rest while preserving the recorded endpoints.
    u = t*t*(3 - 2*t)
    size = 1-u if kind == 'dock' else (u if kind in ('launch', 'battery') else 1.)
    return Icon(event.subject, _mix(a, b, u), size)


def sector_icons(camera, markers, actions):
    """Sampled separately so hit timing and movement can be checked without a display."""
    icons = {uid: Icon(m, camera.point(m)) for uid, m in (markers or {}).items()}
    moving = set()
    deaths = set()
    pending = set()
    for event, t in actions:
        uid = event.subject.id
        if event.kind in MOTION:
            if uid in moving and t <= 0:
                continue
            moving.add(uid)
            icons[uid] = _motion(camera, event, t)
        elif event.kind in REVEAL:
            if event.kind == 'capture_unit':
                marker = event.end if t >= REVEAL[event.kind] else event.prior
                if marker:
                    icons[uid] = Icon(marker, camera.point(marker))
            elif event.kind == 'build' and t >= REVEAL[event.kind]:
                icons[uid] = Icon(event.end, camera.point(event.end))
            elif event.kind == 'deep_scan' and t >= REVEAL[event.kind]:
                for contact in event.revealed:
                    if contact.id not in moving:
                        icons.setdefault(contact.id, Icon(contact, camera.point(contact)))
        else:
            if markers is not None and event.subject.hull is not None and uid not in icons:
                icons[uid] = Icon(event.subject, camera.point(event.subject))
            if t < impact_time(event):
                pending.add(uid)
            if event.destroyed:
                deaths.add(uid)
    for uid in deaths - pending:
        icons.pop(uid, None)
    return [icon for icon in icons.values() if icon and icon.point and icon.size > .02]


def _draw_icon(surface, camera, icon, labels, priority):
    marker, point = icon.marker, icon.point
    radius = sector_unit_icon_radius_px(marker.hull, camera.config.sector_radius * camera.zoom) * icon.size
    if not camera.rect.inflate(2*radius, 2*radius).collidepoint(point):
        return
    shape = 'triangle' if marker.mobile else 'square'
    if marker.hull == HullSize.STRIKECRAFT_WING:
        shape = 'strikecraft_wing'
    color = _shade(marker.color, icon.size)
    position = Position(*point)
    draw_shape(surface, shape, color, position, radius)
    bottom = hull_dots(surface, marker.hull, shape, color, position, radius,
                       camera.config.sector_radius * camera.zoom * icon.size)
    if camera.zoom >= style.LABEL_ZOOM:
        bounds = pygame.Rect(0, 0, round(2*radius)+2, round(2*radius)+2)
        bounds.center = point
        bounds.height = max(bounds.height, round(bottom) - bounds.top)
        labels.contact(marker.id, marker.name if icon.size > .8 else '', marker.color,
                       bounds, camera.config, priority)


def _impact(surface, event, a, b, t, scale):
    """Match the contact to the projectile, including the time of a redirected hit."""
    if not 0 <= t < 1:
        return
    kind = event.kind
    color = COLORS.get(kind, AMBER)
    strength = 1 - t*t
    tint = _shade(color, strength)
    if event.deflected:
        _flash(surface, b, t, color, 19*scale, shield=True)
    elif kind == 'redirect':
        if a:
            pygame.draw.line(surface, tint, a, b, max(1, round(2*scale*strength)))
            pygame.draw.circle(surface, WHITE, _mix(a, b, t), max(1, round(3*scale)))
        _flash(surface, b, t, color, 17*scale, shield=True)
    elif kind in ('beam', 'lance'):
        length = (23 if kind == 'lance' else 14) * scale * strength
        for axis in (0, pi / 2):
            pygame.draw.aaline(surface, tint, _ray(b, axis, length), _ray(b, axis, -length))
        pygame.draw.circle(surface, WHITE, b, max(1, round(length * .29)))
    elif kind == 'mass_driver':
        for i in range(9):
            angle = 2.4 * i
            distance = (6 + t * (10 + i % 4 * 4)) * scale
            pygame.draw.aaline(surface, tint, _ray(b, angle, distance * (.35 + .5*t)),
                               _ray(b, angle, distance))
    elif kind == 'flak':
        for i in range(4):
            _flash(surface, _ray(b, i*2.4, 9*scale), t*1.35 - i*.11, color, 7*scale)
    else:
        size = 27 if kind in ('missile', 'mine', 'bombard') else 13
        _flash(surface, b, t, color, size*scale)
        if kind == 'missile':
            pygame.draw.circle(surface, tint, b, round(size*scale*(.6+t*.7)), 1)


def _special(surface, camera, event, a, b, t, scale):
    kind = event.kind
    at = REVEAL[kind]
    result = outcome(event)
    color = RESULTS[result][1]
    strength = sin(pi*t) ** .5
    width = max(1, round(2*scale))
    if kind in LANDINGS or kind in ('capture_unit', 'build'):
        rim = 0
        if kind in LANDINGS:
            rim = int(sector_celestial_icon_radius_px(event.radius, camera.config.sector_radius*camera.zoom)) + 3
        if a and (t < at or kind == 'build'):
            # Both outcomes share the same approach until the troops land.
            u = min(1., t / at)
            for i in range(3):
                tail = max(0., u - i*.12)
                tip = _mix(a, b, tail)
                pygame.draw.aaline(surface, _shade(CYAN, .8 - i*.2), _mix(a, b, max(0., tail-.19)), tip)
                pygame.draw.circle(surface, WHITE if not i else CYAN, tip, width)
        if kind == 'build' and t < at:
            _flash(surface, b, t / at, CYAN, 19*scale)
        if t >= at:
            progress = (t-at) / (1-at)
            if kind == 'repulse':
                _flash(surface, b, progress, color, rim+16*scale, shield=True)
                if a:
                    end = _mix(b, a, progress * .5)
                    for i in range(4):
                        tip = _ray(end, i*2.4, 17*progress*scale)
                        pygame.draw.aaline(surface, _shade(AMBER, 1-progress), _mix(b, tip, .68), tip)
            else:
                r = rim + (6 + 16*(1-progress)**2) * scale
                pygame.draw.circle(surface, _shade(color, .4+.6*strength), b, round(r), width)
            if kind == 'capture_unit':
                side = round(26 * scale)
                box = pygame.Rect(0, 0, side, side)
                box.center = b
                draw_selection_brackets(surface, event.end.color, box)
            badge = _ray(b, -pi/4, rim+24*scale)
            pygame.draw.circle(surface, (6, 18, 30), badge, round(13*scale))
            pygame.draw.circle(surface, color, badge, round(13*scale), width)
            glyph(surface, badge, result, 8*scale, color)
    elif kind == 'ion_bolt':
        if a and t < .76:
            # Deterministic displacement perpendicular to the shot.
            points = [a]
            angle = int(t*22)
            for i in range(1, 13):
                u = min(t / at, 1.) * i / 12
                pos = _mix(a, b, u)
                if i < 12:
                    pos = _ray(pos, angle + i*2.7, scale*6*strength)
                points.append(pos)
            pygame.draw.lines(surface, VIOLET, False, points, width+1)
            pygame.draw.aalines(surface, WHITE, False, points)
        if t >= at:
            glyph(surface, _ray(b, -pi/4, 20*scale), kind, 10*scale, color)
    elif kind in ('scan_mines', 'deep_scan', 'aegis_field', 'cluster'):
        radius = camera.radius(event.radius)
        if kind == 'cluster':
            u = min(1., max(0., (t-at) / .42))
            _flash(surface, b, t, AMBER, min(radius, 42*scale))
            if t < at:
                return
            for i in range(6):
                tip = _ray(b, i*pi/3, radius*u)
                pygame.draw.circle(surface, _shade(WHITE, strength), tip, width)
        elif kind == 'aegis_field':
            u = 1 - (1-t)**3
            strength = .4 + .6*strength
        else:
            u = min(1., t / .79)
            for i in range(4):
                tip = _ray(b, 2*pi*t - i*.09, radius*u)
                pygame.draw.aaline(surface, _shade(color, strength*(1-i*.25)), b, tip)
            if kind == 'scan_mines':
                for field in event.revealed:
                    point = camera.point(field)
                    if point and hypot(point[0]-b[0], point[1]-b[1]) <= radius*u + 1:
                        glyph(surface, point, 'discovery', 12*scale, AMBER)
        pygame.draw.circle(surface, _shade(color, strength), b, max(1, round(radius*u)), width)
    elif kind == 'lance_charge':
        for i in range(6):
            angle = i*pi/3 + 2*t
            r = (10 + (1-t)**2*38)*scale
            pygame.draw.line(surface, VIOLET, _ray(b, angle, r+10*scale), _ray(b, angle, r), width)
        pygame.draw.circle(surface, WHITE, b, max(1, round(9*scale*strength)), width)
    elif kind == 'wing':
        glyph(surface, _ray(b, -pi/2, 20*scale), 'wing', (6+5*strength)*scale, CYAN)
        pygame.draw.circle(surface, _shade(CYAN, strength), b, round((10+8*t)*scale), width)


def _sector(surface, camera, markers, actions, scale, outcomes, labels):
    impacts = last_impacts(e for e, _ in actions)
    for event, t in actions:
        if event.kind not in MOTION:
            continue
        a, b = camera.point(event.start), camera.point(event.end)
        if event.kind in JUMPS:
            portal_scale = scale * (.62 if event.variant == 'micro' else 1.)
            if a:
                _portal(surface, a, t*2, portal_scale, False)
            if b:
                _portal(surface, b, t*2-1, portal_scale, True)
        elif a and b:
            color = VIOLET if event.kind == 'pull' else CYAN
            p = _motion(camera, event, t).point
            _wake(surface, a, b, p, t, scale, color)
            if event.kind == 'pull' and camera.point(event.tug):
                tug = camera.point(event.tug)
                pygame.draw.aaline(surface, _shade(color, .85), p, tug)
                pygame.draw.circle(surface, color, _mix(p, tug, (3*t) % 1), max(1, round(2*scale)))
            if event.kind == 'battery':
                _flash(surface, b, (t-.6)/.4, MINT, 12*scale)
        elif a or b:
            _flash(surface, a or b, t, MINT, 18*scale)
    icons = sector_icons(camera, markers, actions)
    if outcomes:
        moving = {icon.marker.id: icon.point for icon in icons}
        active = {id(e) for e, _ in actions}
        for event in outcomes:
            if event.kind == 'aegis_field' and id(event) not in active and event.end.id in moving:
                pygame.draw.circle(surface, event.end.color, moving[event.end.id],
                                   max(1, round(camera.radius(event.radius))), 2)
            if event.kind == 'scan_mines' and id(event) not in active:
                for field in event.revealed:
                    point = camera.point(field)
                    if point:
                        glyph(surface, point, 'discovery', 9*scale, AMBER)
    pulses = {}
    contacts = {}
    losses = {}
    for event, t in actions:
        if event.kind in MOTION:
            continue
        a, b = camera.point(event.start), camera.point(event.end)
        if event.kind in REVEAL:
            if b:
                _special(surface, camera, event, a, b, t, scale)
            continue
        if a and b and event.kind in FIRE:
            _weapon(surface, event.kind, a, b, t, scale)
        if b is None:
            continue
        hit = impact_time(event)
        u = (t-hit)/.28
        if event.kind != 'loss' and 0 <= u < 1:
            # One light per hit location even when dozens of projectiles converge.
            if b not in pulses or u < pulses[b][0]:
                pulses[b] = (u, COLORS.get(event.kind, AMBER))
            origin = a if event.kind == 'redirect' else None
            contacts[b, event.kind, event.deflected, origin] = (event, a, b, u)
        if event.destroyed:
            last = impacts[event.subject.id]
            losses[event.subject.id] = (b, (t-last)/(1-last))

    for point, (progress, color) in pulses.items():
        _glow(surface, point, color, 28*scale*(1-progress))
    for contact in contacts.values():
        _impact(surface, *contact, scale)
    for point, progress in losses.values():
        _flash(surface, point, progress, AMBER, 36*scale, explosion=True)

    active = {m.id for event, _ in actions for m in (event.start, event.end) if m}
    for icon in sorted(icons, key=lambda i: HULL_BASE_ICON_SCALES[i.marker.hull], reverse=True):
        _draw_icon(surface, camera, icon, labels, 1 if icon.marker.id in active else 2)


def _overview(surface, camera, actions, scale):
    # Coalesce simultaneous activity in packed hexes or systems without exposing counts.
    pulses = {}
    impacts = last_impacts(e for e, _ in actions)
    for event, t in actions:
        if event.kind in JUMPS:
            points = ((event.start, t*2, CYAN), (event.end, t*2-1, MINT))
        else:
            color = CYAN if event.kind in MOTION else AMBER
            if event.kind in REVEAL:
                color = RESULTS[outcome(event)][1] if t >= REVEAL[event.kind] else CYAN
            elif event.destroyed and t >= impacts[event.subject.id]:
                color = RED
            points = ((event.subject, t, color),)
        for marker, progress, color in points:
            if not 0 <= progress <= 1 or not camera.contains(marker):
                continue
            key = camera.point(marker)
            if key not in pulses or color == RED:
                pulses[key] = (marker, progress, color, event.kind in JUMPS and marker is event.start)
    for point, (marker, t, color, inward) in pulses.items():
        strength = sin(pi*t)
        if strength <= .01:
            continue
        tint = _shade(color, .3 + .7*strength)
        if camera.mode == 'system':
            pygame.draw.polygon(surface, tint, camera.vertices(marker), max(1, round(3*scale*strength)))
        base = max(8*scale, camera.clearance(marker) + 2*scale)
        radius = round(base + 19*(1-t if inward else t)*scale)
        pygame.draw.circle(surface, tint, point, radius, max(1, round(2*scale)))
    draw_symbols(surface, camera, actions, scale, impacts)


def draw_actions(surface, camera: Camera, actions, markers, *, layers=None, outcomes=(), labels=None):
    old_clip = surface.get_clip()
    try:
        surface.set_clip(old_clip.clip(camera.rect))
        scale = max(.8, camera.config.height/720)
        finish_names = labels is None and camera.mode == 'sector'
        if finish_names:
            labels = layers.labels if layers else LabelLayout()
            labels.begin(camera.rect, protected=layers.protected if layers else ())
        if layers is not None:
            layers.draw(surface, outcomes)
            if camera.mode == 'system':
                layers.draw_fleets(surface, sector_icons(camera, markers, actions), camera.config)
        if camera.mode == 'sector':
            _sector(surface, camera, markers, actions, scale, outcomes, labels)
            if finish_names:
                labels.draw(surface)
        else:
            _overview(surface, camera, actions, scale)
    finally:
        surface.set_clip(old_clip)


def draw_turn(screen, timeline: Timeline, elapsed):
    sample = timeline.sample(elapsed)
    if sample is None:
        return False

    scene = timeline.scene
    camera = scene.camera
    stage, progress = sample
    hud = scene.hud
    screen.fill(hud.panel)
    screen.blit(scene.background, camera.rect, camera.rect)
    actions = stage.actions(progress)
    outcomes = timeline.revealed(elapsed)
    draw_actions(screen, camera, actions, stage.markers, layers=scene.layers, outcomes=outcomes)

    # Replace the normal HUD. Its widgets already belong to the incoming player.
    rect = camera.rect
    scale = screen.get_height()/720
    pad = round(18*scale)
    side = rect.right + pad
    pygame.draw.line(screen, hud.border, rect.topright, rect.bottomright)
    pygame.draw.line(screen, hud.border, rect.topleft, rect.topright)
    pygame.draw.line(screen, hud.border, rect.bottomleft, rect.bottomright)

    def label(value, x, y, size=13, color=INK, bold=False, limit=None):
        font = style.font(round(size*scale), bold)
        if limit and font.size(value)[0] > limit:
            while value and font.size(value + '…')[0] > limit:
                value = value[:-1]
            value += '…'
        image = font.render(value, True, color)
        screen.blit(image, image.get_rect(midleft=(x, y)))

    title = 'Galaxy' if camera.mode == 'galaxy' else camera.system
    if camera.mode == 'sector':
        title += f'   /   Sector {camera.sector[0]}, {camera.sector[1]}'
    label(title, pad, rect.top//2, 14, INK, True, rect.width - 2*pad)
    label(f'TURN {scene.turn}', side, rect.top//2, 12, hud.accent, True)
    limit = screen.get_width() - side - pad
    label(scene.player, side, rect.top + 2*pad, 19, WHITE, True, limit)
    label('TURN SEQUENCE', side, rect.top + 5*pad, 11, MUTED, True)
    step = round(min(34, 300 / len(timeline.stages))*scale)
    for index, item in enumerate(timeline.stages):
        y = rect.top + 7*pad + step*index
        active = item is stage
        color = hud.accent if active else MINT if item.start < stage.start else MUTED
        dot = (side + round(4*scale), y)
        pygame.draw.circle(screen, color, dot, max(2, round(4*scale)), 1 if item.start > stage.start else 0)
        label(item.label, side + pad, y, 14, WHITE if active else color, active, limit - pad)
    rows = captions(camera, outcomes) if camera.mode != 'sector' else []
    if rows:
        y += 2*pad
        label('OUTCOMES', side, y, 11, MUTED, True)
        for _, place, result, color, symbol in rows:
            y += round(26*scale)
            if y + pad > rect.bottom:
                break
            glyph(screen, (side + round(6*scale), y), symbol, 6*scale, color)
            label(f'{result}  ·  {place}', side + pad, y, 12, color, True, limit - pad)
    bottom = (screen.get_height()+rect.bottom)//2
    label(stage.label, pad, bottom, 13, hud.accent, True)
    left = round(185 * scale)
    right = rect.right - pad
    pygame.draw.line(screen, hud.rule, (left, bottom), (right, bottom), max(2, round(3*scale)))
    x = left + round((right-left) * elapsed/timeline.seconds)
    pygame.draw.line(screen, hud.accent, (left, bottom), (x, bottom), max(2, round(3*scale)))
    label('Enter to skip', side, bottom, 14, WHITE, True)
    return True
