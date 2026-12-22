"""Short-lived, viewer-filtered facts about successful actions. No display or clock."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, auto
import logging

from constants import HullSize
from domain.players import are_allies
from visibility import VisibilityService, is_unit_visible

logger = logging.getLogger(__name__)


class Phase(IntEnum):
    PREPARATION = auto()
    TITAN = auto()
    TRAVEL = auto()
    ARRIVAL = auto()
    PULL = auto()
    FLAK = auto()
    MINES = auto()
    ENVIRONMENT = auto()
    VOLLEY = auto()
    OPERATIONS = auto()
    PLANETARY = auto()
    RECOVERY = auto()


@dataclass(frozen=True)
class Marker:
    """A ship or other visible point, independent of the live campaign graph."""
    id: int
    system: str
    sector: tuple[int, int]
    x: float
    y: float
    hull: HullSize | None
    color: tuple[int, ...]
    mobile: bool
    name: str

    @classmethod
    def copy(cls, obj):
        return cls(obj.id, obj.in_system, tuple(obj.in_hex), obj.position.x, obj.position.y,
                   getattr(obj, 'hull_size', None), tuple(getattr(obj.owner, 'color', (255, 255, 255))),
                   bool(getattr(obj, 'engines_component', None)), obj.name)


@dataclass
class Effect:
    """List order is the sequence within a phase. Only the recorder fills in outcomes."""
    phase: Phase
    kind: str
    start: Marker | None
    end: Marker | None
    deflected: bool = False
    destroyed: bool = False

    @property
    def subject(self) -> Marker:
        marker = self.start if self.kind == 'dock' else self.end or self.start
        assert marker is not None
        return marker


class Recorder:
    """Installed on one game only while resolving a human action."""

    def __init__(self, game, viewer, sector=None):
        self.game = game
        self.viewer = viewer
        self.phase = Phase.PREPARATION
        self.events: list[Effect] = []
        self.sector = sector
        self.contacts = {}
        self._phase_start = 0

    def snapshot(self):
        return VisibilityService.compute(self.game.galaxy, self.viewer, self.game.turn_number,
                                         record_intel=False)

    def visible_ships(self, snapshot):
        sector = self.sector
        if sector is None:
            return {}
        return {unit.id: Marker.copy(unit) for unit in (*sector.units, *sector.deployables)
                if is_unit_visible(snapshot, unit)}

    def next_phase(self, value):
        if self.sector is not None and len(self.events) > self._phase_start:
            self.contacts[self.phase] = self.visible_ships(self.snapshot())
        self._phase_start = len(self.events)
        self.phase = value

    def visible(self, obj):
        if obj is None or getattr(obj, 'is_hidden_in_gas_giant', False):
            return None
        try:
            if not are_allies(self.viewer, obj.owner) and not is_unit_visible(self.snapshot(), obj):
                return None
            return Marker.copy(obj)
        except Exception:
            self.disable()
            return None

    def disable(self):
        # A bad visual snapshot must neither interrupt resolution nor expose stale contacts.
        logger.exception('Could not capture turn playback visibility')
        self.events.clear()
        self.game._turn_effects = None

    def add(self, kind, start, end):
        if start is None and end is None:
            return None
        phase = Phase.ARRIVAL if kind == 'instability' else self.phase
        # Unit.update fires turrets before the Commander advances its queue.
        if phase == Phase.VOLLEY and kind in ('launch', 'dock', 'jump', 'hide', 'emerge'):
            phase = Phase.OPERATIONS
        event = Effect(phase, kind, start, end)
        self.events.append(event)
        return event


def current(game) -> Recorder | None:
    recorder = getattr(game, '_turn_effects', None)
    if isinstance(recorder, Recorder) and recorder.game is game and not getattr(game, '_loading', False):
        return recorder
    return None


def _recorder(obj):
    game = getattr(obj, 'game', None) or getattr(getattr(obj, 'in_galaxy', None), 'game', None)
    return current(game)


def phase(game, value):
    recorder = current(game)
    if recorder:
        try:
            recorder.next_phase(value)
        except Exception:
            recorder.disable()


def before(unit):
    recorder = _recorder(unit)
    return recorder.visible(unit) if recorder else None


def moved(unit, origin, kind='move'):
    recorder = _recorder(unit)
    if not recorder:
        return
    end = recorder.visible(unit)
    if origin == end and kind in ('move', 'pull'):
        return
    recorder.add(kind, origin, end)


def deployed(unit, carrier):
    recorder = _recorder(unit)
    if recorder:
        recorder.add('launch', recorder.visible(carrier), recorder.visible(unit))


def stored(unit, origin, carrier=None):
    recorder = _recorder(unit)
    if recorder and origin:
        # A docking path ends at the carrier. Its moving subject remains the craft.
        recorder.add('dock' if carrier else 'hide', origin, recorder.visible(carrier))


def hit(unit, kind):
    recorder = _recorder(unit)
    if recorder:
        recorder.add(kind, None, recorder.visible(unit))


def hazard(unit, cause):
    hit(unit, 'instability' if cause == 'wormhole instability' else 'environment')


def shot(attacker, target, kind):
    recorder = _recorder(target)
    if recorder:
        end = recorder.visible(target)
        if end:
            return recorder.add(kind, recorder.visible(attacker), end)
    return None


def bombard(unit, body):
    recorder = _recorder(unit)
    if recorder and unit.owner == recorder.viewer:
        # A committed bombardment requires confirmed planetary contact.
        recorder.add('bombard', recorder.visible(unit), Marker.copy(body))


def destroyed(unit):
    recorder = _recorder(unit)
    if not recorder:
        return
    from campaign_graph import is_deployed
    from domain.deployables import Deployable
    if not isinstance(unit, Deployable) and not is_deployed(unit, recorder.game.galaxy):
        return  # Do not expose a carrier's stored craft.
    for event in reversed(recorder.events):
        if event.phase != recorder.phase and event.kind != 'instability':
            break
        if event.end and event.end.id == unit.id and event.kind not in ('move', 'dock', 'launch', 'jump', 'wormhole'):
            event.destroyed = True
            return
    marker = recorder.visible(unit)
    if marker:
        recorder.add('loss', None, marker).destroyed = True
