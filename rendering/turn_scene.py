"""Freeze the departing viewer's map and compile visible events into parallel phases."""
from __future__ import annotations

from collections import Counter
from copy import copy
from dataclasses import dataclass, field
from math import hypot

import pygame

from galaxy_utils import logical_to_screen_galaxy
from hexgrid_utils import get_hex_vertices, hex_to_pixel
from rendering.tactical_style import HudColors, hud_colors
from rendering.turn_layers import MapLayers
from sector_utils import sector_coords_to_pixels, sector_radius_to_pixels
from turn_effects import DAMAGE, Effect, Marker, Phase, Recorder

JUMPS = {'jump', 'wormhole'}
MOTION = JUMPS | {'move', 'pull', 'dock', 'launch', 'hide', 'emerge', 'battery'}
FIRE = {'mass_driver', 'missile', 'beam', 'lance', 'bombard', 'flak'}
ASSAULT = {'capture', 'repulse'}
LANDINGS = ASSAULT | {'found'}
TRACES = FIRE | MOTION | LANDINGS | {'ion_bolt', 'capture_unit', 'redirect', 'build'}
# Fraction of the effect when its result becomes visible on the map and in the sidebar.
REVEAL = {
    'capture': .45, 'repulse': .45, 'found': .45, 'build': .5, 'wing': .35,
    'ion_bolt': .33, 'capture_unit': .48, 'battery': .42, 'cluster': .23,
    'scan_mines': .55, 'deep_scan': .37, 'lance_charge': .18, 'aegis_field': .2,
}
IMPACT = {'beam': .18, 'lance': .32, 'mass_driver': .45, 'missile': .72,
          'flak': .33, 'bombard': .55}


def impact_time(event):
    if event.kind == 'redirect' and event.parent:
        return impact_time(event.parent)
    if event.kind == 'splash' and event.parent and event.parent.kind == 'cluster':
        gap = hypot(event.end.x - event.start.x, event.end.y - event.start.y)
        return REVEAL['cluster'] + .42 * min(1., gap / event.parent.radius)
    return IMPACT.get(event.kind, .05) if event.start else .05


def last_impacts(events):
    """One clock for a unit's removal, explosion, strategic symbol and caption."""
    last = {}
    for event in events:
        if event.kind in DAMAGE or event.kind == 'loss':
            uid = event.subject.id
            last[uid] = max(last.get(uid, 0.), impact_time(event))
    return last


PHASE_NAMES = {
    Phase.PREPARATION: 'Fleet operations', Phase.TITAN: 'Titan abilities',
    Phase.TRAVEL: 'Movement', Phase.ARRIVAL: 'Arrival', Phase.PULL: 'Tractor pull',
    Phase.FLAK: 'Flak barrage', Phase.MINES: 'Mine contact', Phase.ENVIRONMENT: 'Environment',
    Phase.VOLLEY: 'Weapons fire', Phase.OPERATIONS: 'Fleet operations',
    Phase.PLANETARY: 'Planetary actions', Phase.RECOVERY: 'Follow-up orders',
}


class Camera:
    """Only copy camera values. Never follow a changed player or query live ships."""

    def __init__(self, game):
        self.mode = game.view_mode
        self.config = game.display_config
        self.rect = game.screen.get_rect()
        viewport = game.gui.galaxy_generation_rect
        if viewport is not None:
            self.rect = self.rect.clip(viewport)
        self.system = game.current_system_name
        self.sector = game.current_sector_coord
        self.zoom = getattr(game, self.mode + '_zoom')
        self.pan = copy(getattr(game, self.mode + '_pan_offset'))
        self.nodes = {}
        self.marker_radii = {}
        if self.mode == 'galaxy':
            for name, system in game.galaxy.systems.items():
                p = logical_to_screen_galaxy(system.position, self.rect, self.zoom, self.pan)
                self.nodes[name] = (round(p.x), round(p.y))

    def point(self, marker):
        if marker is None:
            return None
        if self.mode == 'galaxy':
            return self.nodes.get(marker.system)
        if marker.system != self.system:
            return None
        if self.mode == 'system':
            p = hex_to_pixel(*marker.sector, self.zoom, self.pan, display_config=self.config)
        elif marker.sector == self.sector:
            p = sector_coords_to_pixels(marker, self.zoom, self.pan, display_config=self.config)
        else:
            return None
        return int(p.x), int(p.y)

    def vertices(self, marker):
        return [v.to_tuple() for v in get_hex_vertices(*marker.sector, self.zoom, self.pan,
                                                       display_config=self.config)]

    def contains(self, marker):
        point = self.point(marker)
        if point is None:
            return False
        if self.mode == 'system':
            if self.rect.collidepoint(point):
                return True
            vertices = self.vertices(marker)
            return any(self.rect.clipline(a, b) for a, b in zip(vertices, vertices[1:] + vertices[:1]))
        return self.rect.collidepoint(point)

    def radius(self, logical):
        return sector_radius_to_pixels(logical, self.zoom, display_config=self.config)

    def clearance(self, marker):
        """Leave the disclosed home rings or the central planetary icon visible."""
        key = marker.system if self.mode == 'galaxy' else marker.sector
        return self.marker_radii.get(key, 0)

    def intersects(self, marker, radius):
        point = self.point(marker)
        if point is None:
            return False
        x, y = point
        dx = max(self.rect.left - x, 0, x - self.rect.right + 1)
        dy = max(self.rect.top - y, 0, y - self.rect.bottom + 1)
        return hypot(dx, dy) <= self.radius(radius)

    def shows(self, event):
        if self.mode == 'galaxy' and event.kind in MOTION and event.kind not in ('wormhole', 'battery'):
            return False
        if event.kind in JUMPS:
            return self.contains(event.start) or self.contains(event.end)
        if self.mode != 'sector':
            return self.contains(event.subject)
        if event.radius and self.intersects(event.subject, event.radius):
            return True
        if event.kind == 'pull' and event.tug:
            tug = self.point(event.tug)
            if tug and any(self.point(m) and self.rect.clipline(tug, self.point(m))
                           for m in (event.start, event.end)):
                return True
        if event.kind in TRACES:
            a, b = self.point(event.start), self.point(event.end)
            if a and b and a != b:
                return bool(self.rect.clipline(a, b))
        return self.contains(event.subject)


@dataclass
class Scene:
    camera: Camera
    background: pygame.Surface
    markers: dict[int, Marker]
    player: str
    turn: int
    hud: HudColors
    layers: MapLayers = field(default_factory=MapLayers)

    @classmethod
    def capture(cls, game, recorder):
        # Render the map before mutation, without widgets, cursor, selection or orders.
        # The temporary drawing context and its live world references are never retained.
        camera = Camera(game)
        view = copy(game)
        view.playback_layers = MapLayers()
        view.visibility = recorder.snapshot()
        view.screen = pygame.Surface(game.screen.get_size())
        view.overlay_surface = pygame.Surface(view.screen.get_size(), pygame.SRCALPHA)
        view.selected_objects = []
        view.hovered_object = view.sector_view_mouse_hover_object = None
        view.system_view_mouse_hover_hex = view.galaxy_view_mouse_hover_system_name = None
        view.is_dragging_selection_box = False
        if camera.mode == 'sector':
            from rendering.sector_renderer import SectorViewRenderer
            SectorViewRenderer(view).draw_sector_view(background=True)
        elif camera.mode == 'system':
            from rendering.system_renderer import SystemViewRenderer
            SystemViewRenderer(view).draw_system_view()
            system = game.galaxy.systems[camera.system]
            recorder.system_sectors = tuple(system.hexes[key] for key in view.playback_layers.hexes)
        else:
            from rendering.galaxy_renderer import GalaxyViewRenderer
            GalaxyViewRenderer(view).draw_galaxy_view()
        camera.marker_radii = view.playback_layers.marker_radii
        view.screen.blit(view.overlay_surface, (0, 0))
        return cls(camera, view.screen, recorder.visible_ships(view.visibility),
                   str(recorder.viewer.name), game.turn_number,
                   hud_colors(tuple(recorder.viewer.color[:3])), view.playback_layers)


def duration(event):
    if event.parent:
        return duration(event.parent)
    if event.kind == 'move':
        return 1.0
    if event.kind in FIRE or event.kind in JUMPS:
        return 0.8
    if event.kind in REVEAL:
        return .6 if event.kind in ASSAULT else .7
    return 0.55 if event.kind in MOTION or event.destroyed else 0.42


@dataclass(frozen=True)
class Track:
    event: Effect
    index: int = 0
    count: int = 1
    window: tuple[float, float] = (0., 1.)
    # Unlike window (the portion of the effect to draw), span is its place in the stage.
    span: tuple[float, float] = (0., 1.)

    def progress(self, fraction):
        first, last = self.span
        local = min(1., max(0., (fraction - first) / (last - first) * self.count - self.index))
        start, end = self.window
        return start + local * (end - start)

    def active(self, fraction):
        return self.span[0] <= fraction < self.span[1]


@dataclass
class Stage:
    phase: Phase
    tracks: list[Track]
    markers: dict[int, Marker]
    start: float
    seconds: float

    @property
    def label(self):
        if self.phase == Phase.PLANETARY and all(t.event.kind == 'bombard' for t in self.tracks):
            return 'Bombardment'
        return PHASE_NAMES[self.phase]

    def actions(self, fraction):
        return [(t.event, t.progress(fraction)) for t in self.tracks if t.active(fraction)]


def _planetary_tracks(events):
    """All bombardments precede all landings. Split repeated attempts at one body."""
    bombing = [e for e in events if e.kind == 'bombard']
    assaults = [e for e in events if e.kind in ASSAULT]
    lead = duration(bombing[0]) if bombing else 0.
    seconds = lead + duration(assaults[0])
    split = lead / seconds
    tracks = [Track(e, span=(0., split)) for e in bombing]
    attempts = Counter(e.end.id for e in assaults)
    next_attempt = Counter()
    for event in assaults:
        uid = event.end.id
        step = (1. - split) / attempts[uid]
        start = split + next_attempt[uid] * step
        tracks.append(Track(event, span=(start, start + step)))
        next_attempt[uid] += 1
    return tracks, seconds


def _tracks(camera, events):
    if events[0].phase == Phase.PLANETARY and any(e.kind in ASSAULT for e in events):
        return _planetary_tracks(events)
    # When a jump has only one visible endpoint, omit the empty half.
    window = (0., 1.)
    if all(e.kind in JUMPS for e in events):
        if not any(camera.contains(e.start) for e in events):
            window = (.5, 1.)
        elif not any(camera.contains(e.end) for e in events):
            window = (0., .5)
    counts = Counter(e.subject.id for e in events if e.kind in MOTION)
    steps = Counter()
    tracks = []
    for event in events:
        if event.kind in MOTION:
            uid = event.subject.id
            tracks.append(Track(event, steps[uid], counts[uid], window))
            steps[uid] += 1
        else:
            tracks.append(Track(event))
    return tracks, max(map(duration, events)) * (window[1] - window[0])


def _outcomes(stage):
    last_hits = last_impacts(track.event for track in stage.tracks)
    for track in stage.tracks:
        event = track.event
        if event.kind in REVEAL:
            first, last = track.span
            local = (track.index + REVEAL[event.kind]) / track.count
            reveal = first + (last - first) * local
        elif event.destroyed:
            reveal = last_hits[event.subject.id]
        else:
            continue
        yield stage.start + stage.seconds * reveal, event


class Timeline:
    """A phase costs one interval regardless of fleet size. Empty phases cost nothing."""

    def __init__(self, scene: Scene, recorder: Recorder):
        self.scene = scene
        self.stages: list[Stage] = []
        self.outcomes: list[tuple[float, Effect]] = []
        self.seconds = 0.
        markers = scene.markers
        for phase in Phase:
            visible = [e for e in recorder.events if e.phase == phase and scene.camera.shows(e)]
            if visible:
                tracks, span = _tracks(scene.camera, visible)
                stage = Stage(phase, tracks, markers, self.seconds, span)
                self.stages.append(stage)
                self.outcomes.extend(_outcomes(stage))
                self.seconds += span
                if phase not in recorder.contacts:
                    # A mixed update snapshots contacts after both firing and operations.
                    lost = {e.subject.id for e in visible if e.destroyed}
                    if lost:
                        markers = {uid: m for uid, m in markers.items() if uid not in lost}
            markers = recorder.contacts.get(phase, markers)
        self.outcomes.sort(key=lambda pair: pair[0])

    def revealed(self, elapsed):
        return [event for at, event in self.outcomes if at <= elapsed]

    def sample(self, elapsed):
        for stage in self.stages:
            if elapsed < stage.start + stage.seconds:
                return stage, max(0., (elapsed - stage.start) / stage.seconds)
        return None
