"""Private, bounded agreement records and reply tracking for the built-in planner."""
from __future__ import annotations

import re


TERM_FIELDS = {
    "partner_id": {"type": "integer", "minimum": 0},
    "subject": {"type": "string", "maxLength": 80},
    "scope": {"type": "string", "maxLength": 250},
    "exclusions": {"type": "string", "maxLength": 250},
    "through_turn": {"type": ["integer", "null"], "minimum": 1},
    "action": {"type": "string", "enum": ["agree", "end"]},
}


def valid_change(row):
    if not isinstance(row, dict) or set(row) != set(TERM_FIELDS):
        return False
    for key in ("subject", "scope", "exclusions"):
        if not isinstance(row[key], str) or len(row[key]) > TERM_FIELDS[key]["maxLength"]:
            return False
    until = row["through_turn"]
    return (type(row["partner_id"]) is int and row["partner_id"] >= 0
            and bool(row["subject"].strip()) and row["action"] in ("agree", "end")
            and (row["action"] == "end" or bool(row["scope"].strip()))
            and (until is None or (type(until) is int and until > 0)))


def active_terms(rows, turn):
    if not isinstance(rows, list):
        return []
    valid = []
    for row in rows:
        if not isinstance(row, dict) or not valid_change({**{k: row.get(k) for k in TERM_FIELDS}, "action": "agree"}):
            continue
        parties = row.get("participants")
        if (not isinstance(parties, list) or len(parties) != 2 or not all(type(p) is int for p in parties)
                or type(row.get("agreed_turn")) is not int):
            continue
        if row.get("through_turn") is None or row["through_turn"] >= turn:
            valid.append({k: row.get(k) for k in (*TERM_FIELDS, "participants", "agreed_turn") if k != "action"})
    return valid[-12:]


def _topic(text):
    normalized = " ".join(re.findall(r"\w+", text.casefold()))
    if re.search(r"\b(?:your intentions?|your plans|you intend|your purpose)\b", normalized) and (
            "?" in text or re.search(r"\b(?:confirm|clarify|let us know|state|explain)\b", normalized)):
        return "intentions"
    if "?" in text:
        return normalized[:200]
    return None


def pending_questions(rows):
    if not isinstance(rows, list):
        return []
    return [dict(partner_id=r["partner_id"], topic=r["topic"][:200], turn=r["turn"],
                 armed_contacts=[v for v in r["armed_contacts"][:64] if type(v) is int])
            for r in rows if isinstance(r, dict) and type(r.get("partner_id")) is int
            and type(r.get("turn")) is int and isinstance(r.get("topic"), str)
            and isinstance(r.get("armed_contacts"), list)][-16:]


class DialogueReview:
    """Stage changes with the batch. Only a successful commit persists them."""

    def __init__(self, observation, memory):
        self.turn = observation.get("turn_number", 0)
        self.owner = observation.get("active_player", {}).get("id")
        self.contacts: dict[int, list[int]] = {}
        for unit in observation.get("units", ()):
            if unit.get("relation") == "enemy" and "Weapons" in unit.get("components", ()):
                self.contacts.setdefault(unit["owner_id"], []).append(unit["id"])
        self.incoming = {}
        self.outgoing = {}
        self.receipts = []
        self.pending = {}
        old = {(p["partner_id"], p["topic"], p["turn"]): p for p in memory.pending_questions}
        for thread in observation.get("conversations", ()):
            partner = thread["partner_id"]
            for message in thread["messages"]:
                sent = message["turn_sent"]
                if message["sender_id"] == partner:
                    self.incoming[partner] = sent
                    self.pending = {key: value for key, value in self.pending.items() if key[0] != partner}
                else:
                    self.outgoing[partner] = sent
                    if topic := _topic(message["text"]):
                        self.pending[partner, topic] = old.get((partner, topic, sent)) or self._record(partner, topic, sent)
        memory.pending_questions = list(self.pending.values())[-16:]
        memory.agreements = active_terms(memory.agreements, self.turn)

    def _record(self, partner, topic, turn):
        return dict(partner_id=partner, topic=topic, turn=turn, armed_contacts=self.contacts.get(partner, [])[:64])

    def review(self, partner, text):
        topic = _topic(text)
        if topic:
            previous = self.pending.get((partner, topic))
            if previous and not set(self.contacts.get(partner, ())).difference(previous["armed_contacts"]):
                self.receipts.append(f"Question for player {partner} already pending since turn {previous['turn']}.")
                # Keep independent instructions and warnings when an intention query is appended.
                if topic != "intentions":
                    return ""
                sentences = re.split(r"(?<=[.!?])\s+", text)
                text = " ".join(s for s in sentences if _topic(s) != topic)
                if not re.search(r"\b(?:please|intercepting|warning|attacking|accept|agree|reject|withdraw)\b", text, re.I):
                    return ""
            else:
                self.pending[partner, topic] = self._record(partner, topic, self.turn)
        self.outgoing[partner] = self.turn
        return text

    def commit(self, memory, changes):
        memory.pending_questions = list(self.pending.values())[-16:]
        active = {(t["partner_id"], t["subject"].casefold()): t for t in memory.agreements}
        for change in changes or ():
            partner = change["partner_id"]
            key = partner, change["subject"].casefold()
            if partner not in self.incoming or partner not in self.outgoing or self.owner is None:
                continue
            previous = active.get(key)
            if previous and self.incoming[partner] <= previous["agreed_turn"]:
                continue
            if change["action"] == "end":
                active.pop(key, None)
            else:
                active[key] = dict(change, participants=[self.owner, partner], agreed_turn=self.turn)
        memory.agreements = active_terms(list(active.values()), self.turn)
