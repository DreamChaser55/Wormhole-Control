"""Storage-based pickups, deliveries and repeating depot transport."""

from .base import Order, OrderStatus, OrderType, OrderTargetField
from .movement import MoveOrder
from constants import ANTIMATTER_TRANSFER_RANGE
from antimatter_logistics import (
    automatic_recipient,
    continuous_source_blocker,
    exchange_blocker,
    exchange,
    in_transfer_range,
    estimate_approach,
    buffered_fuel,
    equipment_upkeep,
    nearby_recipients,
    service_fuel_horizon,
    storage_ready,
)


class TransferAntimatterOrder(Order):
    update_on_start = False
    target_fields = (OrderTargetField("target_unit_id", "unit", public=True),)
    TYPE = "TRANSFER_ANTIMATTER"
    TAKE = False

    def __init__(self, unit, parameters=None, parent_order=None):
        super().__init__(unit, OrderType[self.TYPE], parameters, parent_order)
        self.transferred_amount = 0.0
        self.transfer_limit = None

    def get_persistence_state(self):
        return dict(super().get_persistence_state(), transferred_amount=self.transferred_amount)

    def restore_persistence_state(self, state):
        super().restore_persistence_state(state)
        from state_codec import number
        self.transferred_amount = float(number(state.get("transferred_amount", 0.0), "transferred_amount", 0))

    def get_state_data(self):
        data = super().get_state_data()
        target = self.unit.game.galaxy.get_unit_by_id(
            self.parameters.get("target_unit_id")
        )
        data.update(
            target_unit_id=self.parameters.get("target_unit_id"),
            target_name=target.name if target else None,
            lookup_attempted=True,
            lookup_success=target is not None,
            amount=self.parameters.get("amount"),
            transferred_amount=round(self.transferred_amount, 2),
        )
        return data

    def _target(self, galaxy):
        return galaxy.get_unit_by_id(self.parameters.get("target_unit_id"))

    def _reserve(self):
        return float(self.parameters.get("reserve", 0.0))

    def _effective_reserve(self, galaxy):
        """Retain source-approach fuel when donating immediately before a queued continuous route."""
        reserve = self._reserve()
        if self.TAKE or galaxy is None:
            return reserve
        commander = getattr(self.unit, "commander_component", None)
        queue = getattr(commander, "orders_queue", None)
        if not queue:
            return reserve
        following = queue[0]
        if following.order_type not in (OrderType.CONTINUOUS_RESUPPLY, OrderType.CONTINUOUS_ANTIMATTER_TRANSPORT):
            return reserve
        from antimatter_logistics import source_range
        source = following.source(galaxy)
        if source is None:
            return reserve
        harvesting = following.order_type == OrderType.CONTINUOUS_RESUPPLY
        estimate = estimate_approach(self.unit, galaxy, source, approach_range=source_range(self.unit, harvesting))
        if estimate is not None and estimate.fuel > reserve:
            return estimate.fuel
        return reserve

    def _remaining_cap(self):
        cap = self.parameters.get("amount")
        if cap is None:
            return None
        return max(0.0, float(cap) - self.transferred_amount)

    def _pair(self, target):
        return (target, self.unit) if self.TAKE else (self.unit, target)

    def _spawn_approach(self, target):
        return MoveOrder.for_unit_approach(
            self.unit,
            target,
            ANTIMATTER_TRANSFER_RANGE - 5,
            parent_order=self,
        )

    def refresh_approach(self, galaxy_ref):
        """Rebind stale unit-approach waypoints before movement if the target moved."""
        if self.status != OrderStatus.IN_PROGRESS:
            return
        target = self._target(galaxy_ref)
        if exchange_blocker(self.unit, target, galaxy_ref) is not None:
            return
        if in_transfer_range(self.unit, target):
            if self.sub_orders:
                for child in list(self.sub_orders):
                    child.cancel()
                self.sub_orders.clear()
            return
        if not self.sub_orders:
            move = self._spawn_approach(target)
            self.add_sub_order(move)
            move.execute(galaxy_ref)
            if move.status == OrderStatus.IN_PROGRESS:
                move.update(galaxy_ref)
            return
        child = self.sub_orders[0]
        if child.order_type not in (OrderType.MOVE, OrderType.REACH_WAYPOINT):
            return
        dest_system = child.parameters.get("destination_system_name")
        dest_hex = child.parameters.get("destination_hex_coord")
        dest_pos = child.parameters.get("destination_position")
        local = self.unit.in_system == target.in_system and self.unit.in_hex == target.in_hex
        changed_sector = dest_system != target.in_system or dest_hex != target.in_hex
        moved_out_of_bubble = False
        if local and dest_pos is not None:
            from geometry import distance
            moved_out_of_bubble = distance(dest_pos, target.position) > ANTIMATTER_TRANSFER_RANGE - 1.0
        if changed_sector or moved_out_of_bubble:
            for sub in list(self.sub_orders):
                sub.cancel()
            self.sub_orders.clear()
            move = self._spawn_approach(target)
            self.add_sub_order(move)
            move.execute(galaxy_ref)
            if move.status == OrderStatus.IN_PROGRESS:
                move.update(galaxy_ref)

    def _prepare(self, galaxy):
        target = self._target(galaxy)
        blocker = exchange_blocker(self.unit, target, galaxy)
        if blocker:
            self.fail(blocker)
            return None
        remaining = self._remaining_cap()
        if remaining is not None and remaining <= 1e-9:
            self.transfer_limit = "requested_amount"
            self.status = OrderStatus.COMPLETED
            return None
        donor, receiver = self._pair(target)
        reserve = self._effective_reserve(galaxy)
        if receiver.antimatter_component.current_amount >= receiver.antimatter_component.max_capacity:
            self.transfer_limit = "recipient_full"
        elif donor.antimatter_component.current_amount <= reserve + 1e-9:
            self.transfer_limit = "return_reserve" if reserve > 0 else "donor_empty"
        if self.transfer_limit:
            self.status = OrderStatus.COMPLETED
            return None
        if not in_transfer_range(self.unit, target):
            if not self.sub_orders:
                self.add_sub_order(self._spawn_approach(target))
            return None
        return target

    def execute(self, galaxy_ref):
        super().execute(galaxy_ref)
        self._prepare(galaxy_ref)

    def update(self, galaxy_ref):
        if self.status != OrderStatus.IN_PROGRESS:
            return
        # Recheck endpoints even during an approach.
        blocker = exchange_blocker(self.unit, self._target(galaxy_ref), galaxy_ref)
        if blocker:
            for child in self.sub_orders:
                child.cancel()
            self.sub_orders.clear()
            self.fail(blocker)
            return
        self.refresh_approach(galaxy_ref)
        super().update(galaxy_ref)
        if self.status != OrderStatus.IN_PROGRESS or self.sub_orders:
            return
        target = self._prepare(galaxy_ref)
        if target is not None:
            from constants import ANTIMATTER_TRANSFER_RATE
            remaining = self._remaining_cap()
            limit = ANTIMATTER_TRANSFER_RATE if remaining is None else min(ANTIMATTER_TRANSFER_RATE, remaining)
            moved = exchange(*self._pair(target), self._effective_reserve(galaxy_ref), limit=limit)
            self.transferred_amount += moved
            self._prepare(galaxy_ref)


class TakeAntimatterOrder(TransferAntimatterOrder):
    TYPE = "TAKE_ANTIMATTER"
    TAKE = True



class ResupplyNearbyOrder(Order):
    """Distribute fuel to owned and allied units in transfer range each owner turn."""
    update_on_start = False

    def __init__(self, unit, parameters=None, parent_order=None):
        super().__init__(unit, OrderType.RESUPPLY_NEARBY, parameters, parent_order)

    def update(self, galaxy_ref):
        if self.status != OrderStatus.IN_PROGRESS:
            return
        if self.unit.antimatter_component is None:
            self.fail('capability_unavailable')
            return
        recipients = nearby_recipients(self.unit, galaxy_ref)
        for index, recipient in enumerate(recipients):
            share = self.unit.antimatter_component.current_amount / (len(recipients) - index)
            exchange(self.unit, recipient, limit=share)

    def progress_view(self, galaxy):
        recipients = nearby_recipients(self.unit, galaxy)
        if not storage_ready(self.unit) or self.unit.is_disabled:
            phase = 'paused'
        elif self.unit.antimatter_component.current_amount <= 0:
            phase = 'waiting_for_antimatter'
        else:
            phase = 'resupplying' if recipients else 'waiting_for_demand'
        return {'phase': phase, 'recipient_ids': [unit.id for unit in recipients]}

    def get_state_data(self):
        data = super().get_state_data()
        data.update(self.progress_view(self.unit.in_galaxy))
        return data


class ContinuousFuelDeliveryOrder(Order):
    """Continuous loading/delivery with a configured or automatically chosen recipient.

    Harvesters specialize the source and reserve rules, sharing the delivery lifecycle.
    """
    update_on_start = False
    HARVESTING = False
    TYPE = OrderType.CONTINUOUS_ANTIMATTER_TRANSPORT
    SOURCE_FIELD = "source_unit_id"
    target_fields = (
        OrderTargetField("target_unit_id", "unit", public=True),
        OrderTargetField("source_unit_id", "unit", public=True),
    )

    def __init__(self, unit, parameters=None, parent_order=None):
        super().__init__(unit, self.TYPE, parameters, parent_order)
        self.parameters.setdefault('recipient_priority', 'nearest')
        self.parameters.setdefault('minimum_load_fraction', 1.0)
        from antimatter_logistics import validate_delivery_preferences
        validate_delivery_preferences(self.recipient_priority, self.minimum_load_fraction)
        self.phase = self.loading_phase
        self.waiting_reason = None
        from constants import ANTIMATTER_HARVESTER_RETURN_THRESHOLD
        self.return_reserve = float(ANTIMATTER_HARVESTER_RETURN_THRESHOLD) if self.HARVESTING else 0.0
        self.active_destination_unit_id = None

    @property
    def loading_phase(self):
        return "harvesting" if self.HARVESTING else "loading"

    @property
    def automatic(self):
        return self.parameters.get("target_unit_id") is None

    @property
    def recipient_priority(self):
        return self.parameters['recipient_priority']

    @property
    def minimum_load_fraction(self):
        return self.parameters['minimum_load_fraction']

    @property
    def public_waiting_reason(self):
        if self.public_phase == 'returning_to_source':
            return None
        if self.HARVESTING and self.waiting_reason == 'insufficient_load':
            return 'building_delivery_reserve'
        return self.waiting_reason

    @property
    def public_phase(self):
        return 'returning_to_source' if self.phase == self.loading_phase and self.sub_orders else self.phase

    @property
    def public_return_reason(self):
        return self.waiting_reason if self.public_phase == 'returning_to_source' else None

    def source(self, galaxy):
        lookup = (galaxy.get_celestial_body_by_id if self.HARVESTING
                  else galaxy.get_unit_by_id)
        return lookup(self.parameters.get(self.SOURCE_FIELD))

    def get_persistence_state(self):
        return dict(super().get_persistence_state(), phase=self.phase,
                    waiting_reason=self.waiting_reason, return_reserve=self.return_reserve,
                    active_destination_unit_id=self.active_destination_unit_id)

    def restore_persistence_state(self, state):
        super().restore_persistence_state(state)
        from state_codec import number

        if (state["phase"] not in (self.loading_phase, "delivering") or
                state["waiting_reason"] not in (None, "source_empty", "destination_full",
                                               "insufficient_load", "no_destination")):
            raise ValueError("Invalid continuous fuel phase")
        number(state["return_reserve"], "return_reserve", 0)
        number(self.parameters.get(self.SOURCE_FIELD), self.SOURCE_FIELD, 0, integer=True)
        for value in (self.parameters.get("target_unit_id"), state["active_destination_unit_id"]):
            if value is not None:
                number(value, "destination_unit_id", 0, integer=True)
        if (not self.automatic and state["active_destination_unit_id"] not in
                (None, self.parameters["target_unit_id"])):
            raise ValueError("Manual route has a different active destination")
        self.phase = state["phase"]
        self.waiting_reason = state["waiting_reason"]
        self.return_reserve = state["return_reserve"]
        self.active_destination_unit_id = state["active_destination_unit_id"]

    def get_state_data(self):
        data = super().get_state_data()
        galaxy = self.unit.game.galaxy
        source = self.source(galaxy)
        destination = galaxy.get_unit_by_id(self.parameters.get("target_unit_id"))
        active = galaxy.get_unit_by_id(self.active_destination_unit_id)
        data.update(phase=self.public_phase, waiting_reason=self.public_waiting_reason,
                    return_reason=self.public_return_reason,
                    recipient_priority=self.recipient_priority, minimum_load_fraction=self.minimum_load_fraction,
                    return_reserve=self.return_reserve,
                    destination_mode="automatic" if self.automatic else "manual",
                    source_id=self.parameters.get(self.SOURCE_FIELD),
                    source_name=source.name if source else None,
                    target_unit_id=self.parameters.get("target_unit_id"),
                    target_name=destination.name if destination else None,
                    active_destination_unit_id=self.active_destination_unit_id,
                    active_destination_name=active.name if active else None)
        return data

    def _clear_approach(self):
        for child in self.sub_orders:
            child.cancel()
        self.sub_orders.clear()

    def _clear_destination(self):
        self._clear_approach()
        self.active_destination_unit_id = None

    def _endpoints(self, galaxy):
        source = self.source(galaxy)
        destination = galaxy.get_unit_by_id(self.parameters.get("target_unit_id"))
        blocker = ("invalid_parameters" if self.parameters.get(self.SOURCE_FIELD) is None
                   else continuous_source_blocker(self.unit, source, galaxy, harvesting=self.HARVESTING))
        if not blocker and not self.automatic:
            blocker = exchange_blocker(self.unit, destination, galaxy)
            if source is destination:
                blocker = "invalid_parameters"
        if blocker:
            self._clear_approach()
            self.fail(blocker)
            return None
        return source, destination

    def _budget(self, source, destination, galaxy, *, from_source=False):
        from antimatter_logistics import delivery_budget
        return delivery_budget(self.unit, source, destination, galaxy,
                               harvesting=self.HARVESTING, from_source=from_source)

    def _can_deliver(self, source, destination, galaxy):
        if (destination is source or exchange_blocker(self.unit, destination, galaxy)
                or destination.antimatter_component.current_amount >= destination.antimatter_component.max_capacity):
            return False
        budget = self._budget(source, destination, galaxy)
        return budget is not None and self.unit.antimatter_component.current_amount > budget

    def _approach_interrupted(self):
        order: Order = self
        while order.sub_orders:
            order = order.sub_orders[0]
            if order.status in (OrderStatus.FAILED, OrderStatus.CANCELLED):
                return True
        return False

    def _covered_recipients(self, galaxy, *, retained_id=None):
        """Find owned recipients with a viable delivery from another supplier."""
        covered = set()
        for system in galaxy.systems.values():
            for supplier, _ in system.get_all_units():
                if supplier is self.unit or supplier.owner is not self.unit.owner:
                    continue
                commander = supplier.commander_component
                order = commander.current_order if commander else None
                if (not isinstance(order, ContinuousFuelDeliveryOrder)
                        or order.status != OrderStatus.IN_PROGRESS or order.phase != "delivering"):
                    continue
                recipient_id = (order.active_destination_unit_id if order.automatic
                                else order.parameters["target_unit_id"])
                if recipient_id is None or recipient_id in covered:
                    continue
                # Break ties between existing automatic legs. Manual legs always take precedence.
                if recipient_id == retained_id and order.automatic and supplier.id > self.unit.id:
                    continue
                if order._approach_interrupted():
                    continue
                recipient = galaxy.get_unit_by_id(recipient_id)
                if recipient is None or recipient.owner is not self.unit.owner:
                    continue
                source = order.source(galaxy)
                if (continuous_source_blocker(supplier, source, galaxy, harvesting=order.HARVESTING) is None
                        and order._can_deliver(source, recipient, galaxy)):
                    covered.add(recipient_id)
        return covered

    def _approach(self, target, galaxy, *, source=False):
        from antimatter_logistics import at_source, source_range
        harvesting = source and self.HARVESTING
        arrived = (at_source(self.unit, target, True) if harvesting
                   else in_transfer_range(self.unit, target))
        if arrived:
            self._clear_approach()
            return True
        radius = source_range(self.unit, harvesting)
        estimate = estimate_approach(self.unit, galaxy, target, approach_range=radius)
        required = estimate.fuel if (estimate is not None and source) else (buffered_fuel(estimate.fuel) if estimate is not None else 0.0)
        if estimate is None:
            self.fail("path_unavailable")
        elif self.unit.antimatter_component.current_amount < required:
            self.fail("insufficient_resources")
        elif not self.sub_orders:
            factory = MoveOrder.for_celestial_approach if harvesting else MoveOrder.for_unit_approach
            # Celestial approaches express standoff from the surface; harvesting
            # range, like the estimator, is measured from the body's center.
            standoff = radius - 5 - (target.collision_radius if harvesting else 0)
            move = factory(self.unit, target, standoff, parent_order=self)
            move.parameters["logistics_anchor"] = self._anchor(target)
            self.add_sub_order(move)
        return False

    @staticmethod
    def _anchor(target):
        return [target.in_system, list(target.in_hex), [target.position.x, target.position.y]]

    def _advance_approach(self, target, galaxy):
        if not self.sub_orders:
            return True
        child = self.sub_orders[0]
        anchor = self._anchor(target)
        previous = child.parameters.get("logistics_anchor")
        local = self.unit.in_system == target.in_system and self.unit.in_hex == target.in_hex
        # Preserve egress/jump/recharge progress when only a remote endpoint's
        # coordinates change. Rebind local pursuit immediately, so a moving
        # endpoint cannot repeatedly replace a pending child before it starts.
        if previous != anchor and (previous is None or previous[:2] != anchor[:2]
                                   or local or child.status == OrderStatus.PENDING):
            self._clear_approach()
            self._approach(target, galaxy, source=self.phase == self.loading_phase)
            if not self.sub_orders:
                return self.status == OrderStatus.IN_PROGRESS
            child = self.sub_orders[0]
        if child.status == OrderStatus.PENDING:
            child.execute(galaxy)
        if child.status == OrderStatus.IN_PROGRESS:
            child.update(galaxy)
        if child.status == OrderStatus.COMPLETED:
            self.sub_orders.popleft()
            return True
        if child.status == OrderStatus.FAILED:
            if self.automatic and self.phase == "delivering":
                failed_id = self.active_destination_unit_id
                self._clear_destination()
                source = self.source(galaxy)
                excluded = self._covered_recipients(galaxy)
                excluded.add(failed_id)
                replacement = self._select_recipient(source, galaxy, excluded=excluded)
                if replacement is None:
                    self._return_to_source(source, galaxy, "no_destination")
                else:
                    self.active_destination_unit_id = replacement.id
                    self._approach(replacement, galaxy)
            else:
                reason = child.failure_reason or "suborder_failed"
                self._clear_approach()
                self.fail(reason)
        elif child.status == OrderStatus.CANCELLED:
            self.cancel()
        return False

    def execute(self, galaxy_ref):
        super().execute(galaxy_ref)
        pair = self._endpoints(galaxy_ref)
        if not pair:
            return
        source, destination = pair
        if destination is not None:
            budget = self._budget(source, destination, galaxy_ref, from_source=True)
            if budget is None:
                self.fail("path_unavailable")
                return
            if budget >= self.unit.antimatter_component.max_capacity:
                self.fail("insufficient_capacity")
                return
        self._approach(source, galaxy_ref, source=True)

    def _return_to_source(self, source, galaxy, reason=None):
        self._clear_destination()
        self.phase = self.loading_phase
        self.waiting_reason = reason
        self._approach(source, galaxy, source=True)

    def _select_recipient(self, source, galaxy, *, excluded, available_fuel=None):
        return automatic_recipient(self.unit, source, galaxy, harvesting=self.HARVESTING,
                                   excluded=excluded, available_fuel=available_fuel, priority=self.recipient_priority)

    def _automatic_delivery_destination(self, source, galaxy):
        destination = galaxy.get_unit_by_id(self.active_destination_unit_id)
        viable = (destination is not None and destination.owner is self.unit.owner
                  and self._can_deliver(source, destination, galaxy))
        retained_id = destination.id if viable and not self._approach_interrupted() else None
        covered = self._covered_recipients(galaxy, retained_id=retained_id)
        keep = viable and destination.id not in covered
        if keep and self.recipient_priority != 'service_urgency':
            return destination

        preferred = self._select_recipient(source, galaxy, excluded=covered)
        if keep and (preferred is None or service_fuel_horizon(preferred) >= service_fuel_horizon(destination)):
            return destination
        self._clear_destination()
        return preferred

    def update(self, galaxy_ref):
        if self.status != OrderStatus.IN_PROGRESS:
            return
        pair = self._endpoints(galaxy_ref)
        if not pair:
            return
        source, configured = pair
        tank = self.unit.antimatter_component
        destination = configured
        if self.phase == "delivering":
            if self.automatic:
                destination = self._automatic_delivery_destination(source, galaxy_ref)
                if destination is None:
                    self._return_to_source(source, galaxy_ref, "no_destination")
                    return
            self.active_destination_unit_id = destination.id
            if (self.HARVESTING and not self.automatic
                    and destination.antimatter_component.current_amount >= destination.antimatter_component.max_capacity):
                self._return_to_source(source, galaxy_ref, "destination_full")
                return
        target = source if self.phase == self.loading_phase else destination
        if not self._advance_approach(target, galaxy_ref):
            return
        self.waiting_reason = None
        if self.phase == self.loading_phase:
            if not self._approach(source, galaxy_ref, source=True):
                return
            if not self.HARVESTING:
                exchange(source, self.unit)
            ready = (tank.current_amount >= tank.max_capacity * self.minimum_load_fraction or
                     not self.HARVESTING and source.antimatter_component.current_amount <= 0)
            if self.automatic:
                covered = self._covered_recipients(galaxy_ref)
                destination = self._select_recipient(source, galaxy_ref, excluded=covered)
                self.active_destination_unit_id = destination.id if destination is not None else None
                if destination is None:
                    future = self._select_recipient(source, galaxy_ref, excluded=covered, available_fuel=tank.max_capacity)
                    self.waiting_reason = 'insufficient_load' if future is not None else 'no_destination'
                    return
            budget = self._budget(source, destination, galaxy_ref)
            if budget is None:
                self.fail("path_unavailable")
            elif budget >= tank.max_capacity:
                self.fail("insufficient_capacity")
            elif destination.antimatter_component.current_amount >= destination.antimatter_component.max_capacity:
                self.waiting_reason = "destination_full"
            elif tank.current_amount <= budget:
                self.waiting_reason = "insufficient_load"
            elif ready:
                self.phase = "delivering"
                self.active_destination_unit_id = destination.id
                self._approach(destination, galaxy_ref)
        else:
            if not self._approach(destination, galaxy_ref):
                return
            if self.HARVESTING:
                from constants import ANTIMATTER_HARVESTER_RETURN_THRESHOLD
                self.return_reserve = ANTIMATTER_HARVESTER_RETURN_THRESHOLD
            else:
                estimate = estimate_approach(self.unit, galaxy_ref, source)
                if estimate is None:
                    self.fail("path_unavailable")
                    return
                self.return_reserve = buffered_fuel(estimate.fuel) + equipment_upkeep(self.unit)
            exchange(self.unit, destination, self.return_reserve)
            if tank.current_amount <= self.return_reserve:
                self._return_to_source(source, galaxy_ref)
            elif destination.antimatter_component.current_amount >= destination.antimatter_component.max_capacity:
                if self.HARVESTING and not self.automatic:
                    self._return_to_source(source, galaxy_ref, "destination_full")
                elif self.automatic:
                    self._clear_destination()
                else:
                    self.waiting_reason = "destination_full"


class ContinuousAntimatterTransportOrder(ContinuousFuelDeliveryOrder):
    """Load at a unit depot and deliver with a calculated return reserve."""
