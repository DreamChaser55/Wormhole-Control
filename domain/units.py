"""Units domain objects and ownership rules."""
from __future__ import annotations

import typing
from typing import TYPE_CHECKING, Any, Optional

from constants import (
    DEFAULT_SENSOR_SHORT_RANGE,
    HIT_POINTS,
    HP_EPSILON,
    MIN_DAMAGE_PASS_THROUGH,
    HULL_CAPACITIES,
    MAX_UNIT_XP,
    HullSize,
)
from domain.celestials import (
    _normalize_sabotage_type,
    is_position_blocked_by_celestial_field,
    is_position_in_magnetic_storm,
)
from domain.coordinates import HexCoord
from domain.identity import GameObject
from domain.players import Player
from geometry import Position
from unit_components.abilities import AbilityComponent
from unit_components.antimatter import AntimatterHarvester, AntimatterStorage
from unit_components.base import UnitComponent
from unit_components.titan import TitanComponent
from unit_components.wormhole_destabilizer import WormholeDestabilizerComponent
from unit_components.wormhole_stabilizer import WormholeStabilizerComponent
from unit_components.civilian_habitat import CivilianHabitatComponent
from unit_components.cloaking import CloakingDevice
from unit_components.colony import ColonyComponent
from unit_components.commander import Commander
from unit_components.constructor import Constructor
from unit_components.defenses import Defenses
from unit_components.enums import SabotageType, TurretType
from unit_components.hangar import HangarComponent
from unit_components.inhibitor import HyperspaceInhibitionFieldEmitter
from unit_components.intelligence import Agent, IntelligenceComponent
from unit_components.marines import MarinesComponent
from unit_components.planetary import TroopTransportComponent, SiegeBatteryComponent
from unit_components.mining import (
    CrystalRefineryComponent,
    MetalRefineryComponent,
    MiningComponent,
)
from unit_components.movement import Engines, Hyperdrive
from unit_components.orbital_defense import OrbitalDefenseComponent
from unit_components.repair import RepairComponent
from unit_components.sensors import Sensors
from unit_components.strikecraft import (
    StrikecraftBayComponent,
    StrikecraftWingComponent,
)
from unit_components.trade import TradeComponent
from unit_components.weapons import Weapons

if TYPE_CHECKING:
    from galaxy import Galaxy
    from game import Game

import logging
from game_logging import format_unit_for_log

logger = logging.getLogger(__name__)

class Unit(GameObject):
    """Represents a generic unit in the game, composed of various components."""
    def __init__(self, owner: Player, position: Position, in_hex: HexCoord, in_system: str, name: str,
                 hull_size: HullSize,
                 game: "Game",
                 template_name: typing.Optional[str] = None):
        super().__init__(position, in_hex, in_system)
        self.owner = owner
        self.last_planetary_action_round = 0
        self.last_titan_action_round = 0
        self.last_am_sabotage_round = 0
        self.titan_cooldowns = {}
        self.name: str = name
        self.game = game
        self.in_galaxy: Optional['Galaxy'] = game.galaxy if game else None

        self.hull_size: HullSize = hull_size
        self.hull_capacity: float = HULL_CAPACITIES[self.hull_size] # consumed by components with hull_cost
        self.current_hull_usage: float = 0.0

        self.max_hit_points: float = float(HIT_POINTS[self.hull_size])
        self.current_hit_points: float = self.max_hit_points

        self.components: typing.Dict[type, UnitComponent] = {}

        # --- Status effects applied by abilities ---
        # Damage reduction (0.0 = none, 0.75 = 75% reduction). Stacks additively.
        self.damage_reduction: float = 0.0
        # Extra damage taken multiplier from Designate Target. Stacks additively.
        self.damage_amplification: float = 0.0
        # Ion Bolt disable: unit cannot move or attack while True.
        self.is_disabled: bool = False
        # Set of unit IDs that have applied a disable. Disable lifts when the set is empty.
        self.disabled_by_unit_ids: typing.Set[int] = set()
        # Lifetime in turns (None = permanent). Used by temporary units (Missile Platforms).
        self.lifetime: typing.Optional[int] = None
        # Flag to distinguish spawned temporary units from regular units.
        self.is_temporary: bool = False

        # Experience points earned through combat (0 – MAX_UNIT_XP).
        self.multiply_cast_ready_round: int = 0
        self.multiply_receive_ready_round: int = 0
        self.experience_points: float = 0.0

        self.template_name: typing.Optional[str] = template_name
        self.infiltrating_agents: typing.List[Agent] = []

        self.is_hidden_in_gas_giant: bool = False
        self.hidden_in_gas_giant_id: typing.Optional[int] = None

        # Every unit has a commander component by default
        self.add_component(Commander(unit=self))
        # Every unit has an antimatter storage component by default
        self.add_component(AntimatterStorage(unit=self))
        # Every unit has baseline sensors by default (0 hull cost)
        self.add_component(Sensors(unit=self, short_range_radius=DEFAULT_SENSOR_SHORT_RANGE, long_range_hexes=0, hull_cost=0))

    def add_component(self, component: UnitComponent) -> None:
        """Install the already-bound component under its exact concrete type.

        A different prior instance receives on_destroyed before replacement so its
        effects/jobs can release ownership. Hull usage is recalculated, but this
        primitive does not validate a design budget or charge construction costs.
        Cleanup failures propagate; there is no transactional rollback here.
        """
        existing = self.components.get(type(component))
        if existing is not None and existing is not component:
            from titan_abilities import decommission
            decommission(self, existing)
            existing.on_destroyed()
        self.components[type(component)] = component
        self._update_hull_usage()
        if type(component) is Weapons:
            self._weapons_changed()

    def get_component(self, component_type: type) -> typing.Optional[UnitComponent]:
        return self.components.get(component_type)
        
    def remove_component(self, component_type: type) -> None:
        """Release and remove an exact component type, or do nothing if absent.

        The component owns effect/job cleanup through on_destroyed. A cleanup
        exception propagates before removal; refit orders own costs and timing.
        """
        if component_type in self.components:
            from titan_abilities import decommission
            decommission(self, self.components[component_type])
            self.components[component_type].on_destroyed()
            del self.components[component_type]
            self._update_hull_usage()
            if component_type is Weapons:
                self._weapons_changed()

    def _weapons_changed(self) -> None:
        """Reconcile the completed equipment change; hydration defers to load."""
        if self.commander_component and not hasattr(self, '_saved_commander_data'):
            self.commander_component.reconcile_stance_capability()
        if self.game is not None:
            self.game.sidebar_needs_update = True

    @property
    def sensors_component(self) -> typing.Optional[Sensors]:
        return self.get_component(Sensors)

    @property
    def antimatter_component(self) -> typing.Optional[AntimatterStorage]:
        return self.get_component(AntimatterStorage)


    @property
    def harvester_component(self) -> typing.Optional[AntimatterHarvester]:
        return self.get_component(AntimatterHarvester)

    @property
    def engines_component(self) -> typing.Optional[Engines]:
        return self.get_component(Engines)


    @property
    def hyperdrive_component(self) -> typing.Optional[Hyperdrive]:
        return self.get_component(Hyperdrive)

    @property
    def wormhole_stabilizer_component(self):
        return self.get_component(WormholeStabilizerComponent)

    @property
    def wormhole_destabilizer_component(self):
        return self.get_component(WormholeDestabilizerComponent)

    @property
    def inhibitor_component(self) -> typing.Optional[HyperspaceInhibitionFieldEmitter]:
        return self.get_component(HyperspaceInhibitionFieldEmitter)

    @property
    def weapons_component(self) -> typing.Optional[Weapons]:
        return self.get_component(Weapons)

    @property
    def colony_component(self) -> typing.Optional[ColonyComponent]:
        return self.get_component(ColonyComponent)

    @property
    def civilian_habitat_component(self) -> typing.Optional[CivilianHabitatComponent]:
        return self.get_component(CivilianHabitatComponent)

    @property
    def orbital_defense_component(self) -> typing.Optional[OrbitalDefenseComponent]:
        return self.get_component(OrbitalDefenseComponent)

    @property
    def trade_component(self) -> typing.Optional[TradeComponent]:
        return self.get_component(TradeComponent)

    @property
    def constructor_component(self) -> typing.Optional[Constructor]:
        return self.get_component(Constructor)

    @property
    def repair_component(self) -> typing.Optional[RepairComponent]:
        return self.get_component(RepairComponent)

    @property
    def mining_component(self) -> typing.Optional[MiningComponent]:
        return self.get_component(MiningComponent)

    @property
    def metal_refinery_component(self) -> typing.Optional[MetalRefineryComponent]:
        return self.get_component(MetalRefineryComponent)

    @property
    def crystal_refinery_component(self) -> typing.Optional[CrystalRefineryComponent]:
        return self.get_component(CrystalRefineryComponent)

    @property
    def hangar_component(self) -> typing.Optional[HangarComponent]:
        return self.get_component(HangarComponent)

    @property
    def strikecraft_bay_component(self) -> typing.Optional[StrikecraftBayComponent]:
        return self.get_component(StrikecraftBayComponent)

    @property
    def strikecraft_wing_component(self) -> typing.Optional[StrikecraftWingComponent]:
        return self.get_component(StrikecraftWingComponent)

    @property
    def titan_component(self):
        return self.get_component(TitanComponent)

    @property
    def ability_component(self) -> typing.Optional[AbilityComponent]:
        return self.get_component(AbilityComponent)

    @property
    def troop_transport_component(self):
        return self.get_component(TroopTransportComponent)

    @property
    def siege_battery_component(self):
        return self.get_component(SiegeBatteryComponent)

    @property
    def marines_component(self) -> typing.Optional[MarinesComponent]:
        return self.get_component(MarinesComponent)

    @property
    def cloaking_component(self) -> typing.Optional[CloakingDevice]:
        return self.get_component(CloakingDevice)

    @property
    def intelligence_component(self) -> typing.Optional[IntelligenceComponent]:
        return self.get_component(IntelligenceComponent)

    @property
    def commander_component(self) -> Commander:
        return self.get_component(Commander)

    def has_infiltrating_agent_from(self, player: Optional['Player']) -> bool:
        """Returns True if this unit has an active agent belonging to the player."""
        if not player or not hasattr(self, 'infiltrating_agents'):
            return False
        return any(a.owner == player for a in self.infiltrating_agents)

    def get_infiltrating_agents_for_viewer(self, viewer: Optional['Player']) -> typing.List[Agent]:
        """Returns infiltrating agents visible to the viewer."""
        if not viewer or not hasattr(self, 'infiltrating_agents'):
            return []
        return [a for a in self.infiltrating_agents if a.owner == viewer or (a.is_discovered and self.owner == viewer)]

    def is_sabotaged(self, sabotage_type: typing.Union[str, SabotageType]) -> bool:
        """Returns True if this unit currently suffers from the specified sabotage."""
        if not hasattr(self, 'infiltrating_agents'):
            return False
        target_type = _normalize_sabotage_type(sabotage_type)
        return any(a.active_sabotage == target_type for a in self.infiltrating_agents)

    def sabotage_available(self, kind: SabotageType) -> bool:
        component = {
            SabotageType.ENGINES: self.engines_component,
            SabotageType.WEAPONS: self.weapons_component,
            SabotageType.DEFENSES: self.get_component(Defenses),
            SabotageType.HYPERDRIVE: self.hyperdrive_component,
            SabotageType.SENSORS: self.sensors_component,
            SabotageType.ANTIMATTER: self.antimatter_component,
        }.get(kind)
        if component is None or component.is_destroyed:
            return False
        if kind == SabotageType.WEAPONS:
            return bool(component.turrets)
        if kind == SabotageType.ANTIMATTER:
            return self.last_am_sabotage_round != getattr(self.game, 'turn_number', 1)
        return True

    def apply_sabotage(self, agent: Agent, sabotage_type: typing.Union[str, SabotageType]) -> bool:
        """Apply sabotage through an attached agent, returning False if unattached.

        Callers enforce ownership and visibility before invoking this primitive.
        Unknown sabotage names raise ValueError. Antimatter drains immediately and
        hyperdrive sabotage starts recharge; other modifiers derive from agent state.
        """
        target_type = _normalize_sabotage_type(sabotage_type)
        if agent in getattr(self, 'infiltrating_agents', []):
            if target_type == SabotageType.ANTIMATTER:
                if not self.sabotage_available(target_type):
                    return False
                self.last_am_sabotage_round = getattr(self.game, 'turn_number', 1)
            agent.active_sabotage = target_type
            logger.debug(f"Applied sabotage {target_type.name} to {format_unit_for_log(self)} via Agent {agent.id}.")
            if target_type == SabotageType.ANTIMATTER:
                am_comp = self.antimatter_component
                if am_comp and am_comp.current_amount > 0:
                    drained = am_comp.current_amount * 0.5
                    am_comp.consume(drained)
                    logger.debug(f"Antimatter sabotage drained {drained:.1f} AM from {format_unit_for_log(self)}.")
            elif target_type == SabotageType.HYPERDRIVE:
                hd = self.hyperdrive_component
                if hd:
                    from unit_components.enums import JumpStatus
                    hd.jump_status = JumpStatus.CHARGING
                    hd.recharge_time_remaining = max(hd.recharge_time_remaining, 3)
            return True
        return False

    def remove_agent(self, agent: Agent) -> bool:
        """Removes an agent from this unit."""
        if hasattr(self, 'infiltrating_agents') and agent in self.infiltrating_agents:
            self.infiltrating_agents.remove(agent)
            return True
        return False

    def gain_experience(self, amount: float) -> None:
        """Awards experience points to the unit, capped at MAX_UNIT_XP."""
        if self.experience_points >= MAX_UNIT_XP:
            return
        self.experience_points = min(MAX_UNIT_XP, self.experience_points + max(0, amount))

    def xp_multiplier(self, max_bonus: float) -> float:
        """Returns a linear scaling multiplier (1.0 at 0 XP, 1.0 + max_bonus at MAX_UNIT_XP)."""
        return 1.0 + max_bonus * (self.experience_points / MAX_UNIT_XP)

    def get_orbital_defense_buffs(self, galaxy: typing.Optional['Galaxy'] = None) -> typing.Tuple[float, float]:
        """Calculates the total additive attack and defense percentage bonuses granted to this
        unit by friendly active Orbital Defense units within effective radius in the current sector.

        Returns the total attack bonus followed by the total defense bonus.
        """
        if not self.owner or self.current_hit_points <= 0 or not self.in_system or self.in_hex is None or not self.position:
            return (0.0, 0.0)

        g = galaxy or self.in_galaxy
        if not g and self.game:
            g = getattr(self.game, 'galaxy', None)

        if not g:
            return (0.0, 0.0)

        system = g.systems.get(self.in_system)
        if not system:
            return (0.0, 0.0)

        hex_obj = system.hexes.get(self.in_hex)
        if not hex_obj:
            return (0.0, 0.0)

        total_atk = 0.0
        total_def = 0.0
        from geometry import distance

        for u in hex_obj.units:
            if (u.owner == self.owner or (self.owner and self.owner.is_allied_with(u.owner))) and u.current_hit_points > 0 and u.position:
                od_comp = getattr(u, 'orbital_defense_component', None)
                if od_comp and not od_comp.is_destroyed and od_comp.is_active(g):
                    if distance(self.position, u.position) <= od_comp.radius:
                        total_atk += od_comp.attack_bonus
                        total_def += od_comp.defense_bonus

        return (total_atk, total_def)

    def get_environmental_cover_bonus(self, damage_type: Optional[TurretType]) -> float:
        """Returns extra percentage damage reduction from environmental cover (e.g. IceField, DebrisField)."""
        from environmental_effects import modifiers_for_unit
        modifiers = modifiers_for_unit(self)
        kind = getattr(damage_type, 'value', damage_type)
        if isinstance(kind, str):
            kind = kind.lower()
        if damage_type == TurretType.BEAM or kind == 'beam':
            return modifiers.beam_cover
        if damage_type in (TurretType.MASS_DRIVER, TurretType.MISSILE) or kind in ('mass_driver', 'missile', 'kinetic'):
            return modifiers.kinetic_missile_cover
        return 0.0

    @property
    def is_strikecraft_wing(self) -> bool:
        """Returns True if this unit has STRIKECRAFT_WING hull size."""
        return self.hull_size == HullSize.STRIKECRAFT_WING

    def is_in_magnetic_storm(self, position: Optional[Position] = None, galaxy_ref: Any = None) -> bool:
        """Returns True if this unit (or given position) is inside a magnetic storm."""
        g = galaxy_ref or getattr(self, "in_galaxy", None) or (getattr(self.game, "galaxy", None) if getattr(self, "game", None) else None)
        pos = position if position is not None else self.position
        return is_position_in_magnetic_storm(g, self.in_system, self.in_hex, pos)

    def is_in_dense_field(self, position: Optional[Position] = None, galaxy_ref: Any = None) -> bool:
        """Returns True if this unit (or given position) is inside a celestial field too dense for its hull."""
        g = galaxy_ref or getattr(self, "in_galaxy", None) or (getattr(self.game, "galaxy", None) if getattr(self, "game", None) else None)
        pos = position if position is not None else self.position
        return is_position_blocked_by_celestial_field(g, self.in_system, self.in_hex, pos, self)

    def _mitigate_incoming(self, amount: float, damage_type: Optional[TurretType]) -> float:
        """Apply environmental cover, then defenses mitigation (with the minimum pass-through).

        No rounding is applied: damage stays a float. Defenses never absorb more than
        ``1 - MIN_DAMAGE_PASS_THROUGH`` of a hit (enforced in ``calculate_mitigation``).
        """
        if not damage_type or amount <= 0.0:
            return amount
        cover = self.get_environmental_cover_bonus(damage_type)
        if cover > 0.0:
            amount = max(0.0, amount - amount * cover)
        defenses = self.get_component(Defenses)
        if defenses and amount > 0.0:
            mitigation = defenses.calculate_mitigation(amount, damage_type)
            if self.is_sabotaged(SabotageType.DEFENSES):
                mitigation *= 0.5
            amount = max(amount - mitigation, amount * MIN_DAMAGE_PASS_THROUGH)
            logger.debug(f"Unit '{format_unit_for_log(self)}' defenses mitigated {mitigation} damage. Remaining damage: {amount}")
        return amount

    def take_damage(self, amount: float, damage_type: Optional[TurretType] = None, *, is_splash: bool = False, cause: Optional[str] = None) -> None:
        """Reduces the unit's current hit points by the given amount, applying any active damage reduction, environmental cover, and defenses mitigation."""
        if amount <= 0:
            return
        if is_splash:
            from environmental_effects import splash_damage
            amount = splash_damage(amount, self)
        amount = self._mitigate_incoming(amount, damage_type)

        reduction = max(0.0, min(1.0, self.damage_reduction))
        if reduction > 0.0:
            amount = max(0.0, amount * (1.0 - reduction))
        if amount <= 0:
            return
        from turn_briefing import unit_event
        unit_event(self, "hazard" if cause else "combat", f"{cause}: hull damage (HP)" if cause else "Hull damage (HP)", amount=min(amount, self.current_hit_points))
        if cause:
            from turn_effects import hazard
            hazard(self, cause)
        self.current_hit_points -= amount
        logger.debug(f"Unit '{format_unit_for_log(self)}' takes {amount} damage. Current HP: {self.current_hit_points}/{self.max_hit_points}")

        if self.current_hit_points <= HP_EPSILON:
            self.current_hit_points = 0.0
            self.destroy()

    def take_component_damage(self, component_type: type, amount: float, damage_type: Optional[TurretType] = None, *, apply_reduction: bool = False, cause: Optional[str] = None) -> float:
        """
        Applies damage to a specific component. 
        Returns any excess damage (spillover) if the component is destroyed.
        """
        amount = self._mitigate_incoming(amount, damage_type)

        if apply_reduction:
            amount = amount * (1.0 - max(0.0, min(1.0, self.damage_reduction)))

        component = self.get_component(component_type)
        if not component or component.is_destroyed:
            return amount  # All damage spills over if component is missing or already destroyed

        logger.debug(f"Unit '{format_unit_for_log(self)}' component {component_type.__name__} takes {amount} damage.")
        from turn_briefing import unit_event
        if amount > 0:
            if cause:
                from turn_effects import hazard
                hazard(self, cause)
            unit_event(self, "hazard" if cause else "combat", f"{cause + ': ' if cause else ''}{component.DISPLAY_NAME} damage (HP)",
                       amount=min(amount, component.current_hit_points), component_type=component_type, allies_only=bool(cause))
        component.current_hit_points -= amount
        spillover = 0.0
        
        if component.current_hit_points <= HP_EPSILON:
            unit_event(self, "combat", f"{component.DISPLAY_NAME} destroyed", component_type=component_type, once=True)
            spillover = max(0.0, -component.current_hit_points)
            component.current_hit_points = 0.0
            from titan_abilities import decommission
            decommission(self, component)
            component.on_destroyed()
            logger.debug(f"Unit '{format_unit_for_log(self)}' component {component_type.__name__} has been destroyed!")

        return spillover

    def heal_hull(self, amount: float) -> float:
        """Heals the unit's hull by the given amount. Returns actual amount healed."""
        if self.current_hit_points >= self.max_hit_points:
            return 0.0
        healed = min(amount, self.max_hit_points - self.current_hit_points)
        self.current_hit_points += healed
        logger.debug(f"Unit '{format_unit_for_log(self)}' hull healed by {healed}. HP: {self.current_hit_points}/{self.max_hit_points}")
        return healed

    def heal_components(self, amount: float) -> float:
        """Heals damaged components by the given amount. Returns actual amount healed."""
        healed_total = 0.0
        for component in self.components.values():
            if amount <= 0:
                break
            if component.current_hit_points < component.max_hit_points:
                needed = component.max_hit_points - component.current_hit_points
                healed = min(amount, needed)
                component.current_hit_points += healed
                healed_total += healed
                amount -= healed
                logger.debug(f"Unit '{format_unit_for_log(self)}' component {type(component).__name__} healed by {healed}. HP: {component.current_hit_points}/{component.max_hit_points}")
        return healed_total

    def destroy(self) -> None:
        self._remove('destroyed')

    def remove_for_dismantling(self) -> None:
        self._remove('dismantled')

    def remove_for_endurance(self) -> None:
        self._remove('endurance_expired')

    def _remove(self, reason) -> None:
        """Permanently detach this unit and destroy its stored craft, once.

        Releases component effects, interrupts orders, severs carrier/target links,
        updates galaxy membership and clears application selection references.
        Repeated calls are no-ops; programming failures propagate without rollback.
        """
        if getattr(self, "_destroyed", False):
            return
        from dismantling import interrupt
        interrupt(self)
        if reason == 'destroyed' and (self.lifetime is None or self.lifetime > 0):
            from turn_effects import destroyed
            destroyed(self)
            from turn_briefing import unit_event
            unit_event(self, "loss", "Destroyed", once=True)
        elif reason == 'endurance_expired':
            from turn_briefing import unit_event
            unit_event(self, 'loss', 'Wing lost: unable to return for refueling and rearming', private=True, once=True)
        self._destroyed = True
        for agent in self.infiltrating_agents:
            source = agent.source_unit
            if source and source.intelligence_component:
                source.intelligence_component.remove_agent_reference(agent)
            agent.attached_to = None
        self.infiltrating_agents.clear()
        if self.intelligence_component:
            for agent in self.intelligence_component._deployed_agents:
                agent._source_unit = None
            self.intelligence_component._deployed_agents.clear()
        from campaign_graph import detach_unit, iter_units
        galaxy = self.in_galaxy or getattr(self.game, "galaxy", None)
        for component in list(self.components.values()):
            from titan_abilities import decommission
            decommission(self, component)
            component.on_destroyed()
        if galaxy:
            for source, _ in list(iter_units(galaxy)):
                wing = source.strikecraft_wing_component
                if wing and wing.mother_carrier is self:
                    wing.mother_carrier = None
                abilities = source.ability_component
                if abilities:
                    for atype, effect in abilities.abilities.items():
                        if effect.target_unit_id == self.id:
                            abilities._expire_ability(atype, galaxy)
                        if self.id in effect.spawned_unit_ids:
                            effect.spawned_unit_ids.remove(self.id)
        from order_history import interrupt_unit_orders
        interrupt_unit_orders(self, {'destroyed': 'unit_destroyed', 'dismantled': 'unit_dismantled',
                                    'endurance_expired': 'wing_endurance_expired'}[reason])
        logger.debug(f"Unit '{format_unit_for_log(self)}' has been destroyed.")
        if self.hangar_component:
            for docked_unit in list(self.hangar_component.docked_units):
                docked_unit.destroy()
        if self.strikecraft_bay_component:
            for docked_unit in list(self.strikecraft_bay_component.docked_units):
                docked_unit.destroy()
        if getattr(self, 'is_hidden_in_gas_giant', False) or getattr(self, 'hidden_in_gas_giant_id', None) is not None:
            galaxy = self.in_galaxy or (self.game.galaxy if self.game else None)
            if galaxy and self.hidden_in_gas_giant_id is not None:
                gas_giant = galaxy.get_celestial_body_by_id(self.hidden_in_gas_giant_id)
                if gas_giant and hasattr(gas_giant, 'hidden_units') and self in gas_giant.hidden_units:
                    gas_giant.hidden_units.remove(self)
        galaxy = self.in_galaxy or (self.game.galaxy if self.game else None)
        if galaxy:
            detach_unit(self, galaxy)
            galaxy.remove_unit(self)
        if self.game:
            self.game.deselect_object(self)
            if getattr(self.game, 'sector_view_mouse_hover_object', None) == self:
                self.game.sector_view_mouse_hover_object = None
            if getattr(self.game, 'hovered_object', None) == self:
                self.game.hovered_object = None

    def _update_hull_usage(self) -> None:
        """Recalculates and updates the current hull usage based on installed components."""
        usage = sum(c.hull_cost for c in self.components.values())
        self.current_hull_usage = usage
        
        if hasattr(self, 'hull_capacity') and self.current_hull_usage > self.hull_capacity:
            logger.debug(f"Warning: Unit '{format_unit_for_log(self)}' created exceeding hull capacity! "
                  f"Usage: {self.current_hull_usage}, Capacity: {self.hull_capacity}")
        
    def update(self) -> None:
        """Update the unit's state, including updating its components (processing orders etc.).
        
        This method should be called on each turn processing cycle.
        """
        from dismantling import offline
        if offline(self):
            if self.ability_component and self.in_galaxy:
                self.ability_component.update(self.in_galaxy, apply_ongoing=False)
            if self.hyperdrive_component:
                self.hyperdrive_component.update_recharge()
            if self.intelligence_component:
                self.intelligence_component.update()
            if self.weapons_component:
                for turret in self.weapons_component.turrets:
                    turret.update()
            return
        if getattr(self, 'is_hidden_in_gas_giant', False):
            # Units hidden in a gas giant cannot harvest from stars, tick external fields, or attack
            if self.commander_component:
                self.commander_component.update()
            return
        # Passive collection requires a harvester. Transfers and multiplication
        # are explicit orders with their own resource rules.
        if self.harvester_component and self.in_galaxy:
            self.harvester_component.update(self.in_galaxy)

        # --- Lifetime check for temporary units (e.g. Missile Platforms) ---

        if self.lifetime is not None:
            self.lifetime -= 1
            if self.lifetime <= 0:
                self.destroy()
                return

        # Update hyperdrive recharge status if applicable
        if self.hyperdrive_component:
            self.hyperdrive_component.update_recharge()

        # Tick the inhibitor field: consume antimatter, auto-deactivate if empty.
        if self.inhibitor_component:
            self.inhibitor_component.update()

        # Tick the cloaking device: consume antimatter, auto-deactivate if empty.
        if self.cloaking_component:
            self.cloaking_component.update()

        # Skip weapons updates for disabled units (Ion Bolt)
        if not self.is_disabled:
            if self.weapons_component and self.in_galaxy:
                self.weapons_component.update(self.in_galaxy)

        if self.constructor_component and self.in_galaxy:
            self.constructor_component.update(self.in_galaxy)

        if self.repair_component and self.in_galaxy:
            self.repair_component.update(self.in_galaxy)

        if self.mining_component and self.in_galaxy:
            self.mining_component.reconcile_target()
            self.mining_component.update(self.in_galaxy)

        # Tick ability cooldowns and apply ongoing ability effects
        if self.ability_component and self.in_galaxy:
            self.ability_component.update(self.in_galaxy)
            
        if self.strikecraft_bay_component and self.in_galaxy:
            self.strikecraft_bay_component.update(self.in_galaxy)
            
        if self.intelligence_component:
            self.intelligence_component.update()

        if self.commander_component:
            self.commander_component.update()
