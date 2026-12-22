"""Map details that can change after the background is captured."""
from collections import defaultdict
from copy import copy

import pygame

from constants import CONSTRUCTOR_RANGE_RING_COLOR
from rendering.planetary_intel import draw_ring
from rendering.label_layout import LabelLayout
from rendering.system_unit_icons import SystemUnitIcons


class MapLayers:
    def __init__(self):
        self.rings = {}
        self.marker_radii = {}
        self.hexes = {}
        self.sites = {}
        self.protected = ()
        self.labels = LabelLayout()
        self.badges = []
        self._icons = SystemUnitIcons()
        self._fleet_key = None
        self._fleet_image = None

    def capture_sites(self, renderer, jobs, dynamic_radius):
        """Reuse the map's own site drawing. Retain only the cropped pixels per builder."""
        from rendering.sector_renderer.sector_entity_renderer import SectorEntityRenderer
        view = copy(renderer)
        view.screen = pygame.Surface(renderer.screen.get_size(), pygame.SRCALPHA)
        view.labels = LabelLayout()
        entities = SectorEntityRenderer(view)
        for job in jobs:
            view.labels.begin(view.screen.get_rect())
            pos = renderer.grid_renderer.coords_to_pixels(job.position)
            entities.draw_construction_beam(job, dynamic_radius)
            entities.draw_construction_job(job, pos, dynamic_radius)
            rect = view.screen.get_bounding_rect()
            if rect:
                self.sites[job.constructor_unit.id] = (view.screen.subsurface(rect).copy(), rect, view.labels.occupied)
                view.screen.fill((0, 0, 0, 0), rect)

    def add_badge(self, jobs, center, scale):
        point = int(center.x + 14 * scale), int(center.y - 14 * scale)
        self.badges.append(({job.constructor_unit.id for job in jobs}, point, max(2, int(3.5 * scale))))

    def draw(self, surface, outcomes):
        owners = {e.end.id: e.end.color for e in outcomes if e.kind in ('capture', 'found')}
        for uid, (center, radius, color, current) in self.rings.items():
            draw_ring(surface, center, radius, owners.get(uid, color), current or uid in owners)
        built = {e.start.id for e in outcomes if e.kind == 'build' and e.start}
        for builder, (image, rect, marks) in self.sites.items():
            if builder not in built:
                surface.blit(image, rect)
                self.labels.occupied.extend(marks)
        for builders, (x, y), r in self.badges:
            if builders - built:
                color = CONSTRUCTOR_RANGE_RING_COLOR
                pygame.draw.circle(surface, color, (x, y), r, 1)
                pygame.draw.line(surface, color, (x-r+1, y), (x+r-1, y))
                pygame.draw.line(surface, color, (x, y-r+1), (x, y+r-1))

    def draw_fleets(self, surface, icons, config):
        """Repack crowded hexes only when their visible occupants change."""
        key = tuple(icon.marker for icon in icons)
        if key != self._fleet_key:
            if self._fleet_image is None:
                self._fleet_image = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
            self._fleet_image.fill((0, 0, 0, 0))
            groups = defaultdict(list)
            for marker in key:
                if marker.sector in self.hexes:
                    groups[marker.sector].append(marker)
            for sector, units in groups.items():
                center, vertices, scale, solid = self.hexes[sector]
                self._icons.draw(self._fleet_image, units, center=center, vertices=vertices,
                                 scale=scale, solid_radius=solid, selected=(), viewer=None,
                                 text_scale=config.text_scale)
            self._fleet_key = key
        surface.blit(self._fleet_image, (0, 0))
