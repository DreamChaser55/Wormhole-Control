from unit_orders.base import OrderTargetField
import logging
from game_logging import format_unit_for_log
import typing
from typing import Dict, Optional, Any, TYPE_CHECKING

from geometry import distance, hex_distance
from pathfinding import find_intersystem_path
from .base import Order, OrderStatus, OrderType
from .movement import MoveOrder

if TYPE_CHECKING:
    from galaxy import Galaxy
    from domain.units import Unit

logger = logging.getLogger(__name__)


class MineOrder(Order):
    target_fields = (OrderTargetField('target_id', 'celestial', public=True),)

    def __init__(self, unit: 'Unit', parameters: Dict[str, Any] = None, parent_order: Optional[Order] = None):
        super().__init__(unit, OrderType.MINE, parameters, parent_order)

    def _release_target(self):
        commander = self.unit.commander_component
        if (self.status == OrderStatus.IN_PROGRESS and self.unit.mining_component
                and (commander is None or commander.is_order_on_active_front_chain(self))):
            self.unit.mining_component.clear_target()

    def cancel(self):
        self._release_target()
        super().cancel()

    def fail(self, reason="execution_failed"):
        self._release_target()
        super().fail(reason)

    def execute(self, galaxy_ref: 'Galaxy') -> None:
        super().execute(galaxy_ref)

        target_id = self.parameters.get("target_id")
        if target_id is None:
            self.fail("invalid_parameters")
            logger.debug("MINE order failed: no target_id.")
            return

        target = galaxy_ref.get_celestial_body_by_id(target_id)
        if not target:
            self.fail("target_unavailable")
            logger.debug(f"MINE order failed: Celestial body with ID {target_id} not found.")
            return

        if not getattr(self.unit, 'mining_component', None):
            self.fail("execution_failed")
            logger.debug(f"MINE order failed: Unit {format_unit_for_log(self.unit)} has no MiningComponent.")
            return

        at_location = (self.unit.in_system == target.in_system and self.unit.in_hex == target.in_hex)
        in_range = at_location and (distance(self.unit.position, target.position) <= self.unit.mining_component.mining_range)

        if not in_range:
            if not self.has_active_sub_orders():
                # Mining range is measured from the center; celestial movement
                # takes a surface standoff and must never aim at a solid center.
                radius = getattr(target, 'collision_radius', getattr(target, 'radius', 0.0))
                move_order = MoveOrder.for_celestial_approach(
                    self.unit, target, max(50.0, self.unit.mining_component.mining_range - radius - 5.0),
                    parent_order=self,
                )
                self.add_sub_order(move_order)

                mine_sub_order = MineOrder(self.unit, self.parameters, parent_order=self)
                self.add_sub_order(mine_sub_order)
            return

        self.unit.mining_component.set_target(target)
        logger.debug(f"MINE order: {format_unit_for_log(self.unit)} started mining {target.name}.")

    def check_completion_conditions(self) -> None:
        if self.status != OrderStatus.IN_PROGRESS:
            return
        if self.unit.mining_component:
            if self.unit.mining_component.get_cargo_fullness() >= 1.0:
                self.status = OrderStatus.COMPLETED
                self.unit.mining_component.clear_target()
                if not isinstance(self.parent_order, MineOrder):
                    logger.debug(f"MINE order completed: Cargo full for {format_unit_for_log(self.unit)}.")


class UnloadResourcesOrder(Order):
    target_fields = (OrderTargetField('target_unit_id', 'unit', public=True),)

    def __init__(self, unit: 'Unit', parameters: Dict[str, Any] = None, parent_order: Optional[Order] = None):
        super().__init__(unit, OrderType.UNLOAD_RESOURCES, parameters, parent_order)

    def execute(self, galaxy_ref: 'Galaxy') -> None:
        super().execute(galaxy_ref)

        target_unit_id = self.parameters.get("target_unit_id")
        target_unit = galaxy_ref.get_unit_by_id(target_unit_id)

        from dismantling import offline
        if offline(self.unit) or offline(target_unit):
            self.fail('dismantling_conflict')
            return

        if not target_unit:
            self.fail("target_unavailable")
            logger.debug(f"UNLOAD_RESOURCES order failed: Target unit {target_unit_id} not found.")
            return

        if not getattr(self.unit, 'mining_component', None):
            self.fail("execution_failed")
            logger.debug(f"UNLOAD_RESOURCES order failed: Unit {format_unit_for_log(self.unit)} has no MiningComponent.")
            return

        is_metal_refinery = bool(getattr(target_unit, 'metal_refinery_component', None))
        is_crystal_refinery = bool(getattr(target_unit, 'crystal_refinery_component', None))

        if not (is_metal_refinery or is_crystal_refinery):
            self.fail("target_unavailable")
            logger.debug(f"UNLOAD_RESOURCES order failed: Target {format_unit_for_log(target_unit)} has no refinery components.")
            return

        # Determine unload range from either component
        unload_range = 300.0
        if is_metal_refinery:
            unload_range = target_unit.metal_refinery_component.unload_range
        elif is_crystal_refinery:
            unload_range = target_unit.crystal_refinery_component.unload_range

        at_location = (self.unit.in_system == target_unit.in_system and self.unit.in_hex == target_unit.in_hex)
        in_range = at_location and (distance(self.unit.position, target_unit.position) <= unload_range)

        if not in_range:
            if not self.has_active_sub_orders():
                move_order = MoveOrder.for_unit_approach(
                    self.unit,
                    target_unit,
                    unload_range - 5.0,
                    parent_order=self,
                )
                self.add_sub_order(move_order)

                unload_sub_order = UnloadResourcesOrder(self.unit, self.parameters, parent_order=self)
                self.add_sub_order(unload_sub_order)
            return

        # We are in range, execute unload
        metal_amount, crystal_amount = self.unit.mining_component.unload_to_refinery(
            unload_metal=is_metal_refinery,
            unload_crystal=is_crystal_refinery
        )

        if is_metal_refinery and metal_amount > 0:
            target_unit.metal_refinery_component.accept_resources(metal_amount)

        if is_crystal_refinery and crystal_amount > 0:
            target_unit.crystal_refinery_component.accept_resources(crystal_amount)

        self.status = OrderStatus.COMPLETED
        logger.debug(f"UNLOAD_RESOURCES order completed: {format_unit_for_log(self.unit)} unloaded resources to {format_unit_for_log(target_unit)}.")

    def check_completion_conditions(self) -> None:
        if self.status != OrderStatus.IN_PROGRESS:
            return
        # Execution is immediate once in range, so handled above.
        if not self.sub_orders:
            self.status = OrderStatus.COMPLETED


class ContinuousMineOrder(Order):
    target_fields = (OrderTargetField('target_unit_id', 'unit', public=True), OrderTargetField('target_id', 'celestial', public=True),)

    def __init__(self, unit: 'Unit', parameters: Dict[str, Any] = None, parent_order: Optional[Order] = None):
        super().__init__(unit, OrderType.CONTINUOUS_MINE, parameters, parent_order)
        self._reported_refinery_wait = False

    def _required_refinery_types(self, galaxy) -> list[str]:
        from domain.celestials import MetalAsteroid, Comet
        mining = self.unit.mining_component
        target = galaxy.get_celestial_body_by_id(self.parameters.get('target_id')) if galaxy else None
        required = []
        if (mining and mining.raw_metal_cargo > 0) or isinstance(target, MetalAsteroid):
            required.append('metal')
        if (mining and mining.raw_crystal_cargo > 0) or isinstance(target, Comet):
            required.append('crystal')
        return required

    def _enter_refinery_wait(self, galaxy_ref: 'Galaxy') -> None:
        if self._reported_refinery_wait:
            return
        self._reported_refinery_wait = True
        required = self._required_refinery_types(galaxy_ref)
        needed = '/'.join(required) if required else 'compatible'
        logger.debug(
            "[%s] ContinuousMineOrder waiting: cargo full, no compatible reachable %s refinery found.",
            format_unit_for_log(self.unit),
            needed,
        )
        from turn_briefing import unit_event
        unit_event(
            self.unit,
            'problem',
            f"Mining cargo full; waiting for reachable {needed} refinery",
            private=True,
            once=True,
        )

    def progress_view(self, galaxy, known_unit_ids=None):
        """Describe the real cycle and refinery choice without starting any work."""
        mining = self.unit.mining_component
        if mining is None:
            return {'phase': 'blocked', 'waiting_reason': 'capability_unavailable'}
        target = galaxy.get_celestial_body_by_id(self.parameters.get('target_id'))
        child = self.sub_orders[0] if self.sub_orders else None
        delivering = child is not None and child.order_type == OrderType.UNLOAD_RESOURCES
        refinery = (galaxy.get_unit_by_id(child.parameters.get('target_unit_id')) if delivering
                    else self._find_closest_refinery(galaxy))
        if refinery is not None and known_unit_ids is not None and refinery.id not in known_unit_ids:
            refinery = None
        phase = self.status.name.lower()
        waiting_reason = None
        if self.status in {OrderStatus.PENDING, OrderStatus.IN_PROGRESS}:
            if delivering:
                component = (getattr(refinery, 'metal_refinery_component', None)
                             or getattr(refinery, 'crystal_refinery_component', None))
                in_range = (refinery is not None and component is not None and self.unit.in_system == refinery.in_system
                            and self.unit.in_hex == refinery.in_hex
                            and distance(self.unit.position, refinery.position) <= component.unload_range)
                phase = 'unloading' if in_range else 'delivering'
            elif mining.get_cargo_fullness() >= 1.0 and not self.sub_orders:
                phase = 'waiting_for_refinery'
                waiting_reason = 'no_compatible_refinery'
            else:
                in_range = (target is not None and self.unit.in_system == target.in_system
                            and self.unit.in_hex == target.in_hex
                            and distance(self.unit.position, target.position) <= mining.mining_range)
                phase = 'mining' if in_range else 'approaching_mine'
        required = self._required_refinery_types(galaxy)
        result = {'phase': phase, 'raw_metal': mining.raw_metal_cargo,
                  'raw_crystal': mining.raw_crystal_cargo, 'cargo_capacity': mining.max_cargo,
                  'required_refinery_types': required,
                  'refinery_id': refinery.id if refinery else None,
                  'refinery_available': refinery is not None, 'refinery_selected': delivering}
        if waiting_reason is not None:
            result['waiting_reason'] = waiting_reason
        return result

    def get_state_data(self):
        return dict(super().get_state_data(), **self.progress_view(self.unit.game.galaxy))

    def execute(self, galaxy_ref: 'Galaxy') -> None:
        super().execute(galaxy_ref)

        target_id = self.parameters.get("target_id")
        if target_id is None:
            self.fail("invalid_parameters")
            logger.debug(f"[{format_unit_for_log(self.unit)}] CONTINUOUS_MINE order failed: no target_id.")
            return

        target = galaxy_ref.get_celestial_body_by_id(target_id)
        if not target:
            self.fail("target_unavailable")
            logger.debug(f"[{format_unit_for_log(self.unit)}] CONTINUOUS_MINE order failed: Celestial body with ID {target_id} not found.")
            return

        if not getattr(self.unit, 'mining_component', None):
            self.fail("execution_failed")
            logger.debug(f"[{format_unit_for_log(self.unit)}] CONTINUOUS_MINE order failed: Unit has no MiningComponent.")
            return

        mining_comp = self.unit.mining_component
        if mining_comp.get_cargo_fullness() >= 1.0:
            refinery = self._find_closest_refinery(galaxy_ref)
            if not refinery:
                self._enter_refinery_wait(galaxy_ref)
                return
            self._reported_refinery_wait = False
            self._spawn_unload_order(refinery.id)
        else:
            self._reported_refinery_wait = False
            self._spawn_mine_order(target_id)

    def _spawn_mine_order(self, target_id: str) -> None:
        mine_params = {"target_id": target_id}
        self.add_sub_order(MineOrder(self.unit, mine_params, parent_order=self))

    def _spawn_unload_order(self, refinery_id: typing.Union[str, int]) -> None:
        unload_params = {"target_unit_id": refinery_id}
        self.add_sub_order(UnloadResourcesOrder(self.unit, unload_params, parent_order=self))

    def _find_closest_refinery(self, galaxy_ref: 'Galaxy') -> Optional['Unit']:
        mining_comp = self.unit.mining_component
        if not mining_comp:
            return None

        has_metal = mining_comp.raw_metal_cargo > 0
        has_crystal = mining_comp.raw_crystal_cargo > 0

        target = galaxy_ref.get_celestial_body_by_id(self.parameters.get("target_id"))
        from domain.celestials import MetalAsteroid, Comet
        if not has_metal and not has_crystal and target:
            if isinstance(target, MetalAsteroid):
                has_metal = True
            elif isinstance(target, Comet):
                has_crystal = True

        friendly_refineries = []
        for system in galaxy_ref.systems.values():
            for hex_obj in system.hexes.values():
                for u in hex_obj.units:
                    if u.owner == self.unit.owner:
                        is_metal_ref = getattr(u, 'metal_refinery_component', None) is not None
                        is_crystal_ref = getattr(u, 'crystal_refinery_component', None) is not None
                        if (has_metal and is_metal_ref) or (has_crystal and is_crystal_ref):
                            from unit_targeting import utility_approach_blocker
                            if utility_approach_blocker(self.unit, u, galaxy_ref, 'unload_resources') is None:
                                friendly_refineries.append(u)

        if not friendly_refineries:
            return None

        def get_dist_to_refinery(refinery):
            if self.unit.in_system == refinery.in_system:
                if self.unit.in_hex == refinery.in_hex:
                    return distance(self.unit.position, refinery.position)
                else:
                    return hex_distance(self.unit.in_hex, refinery.in_hex) * 10000.0
            else:
                path = find_intersystem_path(galaxy_ref.system_graph, self.unit.in_system, refinery.in_system,
                                             self.unit.hull_size, preview=True)
                if path is None:
                    return float('inf')
                return (len(path) - 1) * 1000000.0 + hex_distance(self.unit.in_hex, refinery.in_hex) * 10000.0

        nearest_refinery = None
        min_dist = float('inf')
        for r in friendly_refineries:
            dist = get_dist_to_refinery(r)
            if dist < min_dist:
                min_dist = dist
                nearest_refinery = r

        return nearest_refinery

    def check_completion_conditions(self) -> None:
        if self.status != OrderStatus.IN_PROGRESS:
            return

        if not self.sub_orders:
            galaxy_ref = self.unit.game.galaxy
            target_id = self.parameters.get("target_id")
            
            mining_comp = self.unit.mining_component
            if not mining_comp:
                self.status = OrderStatus.FAILED
                return

            if mining_comp.get_cargo_fullness() >= 1.0:
                refinery = self._find_closest_refinery(galaxy_ref)
                if not refinery:
                    self._enter_refinery_wait(galaxy_ref)
                    return
                self._reported_refinery_wait = False
                self._spawn_unload_order(refinery.id)
                logger.debug(f"[{format_unit_for_log(self.unit)}] ContinuousMineOrder: cargo full. Heading to refinery {format_unit_for_log(refinery)}.")
            else:
                self._reported_refinery_wait = False
                self._spawn_mine_order(target_id)
                logger.debug(f"[{format_unit_for_log(self.unit)}] ContinuousMineOrder: cargo has space. Heading back to mine target {target_id}.")
