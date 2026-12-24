"""Works out where to draw each bar on the day strip (x runs over the visible hours)."""
from datetime import datetime, time, timedelta

from . import clock


class Window:
    def __init__(self, day, shifts, first=6, last=19):
        self.midnight = datetime.combine(day, time.min, clock.zone())
        for s in shifts:
            first = min(first, int(self._hour(s.start)))
            end = s.end or (s.start if s.forgotten else clock.local(clock.now()))
            last = max(last, min(24, int(self._hour(end)) + 1))
        self.first, self.last = first, last
        self.is_today = day == clock.today()

    def _hour(self, moment):
        return (moment - self.midnight) / timedelta(hours=1)

    def x(self, moment):
        hour = min(max(self._hour(moment), self.first), self.last)
        return round((hour - self.first) / (self.last - self.first) * 1000, 1)

    @property
    def hours(self):
        return range(self.first, self.last)

    @property
    def now(self):
        return self.x(clock.local(clock.now())) if self.is_today else None

    def bars(self, shifts, late=0):
        found = []
        if late:
            found.append(self._bar("late", shifts[0].expected, shifts[0].start, "Late"))
        for s in shifts:
            if s.forgotten:
                found.append(self._bar("lost", s.start, s.start + timedelta(minutes=20), "No check-out"))
                continue
            end = s.end or clock.local(clock.now())
            found.append(self._bar("work", s.start, end, "At work"))
            for b in s.breaks:
                b_end = clock.local(b["ended_at"]) if b["ended_at"] else clock.local(clock.now())
                found.append(self._bar("break", clock.local(b["started_at"]), b_end, "Break"))
        return found

    def _bar(self, kind, start, end, label):
        x = self.x(start)
        return {"kind": kind, "x": x, "w": max(self.x(end) - x, 1.5),
                "label": f"{label}, {start:%H:%M} to {end:%H:%M}"}
