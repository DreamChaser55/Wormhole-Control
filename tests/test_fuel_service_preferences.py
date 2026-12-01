"""Optional fuel priorities and departure levels preserve reserve and save rules."""
import json
from types import SimpleNamespace

import pytest

from antimatter_logistics import automatic_recipient
from constants import HullSize, StarType
from domain.celestials import Star, Wormhole
from game_ai.contracts import Command, ContractError
from game_ai.observation import build_observation
from geometry import Position
from save_manager import serialize_game_state, deserialize_game_state
from tests.support.campaigns import campaign, ship
from tests.support.commands import issue
from turn_processor import TurnProcessor
from unit_components.antimatter import AntimatterStorage, AntimatterHarvester
from unit_components.movement import Engines
from unit_components.wormhole_destabilizer import WormholeDestabilizerComponent
from unit_components.wormhole_stabilizer import WormholeStabilizerComponent
from unit_orders.wormhole_destabilizer import DestabilizeWormholeOrder
from unit_orders.wormhole_stabilizer import StabilizeWormholeOrder
from wormhole_stabilization import process_support


def scenario(harvesting=True, amount=100, *, destabilizer=False):
    game = campaign()
    game.galaxy.game = game

    def vessel(name, fuel, capacity, x):
        unit = ship(game, name, hull=HullSize.MEDIUM)
        unit.position = Position(x, 0)
        unit.add_component(AntimatterStorage(unit, max_capacity=capacity))
        unit.antimatter_component.current_amount = fuel
        return unit

    actor = vessel('Fuel service', amount, 150, 1000)
    actor.add_component(Engines(actor, speed=100))
    if harvesting:
        actor.add_component(AntimatterHarvester(actor))
        source = Star(in_system='Sol', star_type=StarType.G_TYPE)
        source.in_hex = (0, 0)
        game.galaxy.systems['Sol'].add_celestial_body(source)
    else:
        source = vessel('Source depot', 600, 600, 1000)
    depot = vessel('Refinery', 164.25, 200, 1100)
    tender = vessel('Tender', 26.83, 150, 1400)
    support_component = WormholeDestabilizerComponent if destabilizer else WormholeStabilizerComponent
    tender.add_component(support_component(tender))
    entry, exit_ = Wormhole((0, 0), 'Sol', 'Beta'), Wormhole((0, 0), 'Beta', 'Sol')
    entry.position = Position(1400, 0)
    entry.exit_wormhole_id, exit_.exit_wormhole_id = exit_.id, entry.id
    for body in (entry, exit_):
        game.galaxy.systems[body.in_system].add_celestial_body(body)
        game.galaxy.wormholes[body.id] = body
    support_order = DestabilizeWormholeOrder if destabilizer else StabilizeWormholeOrder
    tender.commander_component.add_order(support_order(tender, {'target_id': entry.id}))
    process_support(game, tender.owner)
    assert tender.antimatter_component.current_amount == pytest.approx(21.83)
    kind = 'continuous_resupply' if harvesting else 'continuous_antimatter_transport'
    return game, actor, source, depot, tender, kind


@pytest.mark.parametrize('destabilizer', [False, True])
def test_service_priority_chooses_low_fuel_wormhole_device_and_preserves_donor_reserve(destabilizer):
    game, actor, source, depot, tender, kind = scenario(destabilizer=destabilizer)
    assert automatic_recipient(actor, source, game.galaxy, harvesting=True) is depot
    assert automatic_recipient(actor, source, game.galaxy, harvesting=True, priority='service_urgency') is tender
    command = Command(kind, (actor.id,), source_id=source.id, recipient_priority='service_urgency', minimum_load_fraction=.5)
    assert issue(game, actor.owner, command).accepted
    root = actor.commander_component.current_order
    root.update(game.galaxy)
    assert root.phase == 'delivering' and root.active_destination_unit_id == tender.id
    for _ in range(10):
        TurnProcessor(game)._process_movement(actor.owner)
        actor.commander_component.update()
    assert actor.antimatter_component.current_amount >= 60
    assert tender.antimatter_component.current_amount > 21.83


@pytest.mark.parametrize('manual', [False, True])
def test_new_urgent_service_preempts_only_automatic_destinations(manual):
    game, actor, source, depot, tender, kind = scenario()
    tender.antimatter_component.current_amount = 150
    assert issue(game, actor.owner, Command(kind, (actor.id,), source_id=source.id,
                                          target_id=depot.id if manual else None,
                                          minimum_load_fraction=.5, recipient_priority='service_urgency')).accepted
    root = actor.commander_component.current_order
    root.update(game.galaxy)
    assert root.active_destination_unit_id == depot.id
    tender.antimatter_component.current_amount = 1
    root.update(game.galaxy)
    assert root.active_destination_unit_id == (depot.id if manual else tender.id)


def test_urgent_retarget_skips_an_active_delivery_until_it_is_released():
    game, actor, source, depot, tender, kind = scenario(amount=150)
    tender.antimatter_component.current_amount = tender.antimatter_component.max_capacity
    assert issue(game, actor.owner, Command(kind, (actor.id,), source_id=source.id,
                                          recipient_priority='service_urgency')).accepted
    actor.commander_component.update()
    root = actor.commander_component.current_order
    assert root.active_destination_unit_id == depot.id

    supplier = ship(game, 'Second harvester', hull=HullSize.MEDIUM)
    supplier.position = Position(1000, 0)
    supplier.add_component(Engines(supplier, speed=100))
    supplier.add_component(AntimatterStorage(supplier, max_capacity=150))
    supplier.add_component(AntimatterHarvester(supplier))
    supplier.antimatter_component.current_amount = 150
    tender.antimatter_component.current_amount = 1
    assert issue(game, supplier.owner, Command(kind, (supplier.id,), source_id=source.id,
                                              target_id=tender.id)).accepted
    supplier.commander_component.update()
    scheduled = supplier.commander_component.current_order
    assert scheduled.phase == 'delivering'

    actor.commander_component.update()
    assert root.active_destination_unit_id == depot.id
    assert issue(game, supplier.owner, Command('cancel_order', (supplier.id,), order_id=scheduled.public_id)).accepted
    actor.commander_component.update()
    assert root.active_destination_unit_id == tender.id


def test_urgent_recipient_still_requires_affordable_reachable_delivery():
    game, actor, source, depot, tender, _ = scenario()
    game.galaxy.systems['Sol'].remove_unit(tender)
    tender.in_system = 'Beta'
    game.galaxy.systems['Beta'].add_unit(tender)
    assert automatic_recipient(actor, source, game.galaxy, harvesting=True, priority='service_urgency') is depot


@pytest.mark.parametrize('harvesting', [False, True])
def test_partial_departure_preferences_survive_load_without_execution(harvesting):
    game, actor, source, depot, tender, kind = scenario(harvesting)
    assert issue(game, actor.owner, Command(kind, (actor.id,), source_id=source.id,
                                          minimum_load_fraction=.5, recipient_priority='service_urgency')).accepted
    root = actor.commander_component.current_order
    root.update(game.galaxy)
    assert root.phase == 'delivering' and actor.antimatter_component.current_amount < 150
    observation = build_observation(game, actor.owner)
    public = next(u for u in observation['units'] if u['id'] == actor.id)['current_order']
    assert public['parameters']['recipient_priority'] == 'service_urgency'
    assert public['parameters']['minimum_load_fraction'] == .5
    payload = json.loads(json.dumps(serialize_game_state(game)))
    errors = []
    assert deserialize_game_state(game, payload, on_error=errors.append), errors
    restored = game.galaxy.get_unit_by_id(actor.id)
    assert restored.antimatter_component.current_amount == actor.antimatter_component.current_amount
    assert restored.commander_component.current_order.phase == root.phase
    assert restored.commander_component.current_order.active_destination_unit_id == tender.id
    assert restored.commander_component.current_order.minimum_load_fraction == .5


def test_low_departure_threshold_does_not_waive_harvester_reserve():
    game, actor, source, depot, tender, kind = scenario(amount=40)
    assert issue(game, actor.owner, Command(kind, (actor.id,), source_id=source.id, minimum_load_fraction=.25)).accepted
    root = actor.commander_component.current_order
    root.update(game.galaxy)
    assert root.phase == 'harvesting' and root.public_waiting_reason == 'building_delivery_reserve'
    assert actor.antimatter_component.current_amount == 40


@pytest.mark.parametrize('field,value', [('minimum_load_fraction', 0), ('minimum_load_fraction', 1.1),
                                        ('minimum_load_fraction', True), ('minimum_load_fraction', float('nan')),
                                        ('recipient_priority', 'unknown')])
def test_invalid_preferences_reject_before_commands_or_load_replace_state(field, value):
    game, actor, source, depot, tender, kind = scenario()
    raw = dict(type=kind, unit_ids=[actor.id], source_id=source.id, **{field: value})
    with pytest.raises(ContractError):
        Command.from_dict(raw)
    assert issue(game, actor.owner, Command(kind, (actor.id,), source_id=source.id)).accepted
    root = actor.commander_component.current_order
    saved = json.loads(json.dumps(serialize_game_state(game)))
    # Locate the independent serialized root through the saved galaxy graph.
    def corrupt(value):
        if isinstance(value, dict):
            if value.get('public_id') == root.public_id:
                value['parameters'][field] = value_to_store
                return True
            return any(corrupt(child) for child in value.values())
        return any(corrupt(child) for child in value) if isinstance(value, list) else False
    value_to_store = value
    assert corrupt(saved)
    assert not deserialize_game_state(game, saved)
    assert actor.commander_component.current_order is root


@pytest.mark.parametrize(('size', 'harvesting', 'scroll_body'), [
    pytest.param((1280, 720), True, False, id='resupply-720p'),
    pytest.param((2560, 1440), True, False, id='resupply-1440p'),
    pytest.param((640, 360), True, False, id='resupply-360p'),
    pytest.param((1000, 480), True, True, id='resupply-scrolled'),
    pytest.param((1000, 480), False, True, id='transport-scrolled'),
])
def test_dialog_emits_selected_policy_and_departure_threshold(
    pygame_context, monkeypatch, size, harvesting, scroll_body,
):
    from display_config import DisplayConfig
    from gui.event_router import process_event
    from gui.theme_loader import build_ui_manager
    from input_processor.context_actions import handle_context_menu_action
    from tests.support.pygame_runtime import drain_events

    pygame = pygame_context
    pygame.display.set_mode(size)
    drain_events()
    game, actor, source, _, _, kind = scenario(harvesting)
    # Keep 720p text scaling when forcing the compact viewport to scroll.
    ui_size = (1280, 720) if scroll_body else size
    config = DisplayConfig(*ui_size, False)
    manager = build_ui_manager(config)
    gui = SimpleNamespace(game_instance=game, display_config=config, manager=manager,
                          antimatter_transport_window=None)
    game.gui = gui
    game.selected_objects = [actor]
    if scroll_body:
        manager.set_window_resolution(size)
    sent = []
    monkeypatch.setattr('tactical_ui.issue', lambda _game, command: sent.append(command) or True)

    def click(button):
        pos = button.get_abs_rect().center
        for event_type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            process_event(gui, pygame.event.Event(event_type, button=1, pos=pos))
        for _ in range(8):
            manager.update(0.016)
            events = pygame.event.get()
            if not events:
                return
            for event in events:
                if gui.antimatter_transport_window is not None:
                    process_event(gui, event)
        pytest.fail('Dropdown events did not settle')

    def open_options(dropdown, count):
        click(dropdown.current_state.open_button)
        assert dropdown.current_state is dropdown.menu_states['expanded']
        options = dropdown.current_state.options_selection_list
        assert options.get_image_clipping_rect() is None
        assert options.scroll_bar is None
        buttons = [item['button_element'] for item in options.item_list]
        assert len(buttons) == count
        for button in buttons:
            assert button is not None and button.visible
            assert button.get_image_clipping_rect() is None
        return buttons

    try:
        handle_context_menu_action(game, kind, source)
        window = gui.antimatter_transport_window
        assert window is not None
        manager.update(0.016)
        if scroll_body:
            scroll = window.body.vert_scroll_bar
            assert scroll is not None and scroll.get_abs_rect().width > 0
            scroll.set_scroll_from_start_percentage(1.0)
            manager.update(0.016)

        if not harvesting:
            assert not window.priority.is_enabled
            click(open_options(window.departure, 4)[-2])
            assert window.minimum_load_fraction == .5
            click(open_options(window.mode, 2)[0])

        assert window.priority.is_enabled
        click(open_options(window.priority, 2)[-1])
        click(open_options(window.departure, 4)[-1])
        click(window.start if harvesting else window.queue)
        assert sent == [dict(type=kind, unit_ids=[actor.id], source_id=source.id, target_id=None,
                             queue=not harvesting, recipient_priority='service_urgency',
                             minimum_load_fraction=.25)]
        assert gui.antimatter_transport_window is None
    finally:
        if gui.antimatter_transport_window is not None:
            gui.antimatter_transport_window.close()
        manager.clear_and_reset()


def test_service_urgency_prioritizes_stalled_construction_over_nearly_full_constructor():
    from antimatter_logistics import service_fuel_horizon
    from unit_components.constructor import Constructor
    game, actor, source, depot, tender, _ = scenario(amount=150)
    tender.antimatter_component.current_amount = 150
    depot.antimatter_component.current_amount = 200
    builder_near = ship(game, 'Constructor', hull=HullSize.MEDIUM)
    builder_near.position = Position(1050, 0)
    builder_near.add_component(AntimatterStorage(builder_near, max_capacity=150))
    builder_near.antimatter_component.current_amount = 148
    builder_near.add_component(Constructor(builder_near))
    builder_near.constructor_component.current_construction_target = {'template_name': 'SCOUT'}
    shipyard_stalled = ship(game, 'Shipyard', hull=HullSize.SMALL)
    shipyard_stalled.position = Position(2500, 0)
    shipyard_stalled.add_component(AntimatterStorage(shipyard_stalled, max_capacity=80))
    shipyard_stalled.antimatter_component.current_amount = 0.5
    shipyard_stalled.add_component(Constructor(shipyard_stalled))
    shipyard_stalled.constructor_component.current_construction_target = {'template_name': 'PATROL_ESCORT'}
    assert service_fuel_horizon(shipyard_stalled) == 0.0
    assert service_fuel_horizon(builder_near) == pytest.approx(148.0)
    chosen = automatic_recipient(actor, source, game.galaxy, harvesting=True, priority='service_urgency')
    assert chosen is shipyard_stalled


def test_service_urgency_includes_strikecraft_bay_production_and_replenishment():
    from antimatter_logistics import service_fuel_horizon
    from unit_components.strikecraft import StrikecraftBayComponent, StrikecraftWingComponent
    game, actor, source, depot, tender, _ = scenario(amount=150)
    tender.antimatter_component.current_amount = 150
    carrier = ship(game, 'Carrier', hull=HullSize.LARGE)
    carrier.position = Position(2200, 0)
    carrier.add_component(AntimatterStorage(carrier, max_capacity=200))
    carrier.antimatter_component.current_amount = 4.0
    bay = StrikecraftBayComponent(carrier, max_slots=2)
    carrier.add_component(bay)
    bay.construction_slot_index = 0
    assert service_fuel_horizon(carrier) == pytest.approx(4.0)
    assert automatic_recipient(actor, source, game.galaxy, harvesting=True, priority='service_urgency') is carrier
    bay.construction_slot_index = None
    wing = ship(game, 'Wing', hull=HullSize.STRIKECRAFT_WING)
    wing.add_component(StrikecraftWingComponent(wing))
    wing.current_hit_points = 20
    bay.docked_units.append(wing)
    bay.replenishing_unit = wing
    carrier.antimatter_component.current_amount = 1.0
    assert service_fuel_horizon(carrier) == 0.0


def test_service_urgency_prioritizes_movement_stalled_ship_and_skips_trivial_escort_topoff():
    from antimatter_logistics import service_fuel_horizon
    from unit_orders.movement import MoveOrder
    game, actor, source, depot, tender, _ = scenario(amount=150)
    tender.antimatter_component.current_amount = 150
    depot.antimatter_component.current_amount = 200
    escort = ship(game, 'Escort', hull=HullSize.MEDIUM)
    escort.position = Position(1020, 0)
    escort.add_component(AntimatterStorage(escort, max_capacity=100))
    escort.antimatter_component.current_amount = 99.0
    assert automatic_recipient(actor, source, game.galaxy, harvesting=True, priority='service_urgency') is None
    assert automatic_recipient(actor, source, game.galaxy, harvesting=True, priority='nearest') is None
    stalled = ship(game, 'Colonizer', hull=HullSize.MEDIUM)
    stalled.position = Position(2000, 0)
    stalled.add_component(AntimatterStorage(stalled, max_capacity=150))
    stalled.antimatter_component.current_amount = 0.2
    stalled.add_component(Engines(stalled, speed=175))
    stalled.commander_component.add_order(MoveOrder(stalled, {
        'destination_system_name': 'Sol',
        'destination_hex_coord': (0, 0),
        'destination_position': Position(3500, 0),
    }))
    assert service_fuel_horizon(stalled) == 0.0
    assert automatic_recipient(actor, source, game.galaxy, harvesting=True, priority='service_urgency') is stalled
