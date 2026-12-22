"""Reproducible, renderer-level review scenes using a real game and GUI."""
from copy import copy
from dataclasses import replace
import random

import pygame

from constants import HullSize, StormType
from display_config import DisplayConfig
from domain.celestials import Storm
from domain.coordinates import HexCoord
from domain.identity import GameObject
from domain.players import Player
from geometry import Position
from rendering.turn_scene import Scene, Timeline
from tests.support.assaults import world
from tests.support.campaigns import campaign, ship
from turn_briefing import initialize_campaign, finish_window
from turn_effects import Marker, Phase, Recorder
from unit_components.antimatter import AntimatterStorage
from unit_components.constructor import Constructor
from unit_components.enums import TurretType
from unit_components.movement import Engines
from unit_components.weapons import Turret, Weapons
from unit_orders.movement import ReachWaypointOrder


def fleet(game_factory, monkeypatch, size=(1280, 720)):
    game = game_factory(display_config=DisplayConfig(*size, False))
    monkeypatch.setattr(pygame.time, 'get_ticks', lambda: 1250)
    monkeypatch.setattr(pygame.mouse, 'get_pos', lambda: (16, 105))
    monkeypatch.setattr(GameObject, 'object_counter', 1)
    monkeypatch.setattr(Player, 'player_counter', 0)
    game.renderer.system_renderer._lightning.seed(7)
    game.renderer.sector_renderer.celestial_renderer._lightning.seed(7)
    state = random.getstate()
    try:
        random.seed(41)
        for key, value in vars(campaign()).items():
            if key not in ('display_config', 'deselect_object'):
                setattr(game, key, value)
        game.current_sector_coord = HexCoord(0, 0)
        galaxy = game.galaxy
        galaxy.game = game
        for name, pos in [('Sol', (780, 500)), ('Beta', (1760, 950)),
                          ('Altair', (640, 1130)), ('Vega', (1970, 350)),
                          ('Meridian', (1280, 220)), ('Capella', (350, 290))]:
            system = copy(galaxy.systems['Sol'])
            system.name, system.position, system.radius = name, Position(*pos), 4
            system.hexes, system.celestial_bodies_by_id = {}, {}
            system.generate_grid()
            galaxy.systems[name] = system
        for a, b in [('Sol', 'Beta'), ('Altair', 'Vega'), ('Capella', 'Sol'),
                     ('Sol', 'Meridian'), ('Beta', 'Vega'), ('Altair', 'Sol')]:
            galaxy.add_wormhole_pair(a, b)
        game.players[0].color, game.players[1].color = (80, 222, 255), (255, 139, 94)
        planet = world(game, 1)
        planet.name = 'Pelagos'
        game.players[1].homeworld_id = planet.id
        galaxy.systems['Sol'].hexes[(0, 0)].update_static_inhibition_zones()
        game.players[0].homeworld_id = world(game, 0, sector=(-1, 1)).id
        remembered = world(game, 1, sector=(-2, -1))
        game.players[0].planetary_intel[remembered.id] = {'owner_id': 1, 'observed_turn': 3}
        world(game, 1, sector=(3, -2))
        actor = ship(game, 'Vanguard', hull=HullSize.MEDIUM)
        actor.position = Position(-1660, -340)
        actor.add_component(Engines(actor, speed=175))
        actor.add_component(AntimatterStorage(actor, max_capacity=200))
        actor.antimatter_component.current_amount = 154
        actor.sensors_component.short_range_radius = 3400
        actor.sensors_component.long_range_hexes = 1
        weapons = Weapons(actor)
        weapons.add_turret(Turret(TurretType.BEAM, 10, 880, 2, actor))
        actor.add_component(weapons)
        station = ship(game, 'Foundry', hull=HullSize.LARGE)
        station.position = Position(-940, 890)
        wing = ship(game, 'Echo', hull=HullSize.STRIKECRAFT_WING)
        wing.position = Position(-2220, 550)
        target = ship(game, 'Interceptor', owner=1, hull=HullSize.SMALL)
        target.position = Position(1020, -620)
        target.add_component(Engines(target, speed=200))
        ship(game, 'Radar', owner=1, sector=(1, 0))
        for unit in (actor, station, target, wing):
            unit.in_galaxy = galaxy
        actor.commander_component.add_order(ReachWaypointOrder(actor, {
            'destination_system_name': 'Sol', 'destination_hex_coord': (0, 0),
            'destination_position': Position(850, 150)}))
        initialize_campaign(game)
        finish_window(game, game.current_player)
        game.gui.show_game_ui()
        game.recompute_visibility()
        game.selected_objects = [actor]
        game.sector_zoom = 2.7
        return game, actor, target, station
    finally:
        random.setstate(state)


def show(game, mode):
    game.view_mode = mode
    game.update_side_bar_content()
    game.update_player_turn_display()
    game.update_view_specific_labels()
    game.gui.update(.1)
    game.gui.update(.1)
    game.renderer.draw()


def crowd(game, station):
    builder = Constructor(station, hull_cost=10)
    station.add_component(builder)
    builder.current_construction_target = dict(template_name="Missile Frigate", system_name='Sol',
                                               hex_coord=(0, 0), position=Position(-620, 1090))
    builder.construction_progress, builder.time_to_build = 3, 10
    for i in range(60):
        unit = ship(game, f'Vector {i:02}', hull=HullSize.MEDIUM)
        unit.add_component(Engines(unit, speed=200))
        unit.position = Position(-1860 + i % 10 * 103, -550 + i // 10 * 94)
    game.recompute_visibility()


def storm(game):
    game.current_sector_coord = HexCoord(0, 2)
    game.galaxy.systems['Sol'].add_celestial_body(Storm(game.current_sector_coord, 'Sol', StormType.PLASMA))
    game.sector_zoom = 15.
    game.selected_objects = []
    game.recompute_visibility()


def volley(game, actor, target):
    sector = game.galaxy.systems['Sol'].hexes[(0, 0)]
    recorder = Recorder(game, actor.owner, sector)
    scene = Scene.capture(game, recorder)
    source, victim = Marker.copy(actor), Marker.copy(target)
    recorder.next_phase(Phase.VOLLEY)
    for i in range(48):
        start = replace(source, id=500+i, y=-950+i*36, x=-1100-i%4*130, name=f'Scout {i}')
        scene.markers[start.id] = start
        recorder.add(('beam', 'mass_driver', 'missile')[i % 3], start, victim)
    recorder.add('beam', source, victim).destroyed = True
    return Timeline(scene, recorder)
