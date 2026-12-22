"""Small real planetary engagements for rules and playback tests."""
from constants import HullSize, PlanetType
from domain.celestials import Planet
from game_ai.commands import CommandGateway
from game_ai.contracts import Command, CommandBatch
from geometry import Position
from planetary_warfare import process_actions
from tests.support.campaigns import ship
from unit_components.antimatter import AntimatterStorage
from unit_components.movement import Engines
from unit_components.planetary import SiegeBatteryComponent, TroopTransportComponent


def world(game, owner=0, cls=Planet, sector=(0, 0), population=50):
    body = cls(sector, 'Sol', PlanetType.TERRAN) if cls is Planet else cls(sector, 'Sol')
    body.owner = game.players[owner]
    body.population = population
    game.galaxy.systems['Sol'].add_celestial_body(body)
    return body


def vessel(game, body, *, siege=False, troops=0):
    unit = ship(game, hull=HullSize.MEDIUM, sector=body.in_hex)
    unit.position = Position(body.collision_radius + 150, 0)
    unit.in_galaxy = game.galaxy
    unit.add_component(Engines(unit, speed=100))
    unit.add_component(AntimatterStorage(unit, max_capacity=200))
    unit.antimatter_component.current_amount = 200
    unit.add_component(SiegeBatteryComponent(unit) if siege else TroopTransportComponent(unit))
    if not siege:
        unit.troop_transport_component.troops = troops
    return unit


def issue(game, *commands):
    return CommandGateway(game).apply_batch(game.players[0], CommandBatch(tuple(Command.from_dict(c) for c in commands)))


def action(unit, body, kind='invade_planet', amount=40, queue=False):
    return dict(type=kind, unit_ids=[unit.id], target_id=body.id, queue=queue,
                **({'amount': amount} if kind != 'bombard_planet' else {}))


def phase(game):
    for system in game.galaxy.systems.values():
        for unit, _ in system.get_all_units():
            if unit.owner == game.players[0]:
                unit.commander_component.update()
    process_actions(game, game.players[0])
