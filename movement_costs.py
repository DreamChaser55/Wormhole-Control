"""Movement payment exceptions shared by resolution and travel previews."""
from constants import HullSize


def fuel_free_sublight(unit):
    return unit.hull_size == HullSize.STRIKECRAFT_WING and unit.antimatter_component is None



def propulsion_step(unit, speed, drag, fuel_multiplier):
    """Charge a full step even for a shortened final displacement."""
    from custom_unit_templates import get_sublight_antimatter_cost_per_turn
    effective = speed * drag
    cost = 0 if fuel_free_sublight(unit) else get_sublight_antimatter_cost_per_turn(unit.hull_size, effective)
    return effective, cost * fuel_multiplier


def estimate_leg(unit, sector, start, end, speed):
    """Batch consecutive steps whose starting points share the same terrain."""
    import math
    from celestial_descriptions import describe_body
    from constants import NebulaType
    from domain.players import are_allies
    from geometry import distance
    from tactical_balance import CATALYST_HYDROGEN_FUEL

    direction = (end - start).normalize()
    length = distance(start, end)

    def interval(center, radius):
        offset = center - start
        along = offset.x * direction.x + offset.y * direction.y
        width_sq = radius ** 2 - (offset.magnitude_sq() - along ** 2)
        if width_sq < 0:
            return math.inf, -math.inf
        half = math.sqrt(width_sq)
        return along - half, along + half

    fields = []
    for body in sector.celestial_bodies:
        profile = describe_body(body)
        effects = dict(profile.effects)
        drag = 1 if unit.hull_size == HullSize.STRIKECRAFT_WING else effects.get('speed_multiplier', 1)
        fuel = effects.get('fuel_multiplier', 1)
        if drag == fuel == 1 or profile.effect_radius is None:
            continue
        lo, hi = interval(body.position, profile.effect_radius)
        fields.append((lo, hi, drag, fuel))
        if getattr(body, 'nebula_type', None) == NebulaType.HYDROGEN:
            for patch in getattr(sector, 'catalyst_patches', ()):
                if patch.nebula_id == body.id and are_allies(patch.owner, unit.owner):
                    a, b = interval(patch.position, patch.radius)
                    fields.append((max(lo, a), min(hi, b), 1, CATALYST_HYDROGEN_FUEL))

    progress = cost = 0.0
    turns = 0
    while length - progress >= .01:
        drag = fuel = 1.0
        entering, leaving = length, math.inf
        for lo, hi, penalty, discount in fields:
            if lo <= progress <= hi:
                drag, fuel = min(drag, penalty), min(fuel, discount)
                leaving = min(leaving, hi)
            elif progress < lo <= hi:
                entering = min(entering, lo)
        step, charge = propulsion_step(unit, speed, drag, fuel)
        count = max(1, math.ceil((entering - progress) / step))
        if leaving < entering:
            # A step beginning exactly on a boundary still uses that field.
            count = min(count, 1 + math.floor((leaving - progress) / step))
        turns += count
        cost += charge * count
        if progress + step * count <= progress:
            raise ValueError('Sublight step cannot advance')
        progress += step * count
    return turns, cost
