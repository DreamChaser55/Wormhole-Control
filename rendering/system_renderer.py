from display_config import display_config_for
import pygame
from rendering import tactical_style as style
from rendering.globes import globe
from random import Random
import math
from constants import DARK_RED, DARK_GRAY, NEBULA_COLORS, STORM_COLORS, YELLOW, CYAN, RED, SELECTION_HIGHLIGHT_COLOR, HOVER_HIGHLIGHT_COLOR, GRAY, HEX_JUMP_ORDER_LINE_COLOR, HYPERDRIVE_RANGE_HEX_FILL_COLOR, SENSOR_RANGE_HEX_FILL_COLOR, XP_JUMP_RANGE_BONUS, PlanetType, STORM_LIGHTNING_COLOR, SQRT3, STAR_COLORS, SYSTEM_FOG_OF_WAR_COLOR, HEX_GRID_COLOR

from hexgrid_utils import get_hex_vertices, hex_to_pixel, hex_distance
from domain.celestials import Star, Planet, Wormhole, CelestialBody, Moon, ColonizableAsteroid, MetalAsteroid, AsteroidField, IceField, Nebula, Storm, Comet, DebrisField
from domain.units import Unit
from unit_orders.base import OrderType
from galaxy import Hex
from rendering.planetary_intel import draw_ownership_ring
from planetary_intel import displayed_owner
from rendering.drawing_utils import draw_selection_brackets, selection_color_for, wormhole_ring_color
from rendering.system_unit_icons import SystemUnitIcons

_PLANET_COLOR_MAP = {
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


class SystemViewRenderer:
    def __init__(self, game_instance):
        self.game = game_instance
        self.screen = game_instance.screen
        self.overlay_surface = game_instance.overlay_surface
        self._circle_surface_cache = {}
        self._unit_icons = SystemUnitIcons()
        self._lightning = Random()

    def _system_zoom(self):
        return self.game.system_zoom

    def _system_pan_offset(self):
        return self.game.system_pan_offset

    def _hex_to_pixel(self, q, r):
        return hex_to_pixel(q, r, self._system_zoom(), self._system_pan_offset(), display_config=display_config_for(self.game))

    def _hex_vertices(self, q, r):
        return get_hex_vertices(q, r, self._system_zoom(), self._system_pan_offset(), display_config=display_config_for(self.game))

    def _map_scale(self):
        return (self.screen.get_height() / 720.0) * self._system_zoom()

    def _is_circle_off_screen(self, center_px, radius_px):
        w, h = self.screen.get_size()
        return (center_px[0] + radius_px < 0 or
                center_px[0] - radius_px > w or
                center_px[1] + radius_px < 0 or
                center_px[1] - radius_px > h)

    def _get_cached_circle_surface(self, radius, color):
        radius = int(radius)
        if radius <= 0:
            return None
        # Convert color to tuple to make it hashable if it is a pygame.Color
        color_key = (color[0], color[1], color[2], color[3] if len(color) > 3 else 255)
        key = (radius, color_key)
        if key in self._circle_surface_cache:
            return self._circle_surface_cache[key]
        
        if len(self._circle_surface_cache) > 2000:
            self._circle_surface_cache.clear()
            
        surface = style.cloud(radius, color)
        self._circle_surface_cache[key] = surface
        return surface

    def draw_system_view(self, *, live=()):
        """Draws the hex grid for the current system."""
        self.screen.fill(style.SEA)
        if not self.game.current_system_name: return
        system = self.game.galaxy.systems[self.game.current_system_name]
        pending = {}
        if live:
            from rendering.turn_scene import REVEAL
            pending = {event.end.id: event.prior for event, t in live
                       if event.kind in ('found', 'build', 'battery', 'capture_unit') and t < REVEAL[event.kind]}

        from titan_abilities import coverage
        players = getattr(self.game, 'players', ())
        viewer = players[self.game.current_player_index] if players else None
        scanned_hexes = {coord for name, coord in coverage(self.game.galaxy, viewer)
                        if name == system.name} if viewer else set()

        selection_bounds = []
        current_viewer = getattr(self.game, 'current_player', None)

        # Determine long-range sensor coverage for the viewer in this system
        in_range_hexes = None
        if hasattr(self.game, 'get_long_range_sensor_hexes'):
            res = self.game.get_long_range_sensor_hexes(system.name)
            if isinstance(res, (set, list, tuple, frozenset)):
                in_range_hexes = set(res)
        if in_range_hexes is None and getattr(self.game, 'visibility', None) is not None:
            lr_hexes = getattr(self.game.visibility, 'long_range_hexes', None)
            if isinstance(lr_hexes, (set, list, tuple, frozenset)):
                in_range_hexes = {coord for s_name, coord in lr_hexes if s_name == system.name}

        # 1. Draw Hex Backgrounds (Fog of War and Enemy Presence) and Grid Lines
        display_cfg = display_config_for(self.game)
        zoom = self._system_zoom()
        pan_offset = self._system_pan_offset()
        raw_size = self.screen.get_size() if hasattr(self.screen, 'get_size') else None
        can_cull = (
            isinstance(zoom, (int, float))
            and isinstance(getattr(pan_offset, 'x', None), (int, float))
            and isinstance(getattr(pan_offset, 'y', None), (int, float))
            and isinstance(raw_size, (tuple, list))
            and len(raw_size) == 2
            and isinstance(raw_size[0], (int, float))
            and isinstance(raw_size[1], (int, float))
            and raw_size[0] > 0
            and raw_size[1] > 0
        )
        cull_w = max(raw_size[0], display_cfg.width) if can_cull else None
        cull_h = max(raw_size[1], display_cfg.height) if can_cull else None
        screen_h = raw_size[1] if can_cull else None
        hex_cull_margin = (display_cfg.hex_size * zoom * 2.0 + 32.0) if can_cull else 0.0
        visible_hex_geometry = {}

        for hex_coord, hex_obj in system.hexes.items():
             q, r = hex_coord
             hex_center_pixel = hex_to_pixel(q, r, zoom, pan_offset, display_config=display_cfg)
             if can_cull and (
                 hex_center_pixel.x + hex_cull_margin < 0
                 or hex_center_pixel.x - hex_cull_margin > cull_w
                 or hex_center_pixel.y + hex_cull_margin < 0
                 or hex_center_pixel.y - hex_cull_margin > cull_h
             ):
                 continue
             hex_points_objects = get_hex_vertices(q, r, zoom, pan_offset, display_config=display_cfg)
             visible_hex_geometry[hex_coord] = (hex_center_pixel, hex_points_objects)
             hex_points_tuples = [p.to_tuple() for p in hex_points_objects]

             in_sensor_range = (hex_coord in in_range_hexes) if in_range_hexes is not None else (
                 self.game.is_hex_in_long_range_sensor(self.game.current_system_name, hex_coord)
                 if hasattr(self.game, 'is_hex_in_long_range_sensor') else True
             )
             if not in_sensor_range:
                 pygame.draw.polygon(self.screen, SYSTEM_FOG_OF_WAR_COLOR, hex_points_tuples)

             # A radar return conveys no distinction between ships and Ghost Fleet.
             if self.game.hex_has_presence(self.game.current_system_name, hex_coord):
                 pygame.draw.polygon(self.screen, DARK_RED, hex_points_tuples)
                 pygame.draw.polygon(self.screen, style.DANGER, hex_points_tuples, 2)

             pygame.draw.polygon(self.screen, HEX_GRID_COLOR, hex_points_tuples, 1)
             if hex_coord in scanned_hexes:
                 pygame.draw.polygon(self.screen, CYAN, hex_points_tuples, 2)

        # 1b. Draw Wormhole Lines
        center_px = None
        wormhole_font = None
        edge_radius = None
        scale_val_screen = None
        for hex_coord, hex_obj in system.hexes.items():
            for body in hex_obj.celestial_bodies:
                if isinstance(body, Wormhole):
                    q_w, r_w = hex_coord
                    if q_w == 0 and r_w == 0:
                        continue
                    if center_px is None:
                        center_px = hex_to_pixel(0, 0, zoom, pan_offset, display_config=display_cfg)
                        wormhole_font = style.font(max(11, round(12 * display_cfg.text_scale)))
                        edge_radius = (system.radius + 0.5) * SQRT3 * display_cfg.hex_size * zoom
                        scale_val_screen = (screen_h if screen_h is not None else self.screen.get_height()) / 720.0
                    geom = visible_hex_geometry.get(hex_coord)
                    wh_px = geom[0] if geom is not None else hex_to_pixel(q_w, r_w, zoom, pan_offset, display_config=display_cfg)
                    dx = wh_px.x - center_px.x
                    dy = wh_px.y - center_px.y
                    dist = math.hypot(dx, dy)
                    if dist > 0:
                        ux = dx / dist
                        uy = dy / dist
                        end_x = int(center_px.x + edge_radius * ux)
                        end_y = int(center_px.y + edge_radius * uy)
                        pygame.draw.line(self.screen, style.LINK, (wh_px.x, wh_px.y), (end_x, end_y), 1)

                        # Draw destination system name at the end of the line
                        text_surface = wormhole_font.render(body.exit_system_name, True, style.SECONDARY, style.SEA)
                        text_rect = text_surface.get_rect()

                        padding = int(5 * scale_val_screen)
                        if ux > 0.3:
                            text_rect.midleft = (end_x + padding, end_y)
                        elif ux < -0.3:
                            text_rect.midright = (end_x - padding, end_y)
                        else:
                            if uy > 0:
                                text_rect.midtop = (end_x, end_y + padding)
                            else:
                                text_rect.midbottom = (end_x, end_y - padding)

                        self.screen.blit(text_surface, text_rect)

        # 2. Draw Contents of Hexes (Stars, Planets, Units)
        from domain.construction_job import get_sector_construction_jobs
        from constants import CONSTRUCTOR_RANGE_RING_COLOR
        scale_val = self._map_scale()
        layers = getattr(self.game, 'playback_layers', None)
        for hex_coord, (hex_center_pixel, hex_points_objects) in visible_hex_geometry.items():
            hex_obj = system.hexes[hex_coord]

            # Draw celestial bodies
            solid_icon_radius = None
            for body in hex_obj.celestial_bodies:
                body_color = DARK_GRAY
                body_radius = int(3 * scale_val)
                should_draw_circle = True
                wormhole_ring = None

                if isinstance(body, Star):
                    body_color = STAR_COLORS.get(body.star_type, YELLOW)
                    body_radius = int(8 * scale_val)
                elif isinstance(body, Planet):
                    body_color = _PLANET_COLOR_MAP.get(body.planet_type, CYAN)
                    body_radius = int(4 * scale_val)
                elif isinstance(body, Moon):
                    body_color = (200, 200, 200)
                    body_radius = int(2 * scale_val)
                elif isinstance(body, ColonizableAsteroid):
                    body_color = (90, 60, 50)
                    body_radius = int(2 * scale_val)
                elif isinstance(body, MetalAsteroid):
                    body_color = (140, 140, 160)
                    body_radius = int(2 * scale_val)
                elif isinstance(body, AsteroidField):
                    self._draw_celestial_field(body, hex_center_pixel, (100, 100, 100))
                    should_draw_circle = False
                elif isinstance(body, IceField):
                    self._draw_celestial_field(body, hex_center_pixel, (173, 216, 230), num_particles=7)
                    should_draw_circle = False
                elif isinstance(body, DebrisField):
                    self._draw_celestial_field(body, hex_center_pixel, (112, 128, 144), num_particles=5)
                    should_draw_circle = False
                elif isinstance(body, Nebula):
                    self._draw_nebula(body, hex_center_pixel)
                    should_draw_circle = False
                elif isinstance(body, Storm):
                    self._draw_storm(body, hex_center_pixel)
                    should_draw_circle = False
                elif isinstance(body, Comet):
                    body_color = CYAN
                    body_radius = int(2 * scale_val)
                elif isinstance(body, Wormhole):
                    body_color = (154, 145, 236)
                    body_radius = int(4 * scale_val)
                    wormhole_ring = wormhole_ring_color(self.game.galaxy, body)
                    if wormhole_ring:
                        pygame.draw.circle(self.screen, wormhole_ring, (hex_center_pixel.x, hex_center_pixel.y),
                                           body_radius + int(2 * scale_val), 1)

                if should_draw_circle:
                    if isinstance(body, (Planet, Moon, ColonizableAsteroid)) and body.id not in pending:
                        draw_ownership_ring(self.screen, self.game, body,
                                            (hex_center_pixel.x, hex_center_pixel.y), body_radius + int(3 * scale_val))
                    if isinstance(body, (Planet, Moon)) and body_radius >= 6:
                        globe(self.screen, (int(hex_center_pixel.x), int(hex_center_pixel.y)), body_radius,
                              body_color, isinstance(body, Planet) and body.planet_type in (PlanetType.TERRAN, PlanetType.GREENHOUSE))
                    else:
                        pygame.draw.circle(self.screen, body_color, (hex_center_pixel.x, hex_center_pixel.y), body_radius)

                if body.is_solid:
                    ring = int(3 * scale_val) if isinstance(body, (Planet, Moon, ColonizableAsteroid)) else 0
                    if wormhole_ring:
                        ring = int(2 * scale_val)
                    solid_icon_radius = max(solid_icon_radius or 0, body_radius + ring)

                if body in self.game.selected_objects:
                    # Stable visual envelopes include ownership rings and animated effects.
                    selection_radius = body_radius
                    if isinstance(body, (Planet, Moon, ColonizableAsteroid)) and displayed_owner(self.game, body):
                        selection_radius += int(3 * scale_val)
                    elif wormhole_ring:
                        selection_radius += int(2 * scale_val)
                    elif isinstance(body, (AsteroidField, IceField, DebrisField)):
                        selection_radius = 10 * scale_val + max(1, int(scale_val))
                    elif isinstance(body, Nebula):
                        selection_radius = 18 * scale_val
                    elif isinstance(body, Storm):
                        selection_radius = 15 * scale_val
                    selection_bounds.append((body, (
                        hex_center_pixel.x - selection_radius - 2,
                        hex_center_pixel.y - selection_radius - 2,
                        2 * selection_radius + 4, 2 * selection_radius + 4,
                    )))

            # Draw Minefields
            visible_mfs = [mf for mf in getattr(hex_obj, 'minefields', []) if self.game.is_minefield_visible(mf)]
            for mf in visible_mfs:
                mf_color = mf.owner.color if mf.owner else RED
                r = int(14 * scale_val)
                pygame.draw.circle(self.screen, mf_color, (int(hex_center_pixel.x), int(hex_center_pixel.y)), r, 1)

            # Draw units
            visible_units = [unit for unit in hex_obj.units if self.game.is_unit_visible(unit)]
            if pending:
                visible_units = [pending.get(unit.id, unit) for unit in visible_units
                                 if unit.id not in pending or pending[unit.id] is not None]
            if layers is not None:
                layers.hexes[hex_coord] = (hex_center_pixel, hex_points_objects, scale_val, solid_icon_radius)
                layers.marker_radii[hex_coord] = solid_icon_radius or 0
            elif visible_units:
                selection_bounds.extend(self._unit_icons.draw(
                    self.screen, visible_units, center=hex_center_pixel,
                    vertices=hex_points_objects, scale=scale_val, solid_radius=solid_icon_radius,
                    selected=self.game.selected_objects, viewer=current_viewer,
                    text_scale=display_cfg.text_scale,
                ))

            # Draw construction marker badge if hex contains active construction
            sector_jobs = get_sector_construction_jobs(hex_obj, viewer=current_viewer)
            if sector_jobs and layers is not None:
                layers.add_badge(sector_jobs, hex_center_pixel, scale_val)
            elif sector_jobs:
                badge_radius = max(2, int(3.5 * scale_val))
                badge_x = int(hex_center_pixel.x + 14 * scale_val)
                badge_y = int(hex_center_pixel.y - 14 * scale_val)
                pygame.draw.circle(self.screen, CONSTRUCTOR_RANGE_RING_COLOR, (badge_x, badge_y), badge_radius, 1)
                pygame.draw.line(self.screen, CONSTRUCTOR_RANGE_RING_COLOR, (badge_x - badge_radius + 1, badge_y), (badge_x + badge_radius - 1, badge_y), 1)
                pygame.draw.line(self.screen, CONSTRUCTOR_RANGE_RING_COLOR, (badge_x, badge_y - badge_radius + 1), (badge_x, badge_y + badge_radius - 1), 1)


        # 3. Highlight Hovered Hex

        if self.game.system_view_mouse_hover_hex:
            q, r = self.game.system_view_mouse_hover_hex
            hex_points_objects = self._hex_vertices(q, r)
            hex_points_tuples = [p.to_tuple() for p in hex_points_objects]
            pygame.draw.polygon(self.overlay_surface, HOVER_HIGHLIGHT_COLOR, hex_points_tuples, 2)

        # 4. Highlight Selected Hex
        for obj in self.game.selected_objects:
            if isinstance(obj, Hex):
                if obj.in_system == self.game.current_system_name:
                     hex_points_objects = self._hex_vertices(obj.q, obj.r)
                     hex_points_tuples = [p.to_tuple() for p in hex_points_objects]
                     pygame.draw.polygon(self.overlay_surface, SELECTION_HIGHLIGHT_COLOR, hex_points_tuples, 2)

        # 5. Highlight Hex Containing the Selected Unit/Body/Job
        for obj in self.game.selected_objects:
            selected_object_hex = None
            if isinstance(obj, Unit):
                unit: Unit = obj
                if unit.in_system == self.game.current_system_name:
                    selected_object_hex = unit.in_hex
            elif isinstance(obj, CelestialBody):
                body: CelestialBody = obj
                if body.in_system == self.game.current_system_name:
                    selected_object_hex = body.in_hex
            elif hasattr(obj, 'in_system') and hasattr(obj, 'in_hex'):
                if obj.in_system == self.game.current_system_name:
                    selected_object_hex = obj.in_hex

            if selected_object_hex:
                q, r = selected_object_hex
                hex_points_objects = self._hex_vertices(q, r)
                hex_points_tuples = [p.to_tuple() for p in hex_points_objects]
                pygame.draw.polygon(self.overlay_surface, GRAY, hex_points_tuples, 2)

        # 5b. Highlight Hyperdrive Inter-Sector Jump Distance
        self._draw_hyperdrive_jump_range_highlight(system)

        # 5c. Highlight Sensors Inter-Sector Range
        self._draw_sensors_range_highlight(system)

        # 6. Draw Order Lines (Hex Jumps)
        self._draw_system_view_order_lines(system)

        # Keep selection visible above environmental effects, range fills and orders.
        for obj, rect in selection_bounds:
            draw_selection_brackets(self.overlay_surface, selection_color_for(obj, self.game), rect)

    def _draw_hyperdrive_jump_range_highlight(self, system):
        """Draws a hexgrid highlight showing inter-sector jump distance when a unit with Hyperdrive is selected
        and Hyperdrive is selected in the sidebar component dropdown menu during System View."""
        if getattr(self.game, 'view_mode', None) != 'system':
            return

        active_tab = getattr(self.game, 'selected_unit_tab', 'basic_info')
        if active_tab != 'components':
            return

        selected_comp_name = getattr(self.game, 'selected_component_name', None)
        if selected_comp_name != "Hyperdrive":
            return

        for obj in self.game.selected_objects:
            if isinstance(obj, Unit) and obj.hyperdrive_component:
                if obj.in_system == self.game.current_system_name and obj.in_hex is not None:
                    unit: Unit = obj
                    hd_comp = unit.hyperdrive_component
                    effective_jump_range = int(hd_comp.jump_range * unit.xp_multiplier(XP_JUMP_RANGE_BONUS))

                    if effective_jump_range <= 0:
                        continue

                    q_start, r_start = unit.in_hex

                    # Highlight reachable hexes within effective jump range in the current system
                    if hasattr(system, 'hexes'):
                        for hex_coord, hex_obj in system.hexes.items():
                            hq, hr = hex_coord
                            dist = hex_distance(q_start, r_start, hq, hr)
                            if dist <= effective_jump_range:
                                hex_pts = [p.to_tuple() for p in self._hex_vertices(hq, hr)]
                                pygame.draw.polygon(self.overlay_surface, HYPERDRIVE_RANGE_HEX_FILL_COLOR, hex_pts, 0)

    def _draw_sensors_range_highlight(self, system):
        """Draws a hexgrid highlight showing inter-sector sensor radius when a unit with Sensors is selected
        and Sensors component is selected in the sidebar component dropdown menu during System View."""
        if getattr(self.game, 'view_mode', None) != 'system':
            return

        active_tab = getattr(self.game, 'selected_unit_tab', 'basic_info')
        if active_tab != 'components':
            return

        selected_comp_name = getattr(self.game, 'selected_component_name', None)
        if selected_comp_name != "Sensors":
            return

        for obj in self.game.selected_objects:
            if isinstance(obj, Unit) and obj.sensors_component:
                if obj.in_system == self.game.current_system_name and obj.in_hex is not None:
                    unit: Unit = obj
                    sensors_comp = unit.sensors_component
                    if getattr(sensors_comp, 'is_destroyed', False):
                        continue
                    from environmental_effects import long_range_sensor_hexes
                    sensor_range = long_range_sensor_hexes(unit)

                    if sensor_range <= 0:
                        continue

                    q_start, r_start = unit.in_hex

                    # Highlight hexes within inter-sector sensor range in the current system
                    if hasattr(system, 'hexes'):
                        for hex_coord, hex_obj in system.hexes.items():
                            hq, hr = hex_coord
                            dist = hex_distance(q_start, r_start, hq, hr)
                            if dist <= sensor_range:
                                hex_pts = [p.to_tuple() for p in self._hex_vertices(hq, hr)]
                                pygame.draw.polygon(self.overlay_surface, SENSOR_RANGE_HEX_FILL_COLOR, hex_pts, 0)

    def _draw_system_view_order_lines(self, system):
        units_to_process = []
        current_turn_player = self.game.players[self.game.current_player_index] if self.game.players else None
        if not current_turn_player:
            return
        
        for obj in self.game.selected_objects:
            if isinstance(obj, Unit):
                if obj.owner == current_turn_player and obj.commander_component:
                    units_to_process.append((obj, obj.in_hex))
        
        if self.game.system_view_mouse_hover_hex:
            units_in_hovered_hex = system.get_units_in_hex(self.game.system_view_mouse_hover_hex)
            for unit in units_in_hovered_hex:
                if unit.owner == current_turn_player and unit.commander_component and unit not in [u for u, _ in units_to_process]:
                    units_to_process.append((unit, self.game.system_view_mouse_hover_hex))
        
        if not units_to_process:
            return
            
        for unit, current_hex in units_to_process:
            all_hex_waypoints = []
            
            def collect_all_hex_waypoints(order, start_hex, start_system, sequence_index, is_current=False):
                end_of_sub_orders_pos = start_hex
                end_of_sub_orders_sys = start_system
                
                for sub_order in list(order.sub_orders):
                    end_of_sub_orders_pos, end_of_sub_orders_sys, sequence_index = collect_all_hex_waypoints(
                        sub_order,
                        end_of_sub_orders_pos,
                        end_of_sub_orders_sys,
                        sequence_index,
                        is_current
                    )

                if order.order_type == OrderType.REACH_WAYPOINT:
                    dsys = order.parameters.get("destination_system_name")
                    dhex = order.parameters.get("destination_hex_coord")

                    if dsys and dhex and (dhex != start_hex or dsys != start_system):
                        is_wormhole_jump = start_system != dsys
                        all_hex_waypoints.append({
                            'start_hex': start_hex,
                            'start_system': start_system,
                            'end_hex': dhex,
                            'end_system': dsys,
                            'is_current': is_current,
                            'is_sub_order': order.parent_order is not None,
                            'sequence_index': sequence_index,
                            'is_wormhole_jump': is_wormhole_jump,
                            'order_type': order.order_type
                        })
                        final_pos = dhex
                        final_sys = dsys
                        sequence_index += 1
                    else:
                        final_pos = start_hex
                        final_sys = start_system
                
                elif order.order_type in [OrderType.MOVE, OrderType.DEFEND]:
                    dsys = order.parameters.get("destination_system_name")
                    dhex = order.parameters.get("destination_hex_coord")

                    start_of_final_leg_pos = end_of_sub_orders_pos
                    start_of_final_leg_sys = end_of_sub_orders_sys

                    if dsys and dhex and (dhex != start_of_final_leg_pos or dsys != start_of_final_leg_sys):
                        is_wormhole_jump = start_of_final_leg_sys != dsys
                        all_hex_waypoints.append({
                            'start_hex': start_of_final_leg_pos,
                            'start_system': start_of_final_leg_sys,
                            'end_hex': dhex,
                            'end_system': dsys,
                            'is_current': is_current,
                            'is_sub_order': False,
                            'sequence_index': sequence_index,
                            'is_wormhole_jump': is_wormhole_jump,
                            'order_type': order.order_type
                        })
                        final_pos = dhex
                        final_sys = dsys
                        sequence_index += 1
                    else:
                        final_pos = end_of_sub_orders_pos
                        final_sys = end_of_sub_orders_sys
                elif order.order_type in {OrderType.ATTACK, OrderType.ATTACK_LONG_RANGE}:
                    from tactical_abilities import combat_target
                    target_unit_id = order.parameters["target_unit_id"]
                    target_unit = combat_target(self.game.galaxy, target_unit_id)
                    if target_unit:
                        all_hex_waypoints.append({
                            'start_hex': start_hex,
                            'start_system': start_system,
                            'end_hex': target_unit.in_hex,
                            'end_system': target_unit.in_system,
                            'is_current': is_current,
                            'is_sub_order': False,
                            'sequence_index': sequence_index,
                            'is_wormhole_jump': False,
                            'order_type': order.order_type
                        })
                        final_pos = target_unit.in_hex
                        final_sys = target_unit.in_system
                        sequence_index += 1
                    else:
                        final_pos = end_of_sub_orders_pos
                        final_sys = end_of_sub_orders_sys
                elif order.order_type in [OrderType.USE_ABILITY, OrderType.CONSTRUCT]:
                    target_unit_id = order.parameters.get("target_unit_id")
                    target_position = order.parameters.get("target_position")
                    target_sys = order.parameters.get("target_system_name")
                    target_hex = order.parameters.get("target_hex_coord")
                    
                    if target_unit_id is not None:
                        target_unit = self.game.galaxy.get_unit_by_id(target_unit_id)
                        if target_unit:
                            all_hex_waypoints.append({
                                'start_hex': end_of_sub_orders_pos,
                                'start_system': end_of_sub_orders_sys,
                                'end_hex': target_unit.in_hex,
                                'end_system': target_unit.in_system,
                                'is_current': is_current,
                                'is_sub_order': False,
                                'sequence_index': sequence_index,
                                'is_wormhole_jump': end_of_sub_orders_sys != target_unit.in_system,
                                'order_type': order.order_type
                            })
                            final_pos = target_unit.in_hex
                            final_sys = target_unit.in_system
                            sequence_index += 1
                        else:
                            final_pos = end_of_sub_orders_pos
                            final_sys = end_of_sub_orders_sys
                    elif target_position and target_sys and target_hex:
                        all_hex_waypoints.append({
                            'start_hex': end_of_sub_orders_pos,
                            'start_system': end_of_sub_orders_sys,
                            'end_hex': target_hex,
                            'end_system': target_sys,
                            'is_current': is_current,
                            'is_sub_order': order.parent_order is not None,
                            'sequence_index': sequence_index,
                            'is_wormhole_jump': end_of_sub_orders_sys != target_sys,
                            'order_type': order.order_type
                        })
                        final_pos = target_hex
                        final_sys = target_sys
                        sequence_index += 1
                    else:
                        final_pos = end_of_sub_orders_pos
                        final_sys = end_of_sub_orders_sys
                else:
                    final_pos = end_of_sub_orders_pos
                    final_sys = end_of_sub_orders_sys

                return final_pos, final_sys, sequence_index
                
            current_position = current_hex
            current_system_name = unit.in_system
            sequence_counter = 0
            
            active_root = (
                unit.commander_component.current_order
                or unit.commander_component.get_active_order_root()
            )
            if active_root:
                current_position, current_system_name, sequence_counter = collect_all_hex_waypoints(
                    active_root,
                    current_position,
                    current_system_name,
                    sequence_counter, 
                    True
                )
            
            for queued_order in list(unit.commander_component.orders_queue):
                current_position, current_system_name, sequence_counter = collect_all_hex_waypoints(
                    queued_order, 
                    current_position,
                    current_system_name,
                    sequence_counter, 
                    False
                )
            
            if unit.hyperdrive_component and unit.hyperdrive_component.hex_jump_target:
                target_hex = unit.hyperdrive_component.hex_jump_target[0] if isinstance(unit.hyperdrive_component.hex_jump_target, tuple) else unit.hyperdrive_component.hex_jump_target
                if target_hex != current_hex:
                    if not any(wp['end_hex'] == target_hex and wp['start_hex'] == current_hex for wp in all_hex_waypoints):
                        all_hex_waypoints.insert(0, {
                            'start_hex': current_hex,
                            'start_system': system.name,
                            'end_hex': target_hex,
                            'end_system': system.name,
                            'is_current': True,
                            'is_sub_order': False,
                            'is_wormhole_jump': False,
                            'sequence_index': -1
                        })
            
            filtered_waypoints = []
            
            for wp in all_hex_waypoints:
                if wp['start_hex'] == unit.in_hex:
                    wp['start_system'] = unit.in_system
            
            wormhole_jumps = []
            internal_waypoints = []
            
            for waypoint in all_hex_waypoints:
                if waypoint['start_system'] == system.name and waypoint['end_system'] == system.name:
                    internal_waypoints.append(waypoint)
                elif waypoint['is_wormhole_jump'] and (waypoint['start_system'] == system.name or waypoint['end_system'] == system.name):
                    wormhole_jumps.append(waypoint)
            
            filtered_waypoints.extend(internal_waypoints)
            
            corrected_waypoints = []
            for wp in all_hex_waypoints:
                if wp['start_hex'] == unit.in_hex and wp['start_system'] != unit.in_system:
                    continue
                if not wp['is_wormhole_jump'] and wp['start_system'] != unit.in_system and wp['start_hex'] == unit.in_hex:
                    continue
                corrected_waypoints.append(wp)
                
            all_hex_waypoints = corrected_waypoints
            
            for jump in wormhole_jumps:
                if jump['start_system'] == system.name:
                    wormhole_hex = None
                    for hex_coord, hex_obj in system.hexes.items():
                        for body in hex_obj.celestial_bodies:
                            if isinstance(body, Wormhole) and body.exit_system_name == jump['end_system']:
                                wormhole_hex = hex_coord
                                break
                        if wormhole_hex:
                            break
                    
                    if wormhole_hex:
                        filtered_waypoints.append({
                            'start_hex': jump['start_hex'],
                            'start_system': system.name,
                            'end_hex': wormhole_hex,
                            'end_system': system.name,
                            'is_current': jump['is_current'],
                            'is_sub_order': jump['is_sub_order'],
                            'sequence_index': jump['sequence_index'],
                            'is_wormhole_jump': False
                        })
                elif jump['end_system'] == system.name:
                    wormhole_hex = None
                    for hex_coord, hex_obj in system.hexes.items():
                        for body in hex_obj.celestial_bodies:
                            if isinstance(body, Wormhole) and body.exit_system_name == jump['start_system']:
                                wormhole_hex = hex_coord
                                break
                        if wormhole_hex:
                            break
                    
                    if wormhole_hex:
                        filtered_waypoints.append({
                            'start_hex': wormhole_hex,
                            'start_system': system.name,
                            'end_hex': jump['end_hex'],
                            'end_system': system.name,
                            'is_current': jump['is_current'],
                            'is_sub_order': jump['is_sub_order'],
                            'sequence_index': jump['sequence_index'],
                            'is_wormhole_jump': False
                        })
                
            assert all(wp['start_system'] == system.name and wp['end_system'] == system.name for wp in filtered_waypoints), "Filtering error: some waypoints are outside current system!"

            filtered_waypoints.sort(key=lambda wp: wp['sequence_index'])
            
            path_segments = []
            current_segment = []
            
            for i, waypoint in enumerate(filtered_waypoints):
                if i == 0:
                    current_segment.append(waypoint)
                else:
                    prev_wp = filtered_waypoints[i-1]
                    if waypoint['sequence_index'] == prev_wp['sequence_index'] + 1:
                        current_segment.append(waypoint)
                    else:
                        if current_segment:
                            path_segments.append(current_segment)
                        current_segment = [waypoint]
            
            if current_segment:
                path_segments.append(current_segment)
                
            for segment_index, segment in enumerate(path_segments):
                for i, jump in enumerate(segment):
                    start_q, start_r = jump['start_hex']
                    end_q, end_r = jump['end_hex']
                        
                    if jump['is_wormhole_jump']:
                        if jump['start_system'] == system.name:
                            wormhole_hex = None
                            for hex_coord, hex_obj in system.hexes.items():
                                for body in hex_obj.celestial_bodies:
                                    if isinstance(body, Wormhole) and body.exit_system_name == jump['end_system']:
                                        wormhole_hex = hex_coord
                                        break
                                if wormhole_hex:
                                    break
                            
                            if wormhole_hex:
                                start_pixel_point = self._hex_to_pixel(start_q, start_r)
                                end_pixel_point = self._hex_to_pixel(wormhole_hex[0], wormhole_hex[1])
                                start_x, start_y = start_pixel_point.x, start_pixel_point.y
                                end_x, end_y = end_pixel_point.x, end_pixel_point.y
                            else:
                                continue
                        elif jump['end_system'] == system.name:
                            wormhole_hex = None
                            for hex_coord, hex_obj in system.hexes.items():
                                for body in hex_obj.celestial_bodies:
                                    if isinstance(body, Wormhole) and body.exit_system_name == jump['start_system']:
                                        wormhole_hex = hex_coord
                                        break
                                if wormhole_hex:
                                    break
                            
                            if wormhole_hex:
                                start_pixel_point = self._hex_to_pixel(wormhole_hex[0], wormhole_hex[1])
                                end_pixel_point = self._hex_to_pixel(end_q, end_r)
                                start_x, start_y = start_pixel_point.x, start_pixel_point.y
                                end_x, end_y = end_pixel_point.x, end_pixel_point.y
                            else:
                                continue
                    else:
                        start_pixel_point = self._hex_to_pixel(start_q, start_r)
                        end_pixel_point = self._hex_to_pixel(end_q, end_r)
                        start_x, start_y = start_pixel_point.x, start_pixel_point.y
                        end_x, end_y = end_pixel_point.x, end_pixel_point.y
                    
                    if jump.get('order_type') in {OrderType.ATTACK, OrderType.ATTACK_LONG_RANGE}:
                        line_color = RED
                        line_width = 2
                    elif jump.get('order_type') == OrderType.USE_ABILITY:
                        line_color = (255, 105, 180)  # Hot Pink
                        line_width = 2
                    elif jump['is_current']:
                        line_width = 2
                        line_color = HEX_JUMP_ORDER_LINE_COLOR
                    else:
                        line_width = 1
                        line_color = (max(HEX_JUMP_ORDER_LINE_COLOR[0] - 40, 0),
                                    max(HEX_JUMP_ORDER_LINE_COLOR[1] - 40, 0),
                                    max(HEX_JUMP_ORDER_LINE_COLOR[2] - 40, 0))
                    
                    pygame.draw.line(self.overlay_surface, line_color, (start_x, start_y), (end_x, end_y), line_width)
                    
                    circle_size = 5 if jump['is_current'] else 3
                    pygame.draw.circle(self.overlay_surface, line_color, (end_x, end_y), circle_size, 1)

    def _draw_nebula(self, nebula, pos_px):
        num_circles = 15
        scale_val = self._map_scale()
        base_radius = 10.0 * scale_val
        max_offset = base_radius * 0.6

        # Seed the random number generator for consistent nebula appearance
        rng = Random(nebula.id)

        for _ in range(num_circles):
            offset_x = rng.uniform(-max_offset, max_offset)
            offset_y = rng.uniform(-max_offset, max_offset)
            circle_pos = (pos_px.x + offset_x, pos_px.y + offset_y)

            radius_variation = rng.uniform(0.5, 1.2)
            circle_radius = min(int(base_radius * radius_variation), int(base_radius - math.hypot(offset_x, offset_y)))

            if circle_radius <= 0:
                continue

            if self._is_circle_off_screen(circle_pos, circle_radius):
                continue

            alpha = rng.randint(20, 50)
            color = NEBULA_COLORS[nebula.nebula_type]
            color = (color[0], color[1], color[2], alpha)

            circle_surface = self._get_cached_circle_surface(circle_radius, color)
            if circle_surface:
                self.overlay_surface.blit(circle_surface, (circle_pos[0] - circle_radius, circle_pos[1] - circle_radius))
        

    def _draw_celestial_field(self, field, pos_px, base_color, num_particles=15):
        num_asteroids = num_particles
        scale_val = self._map_scale()
        field_radius = 10 * scale_val
        time_ms = pygame.time.get_ticks()

        rng = Random(field.id)

        for i in range(num_asteroids):
            initial_angle = rng.uniform(0, 360)
            initial_radius = rng.uniform(field_radius * 0.2, field_radius)
            rotation_speed = rng.uniform(-3.0, 3.0)
            asteroid_size = max(1, int(1 * scale_val))
            color_variation = rng.randint(-20, 20)
            asteroid_color = (max(0, min(255, base_color[0] + color_variation)),
                              max(0, min(255, base_color[1] + color_variation)),
                              max(0, min(255, base_color[2] + color_variation)))

            current_angle_rad = math.radians(initial_angle + (time_ms / 500.0) * rotation_speed)
            offset_x = initial_radius * math.cos(current_angle_rad)
            offset_y = initial_radius * math.sin(current_angle_rad)
            asteroid_pos = (pos_px.x + offset_x, pos_px.y + offset_y)

            pygame.draw.circle(self.screen, asteroid_color, asteroid_pos, asteroid_size)


    def _draw_storm(self, storm, pos_px):
        num_circles = 25
        scale_val = self._map_scale()
        base_radius = 10.0 * scale_val
        time_ms = pygame.time.get_ticks()

        rng = Random(storm.id)

        for i in range(num_circles):
            initial_angle = rng.uniform(0, 360)
            initial_radius = rng.uniform(base_radius * 0.1, base_radius * 0.9)
            rotation_speed = rng.uniform(-3.0, 3.0)
            circle_base_radius = int(min(base_radius-initial_radius, base_radius*rng.uniform(0.2, 0.5)))
            if circle_base_radius < 1:
                continue

            alpha = rng.randint(30, 60)
            color = STORM_COLORS[storm.storm_type]
            color = (color[0], color[1], color[2], alpha)

            current_angle_rad = math.radians(initial_angle + (time_ms / 100.0) * rotation_speed)
            offset_x = initial_radius * math.cos(current_angle_rad)
            offset_y = initial_radius * math.sin(current_angle_rad)
            circle_pos = (pos_px.x + offset_x, pos_px.y + offset_y)

            if self._is_circle_off_screen(circle_pos, circle_base_radius):
                continue

            circle_surface = self._get_cached_circle_surface(circle_base_radius, color)
            if circle_surface:
                self.overlay_surface.blit(circle_surface, (circle_pos[0] - circle_base_radius, circle_pos[1] - circle_base_radius))


        rng = self._lightning
        if rng.random() < 0.05:
            num_bolts = rng.randint(1, 3)
            for _ in range(num_bolts):
                angle = rng.uniform(0, 2 * math.pi)
                length = rng.uniform(base_radius * .5, base_radius * .96)
                end_pos_x = pos_px.x + length * math.cos(angle)
                end_pos_y = pos_px.y + length * math.sin(angle)
                pygame.draw.line(self.overlay_surface, STORM_LIGHTNING_COLOR, (pos_px.x, pos_px.y), (end_pos_x, end_pos_y), 1)
