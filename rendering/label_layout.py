"""Screen-space names. Never changes the coordinates used to pick a contact."""
import pygame

from rendering import tactical_style as style


class LabelLayout:
    def __init__(self):
        self.context = None
        self.previous = {}
        self._signature = None
        self.begin(pygame.Rect(0, 0, 0, 0))

    def reset(self):
        self._signature = None
        self.previous.clear()

    def begin(self, viewport, context=None, protected=()):
        if self.context != context:
            self.reset()
            self.context = context
        self.viewport = viewport.inflate(-4, -4)
        self.occupied = list(protected)
        self.requests = {}
        self.placed = {}
        self.suppressed = set()
        self.courses = []

    def reserve(self, rect):
        if isinstance(rect, pygame.Rect) and self.viewport.colliderect(rect):
            self.occupied.append(rect)

    def course(self, start, end):
        segment = self.viewport.clipline(start, end)
        if segment:
            self.courses.append(segment)

    def contact(self, uid, name, color, bounds, config, priority=2):
        """One request per visible ID, including ships sampled in a live action."""
        if not self.viewport.colliderect(bounds):
            return
        self.reserve(bounds)
        if name:
            self.requests[uid] = (priority, bounds, style.label(name, color, config, priority == 0))

    def draw(self, surface):
        # Reuse only the last frame, and only with identical visible geometry,
        # type, priority and protected areas. Never cache pixels behind the labels.
        signature = (self.viewport, self.occupied, self.requests, self.suppressed, self.courses)
        if signature != self._signature:
            self._signature = signature
            self._leaders = []
            self._place()
            self._last_placed = self.placed
        else:
            self.placed = self._last_placed
        for start, end in self._leaders:
            pygame.draw.aaline(surface, style.SECONDARY, start, end)
        if self.placed:
            surface.blits([(self.requests[uid][2], rect) for uid, rect in self.placed.items()], doreturn=False)

    def _place(self):
        occupied = self.occupied.copy()
        # Rect.collidelist runs in C. Only on-screen obstacles enter the list.
        history = {}
        for uid in sorted(self.requests, key=lambda uid: (self.requests[uid][0], uid)):
            if uid in self.suppressed:
                continue
            priority, box, image = self.requests[uid]
            w, h = image.get_size()
            x, y = box.center
            left, right = box.left - w - 5, box.right + 5
            above, below = box.top - h - 4, box.bottom + 4
            options = ((x-w//2, below), (x-w//2, above),
                       (right, y-h//2), (left, y-h//2),
                       (right+5, above), (left-5, above),
                       (right+5, below), (left-5, below))
            # A focused contact in the middle of a group may need a longer leader.
            if priority < 2:
                options += tuple((x-w//2, edge) for n in (1, 2, 3, 4)
                                 for edge in (above-n*h, below+n*h))
            last = self.previous.get(uid)
            order = range(len(options))
            if last is not None and last < len(options):
                order = (last, *(i for i in order if i != last))
            for i in order:
                rect = pygame.Rect(options[i], (w, h))
                if not self.viewport.contains(rect) or rect.inflate(4, 3).collidelist(occupied) >= 0:
                    continue
                if priority == 2 and self.courses:
                    padded = rect.inflate(6, 8)
                    if any(padded.clipline(line) for line in self.courses):
                        continue
                if i >= 4:
                    end = (max(rect.left, min(x, rect.right)), max(rect.top, min(y, rect.bottom)))
                    segment = box.clipline((x, y), end)
                    if segment:
                        start = segment[1]
                        # Never run a leader across another name or a protected mark.
                        if not any(r.clipline(start, end) for r in occupied if r != box):
                            self._leaders.append((start, end))
                        elif priority == 2:
                            continue
                occupied.append(rect)
                self.placed[uid] = rect
                history[uid] = i
                break
        self.previous = history


def reserve(renderer, rect):
    layout = getattr(renderer, 'labels', None)
    if isinstance(layout, LabelLayout):
        layout.reserve(rect)
