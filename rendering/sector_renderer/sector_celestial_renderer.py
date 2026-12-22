from rendering.planetary_intel import draw_ownership_ring
from rendering.drawing_utils import wormhole_ring_color
import pygame
from rendering import tactical_style as style
from rendering.globes import globe
from rendering.label_layout import reserve
from display_config import display_config_for
import math
from random import Random
from constants import SECTOR_CIRCLE_RADIUS_LOGICAL, STAR_RADIUS, PLANET_RADIUS, WORMHOLE_RADIUS, NEBULA_RADIUS, STORM_RADIUS, STORM_LIGHTNING_COLOR, STORM_COMPOSE_MAX_DIAMETER, NEBULA_COLORS, STORM_COLORS, WHITE, YELLOW, CYAN, PURPLE, STAR_COLORS, MOON_RADIUS, ASTEROID_RADIUS, COMET_RADIUS, CELESTIAL_FIELD_RADIUS, ASTEROID_FIELD_RADIUS, ICE_FIELD_RADIUS, DEBRIS_FIELD_RADIUS, PlanetType, FIELD_DENSITY_PARTICLES, ASTEROID_FIELD_PARTICLES, ICE_FIELD_PARTICLES, DEBRIS_FIELD_PARTICLES, TURQUOISE
from domain.celestials import Star, Planet, Wormhole, Moon, ColonizableAsteroid, MetalAsteroid, AsteroidField, IceField, Nebula, Storm, Comet, DebrisField
from sector_utils import sector_celestial_icon_radius_px


class SectorCelestialRenderer:
    """Handles rendering of celestial bodies (stars, planets, moons, asteroids,
    comets, wormholes) and environmental effects (nebulae, space storms, asteroid fields).
    """

    def __init__(self, parent):
        self.parent = parent
        self._lightning = Random()

    @property
    def game(self):
        return self.parent.game

    @property
    def screen(self):
        return self.parent.screen

    @property
    def overlay_surface(self):
        return self.parent.overlay_surface

    def get_pre_rendered_nebula(self, nebula):
        if nebula.id in self.parent._nebula_master_surfaces:
            return self.parent._nebula_master_surfaces[nebula.id]

        ref_zoom = 1.0
        ref_dynamic_radius = display_config_for(self.game).sector_radius * ref_zoom
        base_radius_logical = getattr(nebula, 'radius', NEBULA_RADIUS)

        rng = Random(nebula.id)

        circles = []
        min_x, max_x = float('inf'), float('-inf')
        min_y, max_y = float('inf'), float('-inf')

        # Generate a dense inner core and wispy outer cloud puffs, strictly confined
        # within base_radius_logical (effective radius)
        num_core_circles = 5
        num_outer_circles = 19
        color_base = NEBULA_COLORS[nebula.nebula_type]

        # Core puffs near the center
        for _ in range(num_core_circles):
            angle = rng.uniform(0, 2 * math.pi)
            dist_logical = rng.uniform(0, 0.25 * base_radius_logical)
            offset_x_logical = dist_logical * math.cos(angle)
            offset_y_logical = dist_logical * math.sin(angle)

            max_allowed_radius = base_radius_logical - dist_logical
            circle_radius_logical = rng.uniform(max_allowed_radius * 0.55, max_allowed_radius * 0.80)

            offset_x_px = offset_x_logical * ref_dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
            offset_y_px = offset_y_logical * ref_dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
            circle_radius_px = int(circle_radius_logical * ref_dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL)

            if circle_radius_px <= 0:
                continue

            alpha = rng.randint(25, 55)
            color_key = (color_base[0], color_base[1], color_base[2], alpha)
            circles.append((offset_x_px, offset_y_px, circle_radius_px, color_key))

            min_x = min(min_x, offset_x_px - circle_radius_px)
            max_x = max(max_x, offset_x_px + circle_radius_px)
            min_y = min(min_y, offset_y_px - circle_radius_px)
            max_y = max(max_y, offset_y_px + circle_radius_px)

        # Mid and outer puffs spreading up to base_radius_logical
        for _ in range(num_outer_circles):
            angle = rng.uniform(0, 2 * math.pi)
            dist_logical = rng.uniform(0.15 * base_radius_logical, 0.70 * base_radius_logical)
            offset_x_logical = dist_logical * math.cos(angle)
            offset_y_logical = dist_logical * math.sin(angle)

            max_allowed_radius = base_radius_logical - dist_logical
            circle_radius_logical = rng.uniform(max_allowed_radius * 0.45, max_allowed_radius * 0.98)

            offset_x_px = offset_x_logical * ref_dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
            offset_y_px = offset_y_logical * ref_dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
            circle_radius_px = int(circle_radius_logical * ref_dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL)

            if circle_radius_px <= 0:
                continue

            alpha = rng.randint(20, 50)
            color_key = (color_base[0], color_base[1], color_base[2], alpha)
            circles.append((offset_x_px, offset_y_px, circle_radius_px, color_key))

            min_x = min(min_x, offset_x_px - circle_radius_px)
            max_x = max(max_x, offset_x_px + circle_radius_px)
            min_y = min(min_y, offset_y_px - circle_radius_px)
            max_y = max(max_y, offset_y_px + circle_radius_px)


        if not circles:
            self.parent._nebula_master_surfaces[nebula.id] = None
            return None

        width = int(max_x - min_x) + 4
        height = int(max_y - min_y) + 4

        center_x = -min_x + 2
        center_y = -min_y + 2

        master_surface = pygame.Surface((width, height), pygame.SRCALPHA)

        for offset_x, offset_y, radius, color in circles:
            circle_surface = self.parent.grid_renderer.get_cached_circle_surface(radius, color)
            if circle_surface:
                cx = center_x + offset_x - radius
                cy = center_y + offset_y - radius
                master_surface.blit(circle_surface, (cx, cy))

        self.parent._nebula_master_surfaces[nebula.id] = {
            'master': master_surface,
            'center_x': center_x,
            'center_y': center_y,
        }
        return self.parent._nebula_master_surfaces[nebula.id]

    def draw_nebula(self, nebula, pos_px):
        zoom = self.game.sector_zoom

        pre_rendered = self.get_pre_rendered_nebula(nebula)
        if not pre_rendered:
            return

        target_zoom = getattr(self.game, 'sector_target_zoom', zoom)
        is_zooming = isinstance(target_zoom, (int, float)) and abs(target_zoom - zoom) > 1e-4

        if is_zooming:
            self.parent.grid_renderer.blit_scaled_surface_once(
                pre_rendered['master'],
                (pre_rendered['center_x'], pre_rendered['center_y']),
                (pos_px.x, pos_px.y),
                zoom,
                smooth=False,
            )
        else:
            quantized_zoom = self.parent.grid_renderer.effect_zoom_bucket(zoom)
            self.parent.grid_renderer.blit_visible_scaled_surface(
                pre_rendered['master'],
                (pre_rendered['center_x'], pre_rendered['center_y']),
                (pos_px.x, pos_px.y),
                quantized_zoom,
                ('nebula', nebula.id, quantized_zoom),
                smooth=True,
            )

    def draw_celestial_field(self, field, pos_px, base_color, num_particles=None):
        if num_particles is None:
            density = getattr(field, 'density', None)
            num_objects = FIELD_DENSITY_PARTICLES.get(density, 350) if density else 350
        else:
            num_objects = num_particles
        field_radius = getattr(field, 'radius', CELESTIAL_FIELD_RADIUS)
        time_ms = pygame.time.get_ticks()
        zoom = self.game.sector_zoom
        dynamic_radius = display_config_for(self.game).sector_radius * zoom

        rng = Random(field.id)

        for i in range(num_objects):
            initial_angle = rng.uniform(0, 360)
            initial_radius = rng.uniform(field_radius * 0.1, field_radius)
            rotation_speed = rng.uniform(-1.5, 1.5)
            object_size = rng.randint(1, 3)
            color_variation = rng.randint(-20, 20)
            object_color = (max(0, min(255, base_color[0] + color_variation)),
                              max(0, min(255, base_color[1] + color_variation)),
                              max(0, min(255, base_color[2] + color_variation)))

            current_angle_rad = math.radians(initial_angle + (time_ms / 500.0) * rotation_speed)
            offset_x = initial_radius * math.cos(current_angle_rad)
            offset_y = initial_radius * math.sin(current_angle_rad)
            
            offset_x_px = offset_x * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
            offset_y_px = offset_y * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
            object_pos = (pos_px.x + offset_x_px, pos_px.y + offset_y_px)

            x, y = object_pos
            r = object_size
            if isinstance(field, DebrisField):
                pygame.draw.line(self.screen, object_color, (x-r, y), (x+r, y-r))
            elif isinstance(field, IceField):
                pygame.draw.polygon(self.screen, object_color, [(x, y-r), (x+r, y), (x, y+r), (x-r, y)], 1)
            else:
                pygame.draw.circle(self.screen, object_color, object_pos, object_size)


    def get_pre_rendered_storm_circles(self, storm):
        if storm.id in self.parent._storm_base_circle_surfaces:
            return self.parent._storm_base_circle_surfaces[storm.id]

        num_circles = 25
        base_radius_logical = getattr(storm, 'radius', STORM_RADIUS)

        rng = Random(storm.id)

        particles = []
        max_bounding_logical = 0.0
        for i in range(num_circles):
            initial_angle = rng.uniform(0, 360)
            initial_radius_logical = rng.uniform(base_radius_logical * 0.1, base_radius_logical * 0.9)
            rotation_speed = rng.uniform(-3.0, 3.0)
            circle_base_radius_logical = min(base_radius_logical - initial_radius_logical,
                                             base_radius_logical * rng.uniform(0.2, 0.5))

            alpha = rng.randint(30, 60)
            color = STORM_COLORS[storm.storm_type]
            color_key = (color[0], color[1], color[2], alpha)

            particles.append({
                'initial_angle': initial_angle,
                'initial_radius_logical': initial_radius_logical,
                'rotation_speed': rotation_speed,
                'circle_base_radius_logical': circle_base_radius_logical,
                'color_key': color_key,
            })
            max_bounding_logical = max(max_bounding_logical, initial_radius_logical + circle_base_radius_logical)


        if max_bounding_logical <= 0:
            max_bounding_logical = base_radius_logical

        canvas_diameter = float(STORM_COMPOSE_MAX_DIAMETER)
        canvas_center_px = canvas_diameter / 2.0
        padding_px = 4.0
        s_compose = max(1e-6, (canvas_center_px - padding_px) / max_bounding_logical)

        for particle in particles:
            particle['local_radius_px'] = max(1, round(particle['circle_base_radius_logical'] * s_compose))

        storm_data = {
            'particles': particles,
            'bounding_radius_logical': max_bounding_logical,
            's_compose': s_compose,
            'canvas_diameter': canvas_diameter,
        }
        self.parent._storm_base_circle_surfaces[storm.id] = storm_data
        return storm_data

    def draw_storm(self, storm, pos_px):
        zoom = self.game.sector_zoom
        dynamic_radius = display_config_for(self.game).sector_radius * zoom
        time_ms = pygame.time.get_ticks()

        storm_data = self.get_pre_rendered_storm_circles(storm)
        particles = storm_data['particles']
        s_compose = storm_data['s_compose']
        canvas_diameter = storm_data['canvas_diameter']
        bounding_radius_logical = storm_data['bounding_radius_logical']

        bounding_radius_px = bounding_radius_logical * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL
        if bounding_radius_px > 0 and not self.parent.grid_renderer.is_circle_off_screen((pos_px.x, pos_px.y), bounding_radius_px):
            canvas_size = (int(canvas_diameter), int(canvas_diameter))
            if self.parent._storm_scratch_surface is None or self.parent._storm_scratch_surface.get_size() != canvas_size:
                self.parent._storm_scratch_surface = pygame.Surface(canvas_size, pygame.SRCALPHA)
            scratch = self.parent._storm_scratch_surface
            scratch.fill((0, 0, 0, 0))

            canvas_center_px = canvas_diameter / 2.0
            for particle in particles:
                current_angle_rad = math.radians(particle['initial_angle'] + (time_ms / 100.0) * particle['rotation_speed'])
                offset_x_logical = particle['initial_radius_logical'] * math.cos(current_angle_rad)
                offset_y_logical = particle['initial_radius_logical'] * math.sin(current_angle_rad)

                local_x = canvas_center_px + offset_x_logical * s_compose
                local_y = canvas_center_px + offset_y_logical * s_compose
                local_radius_px = particle['local_radius_px']

                circle_surface = self.parent.grid_renderer.get_cached_circle_surface(local_radius_px, particle['color_key'])
                if circle_surface is not None:
                    scratch.blit(circle_surface, (local_x - local_radius_px, local_y - local_radius_px))

            target_zoom = getattr(self.game, 'sector_target_zoom', zoom)
            is_zooming = isinstance(target_zoom, (int, float)) and abs(target_zoom - zoom) > 1e-4
            final_scale = (dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL) / s_compose

            self.parent.grid_renderer.blit_scaled_surface_once(
                scratch,
                (canvas_center_px, canvas_center_px),
                (pos_px.x, pos_px.y),
                final_scale,
                smooth=not is_zooming,
            )


        rng = self._lightning
        if rng.random() < 0.05:
            num_bolts = rng.randint(1, 3)
            base_radius_logical = getattr(storm, 'radius', STORM_RADIUS)
            base_radius_px = int(base_radius_logical * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL)
            for _ in range(num_bolts):
                angle = rng.uniform(0, 2 * math.pi)
                length_px = rng.uniform(base_radius_px * .52, base_radius_px * .92)
                bolt = [(pos_px.x, pos_px.y)]
                for step in range(1, 10):
                    distance = length_px * step / 9
                    offset = rng.uniform(-.05, .05) * length_px
                    bolt.append((pos_px.x + distance*math.cos(angle) - offset*math.sin(angle),
                                 pos_px.y + distance*math.sin(angle) + offset*math.cos(angle)))
                pygame.draw.aalines(self.overlay_surface, STORM_LIGHTNING_COLOR, False, bolt)

    def draw_celestial_object(self, obj, obj_pixel_pos, dynamic_radius, *, hide_ring=False):
        """Draws a celestial object or field. Returns (should_draw_circle, obj_color, obj_radius_logical)."""
        obj_radius_logical = 13.89
        obj_color = WHITE
        should_draw_circle = True

        if isinstance(obj, Star):
            obj_color = STAR_COLORS.get(obj.star_type, YELLOW)
            obj_radius_logical = getattr(obj, 'collision_radius', STAR_RADIUS)
        elif isinstance(obj, Planet):
            planet_color_map = {
                PlanetType.TERRAN: (115, 193, 231),
                PlanetType.DESERT: (210, 180, 140),
                PlanetType.VOLCANIC: (255, 69, 0),
                PlanetType.ICE: (173, 216, 230),
                PlanetType.BARREN: (128, 128, 128),
                PlanetType.FERROUS: (165, 42, 42),
                PlanetType.GREENHOUSE: (133, 216, 162),
                PlanetType.OCEANIC: (87, 155, 240),
                PlanetType.GAS_GIANT: (255, 228, 181),
            }
            obj_color = planet_color_map.get(obj.planet_type, CYAN)
            obj_radius_logical = getattr(obj, 'collision_radius', PLANET_RADIUS)
        elif isinstance(obj, Moon):
            obj_color = (200, 200, 200)
            obj_radius_logical = getattr(obj, 'collision_radius', MOON_RADIUS)
        elif isinstance(obj, ColonizableAsteroid):
            obj_color = (90, 60, 50)
            obj_radius_logical = getattr(obj, 'collision_radius', ASTEROID_RADIUS)
        elif isinstance(obj, MetalAsteroid):
            obj_color = (140, 140, 160)
            obj_radius_logical = getattr(obj, 'collision_radius', ASTEROID_RADIUS)
        elif isinstance(obj, AsteroidField):
            density = getattr(obj, 'density', None)
            count = ASTEROID_FIELD_PARTICLES.get(density, 350)
            self.draw_celestial_field(obj, obj_pixel_pos, (128, 117, 106), num_particles=count)
            obj_radius_logical = getattr(obj, 'radius', ASTEROID_FIELD_RADIUS)
            should_draw_circle = False
        elif isinstance(obj, IceField):
            density = getattr(obj, 'density', None)
            count = ICE_FIELD_PARTICLES.get(density, 260)
            self.draw_celestial_field(obj, obj_pixel_pos, (126, 181, 207), num_particles=count)
            obj_radius_logical = getattr(obj, 'radius', ICE_FIELD_RADIUS)
            should_draw_circle = False
        elif isinstance(obj, DebrisField):
            density = getattr(obj, 'density', None)
            count = DEBRIS_FIELD_PARTICLES.get(density, 180)
            self.draw_celestial_field(obj, obj_pixel_pos, (112, 128, 144), num_particles=count)
            obj_radius_logical = getattr(obj, 'radius', DEBRIS_FIELD_RADIUS)
            should_draw_circle = False
        elif isinstance(obj, Nebula):
            self.draw_nebula(obj, obj_pixel_pos)
            obj_radius_logical = getattr(obj, 'radius', NEBULA_RADIUS)
            should_draw_circle = False
        elif isinstance(obj, Storm):
            self.draw_storm(obj, obj_pixel_pos)
            obj_radius_logical = getattr(obj, 'radius', STORM_RADIUS)
            should_draw_circle = False
        elif isinstance(obj, Comet):
            obj_color = CYAN
            obj_radius_logical = getattr(obj, 'collision_radius', COMET_RADIUS)
        elif isinstance(obj, Wormhole):
            obj_radius_logical = WORMHOLE_RADIUS
            obj_color = PURPLE
            ring = wormhole_ring_color(self.game.galaxy, obj)
            if ring:
                pixel_radius = int(sector_celestial_icon_radius_px(obj_radius_logical, dynamic_radius))
                pygame.draw.circle(self.screen, ring, (obj_pixel_pos.x, obj_pixel_pos.y), pixel_radius + 2, 1)

        if should_draw_circle:
            pixel_radius = int(sector_celestial_icon_radius_px(obj_radius_logical, dynamic_radius))
            if not hide_ring and isinstance(obj, (Planet, Moon, ColonizableAsteroid)):
                draw_ownership_ring(self.screen, self.game, obj, (obj_pixel_pos.x, obj_pixel_pos.y), pixel_radius + 3)
            center = int(obj_pixel_pos.x), int(obj_pixel_pos.y)
            if isinstance(obj, (Planet, Moon)) and pixel_radius >= 6:
                globe(self.screen, center, pixel_radius, obj_color,
                      isinstance(obj, Planet) and obj.planet_type in (PlanetType.TERRAN, PlanetType.GREENHOUSE),
                      getattr(self.parent, '_scaled_effect_surfaces', None))
            else:
                pygame.draw.circle(self.screen, obj_color, center, pixel_radius)
                if pixel_radius >= 10:
                    pygame.draw.circle(self.screen, style.PRIMARY, center, pixel_radius, 1)
                    if isinstance(obj, Wormhole):
                        pygame.draw.circle(self.screen, style.SEA, center, int(pixel_radius * .72))

            # Draw Celestial Body Name
            if hasattr(obj, 'name') and obj.name:

                name_surface = style.label(obj.name, style.PRIMARY, display_config_for(self.game), True)
                name_rect = name_surface.get_rect()
                name_rect.midtop = (obj_pixel_pos.x, obj_pixel_pos.y + pixel_radius + 4)
                reserve(self.parent, name_rect)
                self.screen.blit(name_surface, name_rect)

            # Infiltration Badge
            current_viewer = getattr(self.game, 'current_player', None)
            if current_viewer and hasattr(obj, 'has_infiltrating_agent_from') and obj.has_infiltrating_agent_from(current_viewer):
                agent = next((ag for ag in getattr(obj, 'infiltrating_agents', []) if ag.owner == current_viewer), None)
                badge_text = f"[SABOTAGED: {agent.active_sabotage.name}]" if (agent and agent.active_sabotage) else "[INFILTRATED]"
                badge_color = (255, 140, 40) if (agent and agent.active_sabotage) else (50, 220, 255)

                badge_surf = style.label(badge_text, badge_color, display_config_for(self.game))
                badge_rect = badge_surf.get_rect()
                badge_rect.midbottom = (obj_pixel_pos.x, obj_pixel_pos.y - pixel_radius - 4)
                reserve(self.parent, badge_rect)
                self.screen.blit(badge_surf, badge_rect)

            elif current_viewer and getattr(obj, 'owner', None) == current_viewer and hasattr(obj, 'infiltrating_agents'):
                has_discovered = any(ag.is_discovered and ag.owner != current_viewer for ag in obj.infiltrating_agents)
                if has_discovered:
                    badge_text = "[DISCOVERED SPY]"
                    badge_color = (255, 100, 100)

                    badge_surf = style.label(badge_text, badge_color, display_config_for(self.game))
                    badge_rect = badge_surf.get_rect()
                    badge_rect.midbottom = (obj_pixel_pos.x, obj_pixel_pos.y - pixel_radius - 4)
                    reserve(self.parent, badge_rect)
                    self.screen.blit(badge_surf, badge_rect)

        elif not getattr(obj, 'is_solid', True):
            pixel_radius = int(obj_radius_logical * dynamic_radius / SECTOR_CIRCLE_RADIUS_LOGICAL)
            if pixel_radius > 0 and not self.parent.grid_renderer.is_circle_off_screen((obj_pixel_pos.x, obj_pixel_pos.y), pixel_radius):
                pygame.draw.circle(self.screen, TURQUOISE, (int(obj_pixel_pos.x), int(obj_pixel_pos.y)), pixel_radius, 1)

        return obj_color, obj_radius_logical
