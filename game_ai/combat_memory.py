"""Confirmed combat facts from the player's own briefing, independent of plan prose."""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class CombatFact:
    turn: int
    subject_id: int
    kind: str
    name: str
    location: str
    body: str = ""

    @property
    def text(self):
        outcome = "destroyed" if self.kind == "destroyed" else "attacked"
        location = f" in {self.location}" if self.location else ""
        return f"Turn {self.turn}: {self.name} (id:{self.subject_id}) {outcome}{location}."

    def describes(self, note):
        # A ship may be sighted many times but can only be destroyed once.
        identity = self.subject_id
        subject = rf"(?:\b(?:id|target):\s*{identity}\b|(?<![\d:,])\b{identity}\b)"
        if self.kind == "destroyed":
            # Avoid matching turn numbers, attacker IDs and unrelated sightings.
            note = re.sub(r"\b(?:turn|round|r)\s*\d+\b", "", note, flags=re.I)
            return re.search(
                rf"{subject}[\])]*\s+(?:(?:was|is|has been|confirmed)\s+)?(?:destroyed|lost|killed|eliminated)\b"
                rf"|\b(?:destroyed|lost|killed|eliminated)\s+(?:[\w’'-]+\s+){{0,8}}[\[(]?{subject}",
                note, re.I,
            ) is not None
        if not re.search(rf"\b(?:turn|round|r)\s*{self.turn}\b", note, re.I):
            return False
        return bool(re.search(r"\battack(?:ed)?\b", note, re.I) and (
            re.search(subject, note, re.I) or (self.body and self.body.casefold() in note.casefold())))

    def targets(self, clause):
        name = self.name if self.name.endswith(f" {self.subject_id}") else f"{self.name} {self.subject_id}"
        return re.search(
            rf"\[target:{self.subject_id}\]|\b(?:attack(?:ing)?|engag(?:e|ing)|target(?:ing)?|intercept(?:ing)?)\s+"
            rf"(?:enemy\s+)?(?:{re.escape(name)}\b|{re.escape(self.name)}\s*\(id:{self.subject_id}\))",
            clause, re.I)


def confirmed_facts(entries):
    """Bound each history separately. Repeated sightings cannot redate a loss."""
    indexed = {}
    if isinstance(entries, list):
        for event in entries:
            if not isinstance(event, dict):
                continue
            kind, turn, identity = event.get("kind"), event.get("turn"), event.get("subject_id")
            if kind not in ("attacked", "destroyed") or type(turn) is not int or type(identity) is not int:
                continue
            if not all(isinstance(event.get(k, ""), str) for k in ("name", "location", "body")):
                continue
            fact = CombatFact(turn, identity, kind, event.get("name", "")[:100],
                              event.get("location", "")[:150], event.get("body", "")[:100])
            key = (identity, kind, turn if kind == "attacked" else None)
            indexed.setdefault(key, fact)
    ordered = sorted(indexed.values(), key=lambda f: f.turn, reverse=True)
    losses = [f for f in ordered if f.kind == "destroyed"]
    attacks = [f for f in ordered if f.kind == "attacked"]
    return losses[:16] + attacks[:16]


def briefing_facts(summary, systems):
    for event in summary.get("entries", ()):
        if event.get("category") in ("enemy_losses", "friendly_and_allied_losses") and event.get("detail") == "Destroyed":
            kind = "destroyed"
        elif event.get("category") == "combat" and event.get("detail", "").startswith("Attacked"):
            kind = "attacked"
        else:
            continue
        coord, system = event.get("hex_coord"), event.get("system_name")
        body = next((b["name"] for s in systems if s["name"] == system
                     for b in s.get("celestial_bodies", ()) if b["hex_coord"] == coord), "")
        location = f"{system} {coord}" if coord else ""
        yield dict(event, kind=kind, location=location + (f" near {body}" if body else ""), body=body)


def mark_commitments(commitments, units, commands):
    targets: dict[int, set[int]] = {}
    visible = {unit["id"]: unit["name"] for unit in units if unit.get("relation") == "enemy"}
    for unit in units:
        if unit.get("relation") != "self":
            continue
        for order in [unit.get("current_order"), *unit.get("queued_orders", ())]:
            if order and order.get("type") == "attack" and order.get("target_id") is not None:
                targets.setdefault(unit["id"], set()).add(order["target_id"])
    for command in commands:
        if command.type == "attack" and command.target_id is not None:
            for actor in command.unit_ids:
                if not command.queue:
                    targets[actor] = set()
                targets.setdefault(actor, set()).add(command.target_id)
    for entry in commitments:
        prefix, _, task = entry.partition(":")
        actor = re.search(r"\b(\d+)\s*$", prefix)
        if actor and "[target:" not in task and re.search(r"\b(?:attack|intercept|engag|target)", task, re.I):
            matches = [t for t in targets.get(int(actor[1]), ()) if re.search(rf"\b{t}\b", task)]
            if not matches:
                for t, name in visible.items():
                    label = name if name.endswith(f" {t}") else f"{name} {t}"
                    if re.search(rf"{re.escape(label)}\b", task, re.I):
                        matches.append(t)
            if len(matches) == 1:
                entry = f"{entry[:470]} [target:{matches[0]}]"
        yield entry
