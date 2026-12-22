"""Short-lived, viewer-filtered facts about successful actions. No display or clock."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, auto
import logging

from constants import HullSize
from domain.players import are_allies
from visibility import VisibilityService, is_minefield_visible, is_unit_visible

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


# Commander orders run after turret fire, even though both execute in Unit.update.
OPERATIONS = {'launch', 'dock', 'jump', 'hide', 'emerge', 'found', 'build', 'wing',
              'ion_bolt', 'capture_unit', 'battery', 'cluster', 'scan_mines'}
DAMAGE = {'mass_driver', 'missile', 'beam', 'lance', 'flak', 'redirect', 'splash',
          'environment', 'mine', 'instability'}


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

    @classmethod
    def location(cls, system, sector, position, color):
        # A targeted point has no campaign identity. Never allocate a game object.
        return cls(-1, system, tuple(sector), position.x, position.y, None, tuple(color), False, '')


@dataclass
class Effect:
    """List order is the sequence within a phase. Only the recorder fills in outcomes."""
    phase: Phase
    kind: str
    start: Marker | None
    end: Marker | None
    deflected: bool = False
    destroyed: bool = False
    radius: float = 0.
    prior: Marker | None = None
    tug: Marker | None = None
    parent: Effect | None = None
    revealed: tuple[Marker, ...] = ()
    variant: str = ''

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
        self.system_sectors = ()
        self.contacts = {}
        self._phase_start = 0
        self.disabled = False

    def snapshot(self):
        return VisibilityService.compute(self.game.galaxy, self.viewer, self.game.turn_number,
                                         record_intel=False)

    def visible_ships(self, snapshot):
        sectors = (self.sector,) if self.sector is not None else self.system_sectors
        return {unit.id: Marker.copy(unit) for sector in sectors
                for unit in (*sector.units, *sector.deployables)
                if is_unit_visible(snapshot, unit)}

    def next_phase(self, value):
        recent = self.events[self._phase_start:]
        if (self.sector is not None or self.system_sectors) and recent:
            # A single update can both fire and complete a build. Its final contacts
            # are valid only *after* the last of those two playback phases.
            last = Phase.OPERATIONS if any(e.phase == Phase.OPERATIONS for e in recent) else self.phase
            self.contacts[last] = self.visible_ships(self.snapshot())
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
        self.disabled = True
        self.game._turn_effects = None

    def add(self, kind, start, end, *, parent=None, **details):
        if self.disabled or (start is None and end is None):
            return None
        phase = parent.phase if parent else self.phase
        if kind == 'instability':
            phase = Phase.ARRIVAL
        if phase == Phase.VOLLEY and kind in OPERATIONS:
            phase = Phase.OPERATIONS
        event = Effect(phase, kind, start, end, parent=parent, **details)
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


def moved(unit, origin, kind='move', *, tug=None, variant=''):
    recorder = _recorder(unit)
    if not recorder:
        return
    end = recorder.visible(unit)
    if origin == end and kind in ('move', 'pull'):
        return
    recorder.add(kind, origin, end, tug=recorder.visible(tug), variant=variant)


def deployed(unit, carrier):
    recorder = _recorder(unit)
    if recorder:
        recorder.add('launch', recorder.visible(carrier), recorder.visible(unit))


def stored(unit, origin, carrier=None):
    recorder = _recorder(unit)
    if recorder and origin:
        # A docking path ends at the carrier. Its moving subject remains the craft.
        recorder.add('dock' if carrier else 'hide', origin, recorder.visible(carrier))


def hit(unit, kind, *, parent=None):
    recorder = _recorder(unit)
    if recorder:
        end = recorder.visible(unit)
        if end:
            recorder.add(kind, parent.end if parent else None, end, parent=parent)


def hazard(unit, cause):
    hit(unit, 'instability' if cause == 'wormhole instability' else 'environment')


def shot(attacker, target, kind, *, parent=None):
    recorder = _recorder(target)
    if recorder:
        end = recorder.visible(target)
        if end:
            return recorder.add(kind, parent.end if parent else recorder.visible(attacker), end,
                                parent=parent)
    return None


def bombard(unit, body):
    recorder = _recorder(unit)
    if recorder and unit.owner == recorder.viewer:
        # A committed bombardment requires confirmed planetary contact.
        recorder.add('bombard', recorder.visible(unit), Marker.copy(body))


def before_landing(unit, body):
    recorder = _recorder(unit)
    if recorder and unit.owner == recorder.viewer:
        return Marker.copy(body)
    return None


def landing(unit, body, kind, prior):
    """Only the acting player has confirmed contact and knows the result."""
    recorder = _recorder(unit)
    if recorder and unit.owner == recorder.viewer:
        recorder.add(kind, recorder.visible(unit), Marker.copy(body), prior=prior,
                     radius=body.collision_radius)


def action(unit, kind, target=None, *, prior=None, radius=0.):
    """Record an owner's committed action. A hidden target must not leave a trace."""
    recorder = _recorder(unit)
    if recorder and unit.owner == recorder.viewer:
        source = recorder.visible(unit)
        end = recorder.visible(target) if target is not None else source
        if end:
            recorder.add(kind, source if target is not None else None, end, prior=prior, radius=radius)


def area(unit, kind, system, sector, position, radius):
    recorder = _recorder(unit)
    if recorder and unit.owner == recorder.viewer:
        point = Marker.location(system, sector, position, unit.owner.color)
        return recorder.add(kind, None, point, radius=radius)
    return None


def deep_scan(unit, sector, snapshot):
    """Use the scan's own visibility result, before any movement or combat."""
    recorder = _recorder(unit)
    if recorder and unit.owner == recorder.viewer:
        try:
            circle = sector.boundary_circle
            point = Marker.location(unit.in_system, sector.coordinates(), circle.center, unit.owner.color)
            contacts = tuple(Marker.copy(ship) for ship in (*sector.units, *sector.deployables)
                             if is_unit_visible(snapshot, ship))
            recorder.add('deep_scan', None, point, radius=circle.radius, revealed=contacts)
        except Exception:
            recorder.disable()


def known_fields(unit, fields):
    """Snapshot known fields before reveal_to mutates them, including allied fields."""
    recorder = _recorder(unit)
    if recorder and unit.owner == recorder.viewer:
        try:
            snapshot = recorder.snapshot()
            return {field.id for field in fields if is_minefield_visible(snapshot, field)}
        except Exception:
            recorder.disable()
    return None


def scanned(unit, fields, known, radius):
    recorder = _recorder(unit)
    if recorder and known is not None:
        try:
            snapshot = recorder.snapshot()
            new = tuple(Marker.copy(f) for f in fields
                        if f.id not in known and is_minefield_visible(snapshot, f))
            recorder.add('scan_mines', None, recorder.visible(unit), radius=radius, revealed=new)
        except Exception:
            recorder.disable()


def destroyed(unit):
    recorder = _recorder(unit)
    if not recorder:
        return
    from campaign_graph import is_deployed
    from domain.deployables import Deployable
    if not isinstance(unit, Deployable) and not is_deployed(unit, recorder.game.galaxy):
        return  # Do not expose a carrier's stored craft.
    for event in reversed(recorder.events[recorder._phase_start:]):
        if event.end and event.end.id == unit.id and event.kind in DAMAGE:
            event.destroyed = True
            return
    marker = recorder.visible(unit)
    if marker:
        recorder.add('loss', None, marker).destroyed = True
