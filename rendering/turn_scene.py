"""Freeze the departing viewer's map and compile visible events into parallel phases."""
from __future__ import annotations

from collections import Counter
from copy import copy
from dataclasses import dataclass

import pygame

from galaxy_utils import logical_to_screen_galaxy
from hexgrid_utils import get_hex_vertices, hex_to_pixel
from sector_utils import sector_coords_to_pixels
from turn_effects import Effect, Marker, Phase, Recorder

JUMPS = {'jump', 'wormhole'}
MOTION = JUMPS | {'move', 'pull', 'dock', 'launch', 'hide', 'emerge'}
FIRE = {'mass_driver', 'missile', 'beam', 'lance', 'bombard', 'flak'}
PHASE_NAMES = {
    Phase.PREPARATION: 'Fleet operations', Phase.TITAN: 'Titan abilities',
    Phase.TRAVEL: 'Movement', Phase.ARRIVAL: 'Arrival', Phase.PULL: 'Tractor pull',
    Phase.FLAK: 'Flak barrage', Phase.MINES: 'Mine contact', Phase.ENVIRONMENT: 'Environment',
    Phase.VOLLEY: 'Weapons fire', Phase.OPERATIONS: 'Fleet operations',
    Phase.PLANETARY: 'Bombardment', Phase.RECOVERY: 'Fleet operations',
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
            radius = round(self.config.hex_size * self.zoom)
            return self.rect.inflate(2 * radius, 2 * radius).collidepoint(point)
        return self.rect.collidepoint(point)

    def shows(self, event):
        if self.mode == 'galaxy' and event.kind in MOTION and event.kind != 'wormhole':
            return False
        if event.kind in JUMPS:
            return self.contains(event.start) or self.contains(event.end)
        if self.mode != 'sector':
            return self.contains(event.subject)
        if event.kind in FIRE | MOTION:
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

    @classmethod
    def capture(cls, game, recorder):
        # Render the map before mutation, without widgets, cursor, selection or orders.
        # The temporary drawing context and its live world references are never retained.
        camera = Camera(game)
        view = copy(game)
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
        else:
            from rendering.galaxy_renderer import GalaxyViewRenderer
            GalaxyViewRenderer(view).draw_galaxy_view()
        view.screen.blit(view.overlay_surface, (0, 0))
        return cls(camera, view.screen, recorder.visible_ships(view.visibility),
                   str(recorder.viewer.name), game.turn_number)


def duration(event):
    if event.kind == 'move':
        return 1.0
    if event.kind in FIRE or event.kind in JUMPS:
        return 0.8
    return 0.55 if event.kind in MOTION or event.destroyed else 0.42


@dataclass(frozen=True)
class Track:
    event: Effect
    index: int = 0
    count: int = 1
    window: tuple[float, float] = (0., 1.)

    def progress(self, fraction):
        local = min(1., max(0., fraction * self.count - self.index))
        start, end = self.window
        return start + local * (end - start)


@dataclass
class Stage:
    phase: Phase
    tracks: list[Track]
    markers: dict[int, Marker]
    start: float
    seconds: float

    @property
    def label(self):
        return PHASE_NAMES[self.phase]


class Timeline:
    """A phase costs one interval regardless of fleet size. Empty phases cost nothing."""

    def __init__(self, scene: Scene, recorder: Recorder):
        self.scene = scene
        self.stages: list[Stage] = []
        self.seconds = 0.
        markers = scene.markers
        for phase in Phase:
            visible = [e for e in recorder.events if e.phase == phase and scene.camera.shows(e)]
            if visible:
                # If only departures or only arrivals are visible, omit the empty half.
                window = (0., 1.)
                if all(e.kind in JUMPS for e in visible):
                    if not any(scene.camera.contains(e.start) for e in visible):
                        window = (.5, 1.)
                    elif not any(scene.camera.contains(e.end) for e in visible):
                        window = (0., .5)
                counts = Counter(e.subject.id for e in visible if e.kind in MOTION)
                steps = Counter()
                tracks = []
                for e in visible:
                    if e.kind in MOTION:
                        uid = e.subject.id
                        tracks.append(Track(e, steps[uid], counts[uid], window))
                        steps[uid] += 1
                    else:
                        tracks.append(Track(e))
                span = max(duration(e) for e in visible) * (window[1] - window[0])
                self.stages.append(Stage(phase, tracks, markers, self.seconds, span))
                self.seconds += span
            markers = recorder.contacts.get(phase, markers)

    def sample(self, elapsed):
        for stage in self.stages:
            if elapsed < stage.start + stage.seconds:
                return stage, max(0., (elapsed - stage.start) / stage.seconds)
        return None
