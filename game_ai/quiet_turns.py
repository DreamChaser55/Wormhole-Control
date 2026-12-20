"""Session-only continuation after a command-free plan, using owner observations."""
from __future__ import annotations

from dataclasses import dataclass

MODES = ("off", "audit", "continue")
MAX_SKIPPED = 2
FUEL_FRACTION = 0.20


@dataclass(frozen=True)
class QuietWindow:
    start: int
    mode: str
    fleet: tuple
    history: tuple
    incoming: tuple
    expires: tuple

    @classmethod
    def capture(cls, observation, memory, mode):
        """Require healthy ongoing work and a complete, quiet briefing."""
        if mode not in ("audit", "continue"):
            return None
        turn = observation.get("turn_number")
        summary = observation.get("turn_summary", {})
        if (not turn or not summary.get("from_turn") or summary.get("entries") or summary.get("omitted_count")
                or observation.get("undetailed_enemy_presence") or observation.get("logistics", {}).get("fuel_needs")
                or any(c.get("owner_relation") == "enemy" for key in ("visible_minefields", "visible_deployables")
                       for c in observation.get(key, ()))):
            return None
        expires = tuple(sorted(t["through_turn"] for t in memory.agreements if t.get("through_turn") is not None))
        if expires and expires[0] <= turn + 1:
            return None
        fleet = []
        working = False
        for unit in observation.get("units", ()):
            if unit.get("relation") == "enemy":
                return None
            if unit.get("relation") != "self":
                continue
            fuel = unit.get("antimatter") or {}
            if (unit.get("disabled") or (fuel.get("maximum", 0) > 0
                    and fuel.get("current", 0) <= FUEL_FRACTION * fuel["maximum"])):
                return None
            order = unit.get("current_order") or {}
            progress = order.get("progress") or {}
            if order:
                if (not order.get("active") or order.get("status") != "in_progress"
                        or progress.get("phase") in {"blocked", "stalled", "failed"}
                        or str(progress.get("phase")).startswith("waiting")
                        or progress.get("waiting_reason") or progress.get("journey", {}).get("waiting_reason")):
                    return None
                working = True
            fleet.append((unit["id"], (unit.get("hit_points") or {}).get("current"),
                          order.get("order_id"), order.get("type"), order.get("target_id"),
                          tuple(q.get("order_id") for q in unit.get("queued_orders", ()))))
        if not working:
            return None
        history = tuple(e.get("event_id") for e in observation.get("order_history", {}).get("events", ()))
        incoming = tuple((c["partner_id"], len(c["messages"])) for c in observation.get("conversations", ()))
        return cls(turn, mode, tuple(sorted(fleet)), history, incoming, expires)

    def covers(self, current):
        if current is None or not 1 <= current.start - self.start <= MAX_SKIPPED:
            return False
        return (self.mode == current.mode and self.fleet == current.fleet and self.history == current.history
                and self.incoming == current.incoming and self.expires == current.expires)
