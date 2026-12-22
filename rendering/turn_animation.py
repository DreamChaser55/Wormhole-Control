"""Draw turn effects from a sampled timeline. No game rules, live objects or random draws."""
from __future__ import annotations

from dataclasses import dataclass
from math import cos, sin, pi, hypot

import pygame

from constants import HullSize, HULL_BASE_ICON_SCALES
from geometry import Position
from rendering.drawing_utils import draw_shape, get_cached_font
from rendering.turn_scene import Camera, FIRE, JUMPS, MOTION, Timeline
from sector_utils import sector_unit_icon_radius_px
from turn_effects import Marker
from utils import resource_path

CYAN = (85, 220, 255)
MINT = (103, 255, 197)
AMBER = (255, 177, 82)
WHITE = (244, 251, 255)
RED = (255, 99, 64)
VIOLET = (190, 149, 255)
INK = (211, 231, 244)
MUTED = (130, 161, 181)
DIM = (49, 73, 94)
COLORS = {'beam': CYAN, 'lance': VIOLET, 'mass_driver': (255, 225, 146),
          'missile': AMBER, 'flak': AMBER, 'bombard': RED, 'redirect': VIOLET,
          'environment': VIOLET, 'instability': VIOLET, 'mine': RED}
IMPACT = {'beam': .18, 'lance': .32, 'mass_driver': .45, 'missile': .72,
          'flak': .33, 'bombard': .55, 'redirect': .45}


def _mix(a, b, t):
    return round(a[0] + (b[0] - a[0]) * t), round(a[1] + (b[1] - a[1]) * t)


def _shade(color, intensity):
    return tuple(round(c * min(1., max(0., intensity))) for c in color)


def _ray(center, angle, radius):
    return round(center[0] + radius * cos(angle)), round(center[1] + radius * sin(angle))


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
        for weight, tint in ((7, _shade(color, .28*power)), (3, _shade(color, power)), (1, _shade(WHITE, power))):
            pygame.draw.line(surface, tint, a, b, max(1, round(weight * width)))
        pygame.draw.circle(surface, _shade(WHITE, power), a, round(4 * width))
    elif t < travel:
        u = t / travel
        if kind in ('missile', 'bombard'):
            u = .35 * u + .65 * u * u
        head = _mix(a, b, u)
        length = .32 if kind == 'missile' else .14
        for i in range(6):
            tail = _mix(a, b, max(0, u - length * (6-i)/6))
            tip = _mix(a, b, max(0, u - length * (5-i)/6))
            pygame.draw.line(surface, _shade(color, .16 + .14*i), tail, tip, max(1, round(scale * 2)))
        pygame.draw.circle(surface, color, head, max(2, round(scale * (4 if kind == 'missile' else 2))))
        pygame.draw.circle(surface, WHITE, head, max(1, round(scale * 1.6)))
    if t < .16:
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
    extent = min(distance, 22 * scale) * strength
    tip = (round(x - dx * extent), round(y - dy * extent))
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
    size = 1-u if kind == 'dock' else (.15 + .85*u if kind == 'launch' else 1.)
    return Icon(event.subject, _mix(a, b, u), size)


def _impact_time(event):
    return IMPACT.get(event.kind, .05) if event.start else .05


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
        else:
            if markers is not None and event.subject.hull is not None and uid not in icons:
                icons[uid] = Icon(event.subject, camera.point(event.subject))
            if t < _impact_time(event):
                pending.add(uid)
            if event.destroyed:
                deaths.add(uid)
    for uid in deaths - pending:
        icons.pop(uid, None)
    return [icon for icon in icons.values() if icon and icon.point and icon.size > .02]


def _draw_icon(surface, camera, icon):
    marker, point = icon.marker, icon.point
    radius = sector_unit_icon_radius_px(marker.hull, camera.config.sector_radius * camera.zoom) * icon.size
    if not camera.rect.inflate(2*radius, 2*radius).collidepoint(point):
        return
    shape = 'triangle' if marker.mobile else 'square'
    if marker.hull == HullSize.STRIKECRAFT_WING:
        shape = 'strikecraft_wing'
    draw_shape(surface, shape, _shade(marker.color, icon.size), Position(*point), radius)
    if camera.zoom >= 1.5 and icon.size > .8:
        font = get_cached_font(None, max(14, round(12*camera.config.text_scale)))
        label = font.render(marker.name, True, marker.color)
        surface.blit(label, label.get_rect(midtop=(point[0], point[1] + radius + 9)))


def _sector(surface, camera, markers, actions, scale):
    impacts = {}
    for event, t in actions:
        if event.kind not in MOTION:
            uid = event.subject.id
            impacts[uid] = max(impacts.get(uid, 0), _impact_time(event))
            continue
        a, b = camera.point(event.start), camera.point(event.end)
        if event.kind in JUMPS:
            if a:
                _portal(surface, a, t*2, scale, False)
            if b:
                _portal(surface, b, t*2-1, scale, True)
        elif a and b:
            color = VIOLET if event.kind == 'pull' else CYAN
            p = _motion(camera, event, t).point
            _wake(surface, a, b, p, t, scale, color)
            if event.kind == 'pull':
                pygame.draw.aaline(surface, _shade(color, .85), p, b)
        elif a or b:
            _flash(surface, a or b, t, MINT, 18*scale)
    icons = sector_icons(camera, markers, actions)
    for icon in sorted(icons, key=lambda i: HULL_BASE_ICON_SCALES[i.marker.hull], reverse=True):
        _draw_icon(surface, camera, icon)
    for event, t in actions:
        if event.kind in MOTION:
            continue
        a, b = camera.point(event.start), camera.point(event.end)
        if a and b and event.kind in FIRE:
            _weapon(surface, event.kind, a, b, t, scale)
        if b is None:
            continue
        hit = _impact_time(event)
        if event.kind != 'loss':
            size = 23 if event.kind in ('mine', 'lance', 'bombard') else 14
            _flash(surface, b, (t-hit)/.28, COLORS.get(event.kind, AMBER), size*scale, shield=event.deflected)
        if event.destroyed:
            last = impacts[event.subject.id]
            _flash(surface, b, (t-last)/(1-last), AMBER, 36*scale, explosion=True)


def _overview(surface, camera, actions, scale):
    # Coalesce simultaneous activity in packed hexes or systems without exposing counts.
    pulses = {}
    for event, t in actions:
        if event.kind in JUMPS:
            points = ((event.start, t*2, CYAN), (event.end, t*2-1, MINT))
        else:
            color = CYAN if event.kind in MOTION else RED if event.destroyed else AMBER
            points = ((event.subject, t, color),)
        for marker, progress, color in points:
            if not 0 <= progress <= 1 or not camera.contains(marker):
                continue
            key = camera.point(marker)
            if key not in pulses or color == RED:
                pulses[key] = (marker, progress, color)
    for point, (marker, t, color) in pulses.items():
        strength = sin(pi*t)
        if strength <= .01:
            continue
        tint = _shade(color, .3 + .7*strength)
        if camera.mode == 'system':
            pygame.draw.polygon(surface, tint, camera.vertices(marker), max(1, round(3*scale*strength)))
        radius = round((8 + 19*t)*scale)
        pygame.draw.circle(surface, tint, point, radius, max(1, round(2*scale)))


def draw_actions(surface, camera: Camera, actions, markers):
    old_clip = surface.get_clip()
    try:
        surface.set_clip(old_clip.clip(camera.rect))
        scale = max(.8, camera.config.height/720)
        if camera.mode == 'sector':
            _sector(surface, camera, markers, actions, scale)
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
    screen.fill((7, 14, 23))
    screen.blit(scene.background, camera.rect, camera.rect)
    actions = [(track.event, track.progress(progress)) for track in stage.tracks]
    draw_actions(screen, camera, actions, stage.markers)

    # Replace the normal HUD. Its widgets already belong to the incoming player.
    rect = camera.rect
    scale = screen.get_height()/720
    pad = round(18*scale)
    side = rect.right + pad
    pygame.draw.line(screen, DIM, rect.topright, rect.bottomright)
    pygame.draw.line(screen, DIM, rect.topleft, rect.topright)
    pygame.draw.line(screen, DIM, rect.bottomleft, rect.bottomright)

    def label(value, x, y, size=13, color=INK, bold=False, limit=None):
        font_file = 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
        font = get_cached_font(resource_path('fonts/dejavu-sans/' + font_file), round(size*scale))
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
    label(f'TURN {scene.turn}', side, rect.top//2, 12, CYAN, True)
    limit = screen.get_width() - side - pad
    label(scene.player, side, rect.top + 2*pad, 19, WHITE, True, limit)
    label('TURN SEQUENCE', side, rect.top + 5*pad, 11, MUTED, True)
    for index, item in enumerate(timeline.stages):
        y = rect.top + 7*pad + round(34*scale)*index
        active = item is stage
        color = CYAN if active else MINT if item.start < stage.start else MUTED
        dot = (side + round(4*scale), y)
        pygame.draw.circle(screen, color, dot, max(2, round(4*scale)), 1 if item.start > stage.start else 0)
        label(item.label, side + pad, y, 14, WHITE if active else color, active, limit - pad)
    bottom = (screen.get_height()+rect.bottom)//2
    label(stage.label, pad, bottom, 13, CYAN, True)
    left = round(185 * scale)
    right = rect.right - pad
    pygame.draw.line(screen, DIM, (left, bottom), (right, bottom), max(2, round(3*scale)))
    x = left + round((right-left) * elapsed/timeline.seconds)
    pygame.draw.line(screen, CYAN, (left, bottom), (x, bottom), max(2, round(3*scale)))
    label('Enter to skip', side, bottom, 14, WHITE, True)
    return True
