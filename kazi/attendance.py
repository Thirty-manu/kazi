"""The rules for shifts, breaks and time spent on tasks.

Functions here raise Problem with a message fit for the user, and leave
committing to whoever called them.
"""
from datetime import datetime, time, timedelta

from . import clock, holidays
from .db import all_rows, log, one, run, setting

FORGOTTEN_AFTER = timedelta(hours=16)


class Problem(Exception):
    pass


def open_shift(user_id):
    return one("SELECT * FROM shifts WHERE user_id = ? AND ended_at IS NULL", user_id)


def open_break(shift_id):
    return one("SELECT * FROM breaks WHERE shift_id = ? AND ended_at IS NULL", shift_id)


def running_log(user_id):
    return one("SELECT * FROM work_logs WHERE user_id = ? AND ended_at IS NULL", user_id)


def is_forgotten(shift):
    return shift["ended_at"] is None and clock.now() - clock.from_stamp(shift["started_at"]) > FORGOTTEN_AFTER


def check_in(user_id, by, at=None, note="", via=""):
    at = at or clock.now()
    if at > clock.now():
        raise Problem("You cannot use a check-in time that is in the future.")
    if open_shift(user_id):
        raise Problem("This person is already checked in.")
    stamp = clock.to_stamp(at)
    if one("SELECT 1 FROM shifts WHERE user_id = ? AND ended_at > ?", user_id, stamp):
        raise Problem("This time is in a shift that Kazi already has.")
    run("INSERT INTO shifts (user_id, started_at, in_by, in_note, in_via) VALUES (?, ?, ?, ?, ?)",
        user_id, stamp, by, note, via)
    log(by, user_id, f"checked in at {clock.local(at):%H:%M}", note)


def check_out(user_id, by, at=None, note="", via=""):
    shift = open_shift(user_id)
    if not shift:
        raise Problem("This person is not checked in.")
    at = at or clock.now()
    if at > clock.now():
        raise Problem("You cannot use a check-out time that is in the future.")
    if at <= clock.from_stamp(shift["started_at"]):
        raise Problem(f"The check-out time must be after the check-in time, {clock.local(shift['started_at']):%H:%M on %d %b}.")
    stamp = clock.to_stamp(at)

    # A back-dated check-out can land before a break or task began, so drop
    # whatever falls outside the shift and trim whatever crosses the end.
    run("DELETE FROM breaks WHERE shift_id = ? AND started_at >= ?", shift["id"], stamp)
    run("UPDATE breaks SET ended_at = ? WHERE shift_id = ? AND (ended_at IS NULL OR ended_at > ?)",
        stamp, shift["id"], stamp)
    run("DELETE FROM work_logs WHERE user_id = ? AND started_at >= ?", user_id, stamp)
    run("UPDATE work_logs SET ended_at = ? WHERE user_id = ? AND (ended_at IS NULL OR ended_at > ?)",
        stamp, user_id, stamp)

    run("UPDATE shifts SET ended_at = ?, out_by = ?, out_note = ?, out_via = ? WHERE id = ?",
        stamp, by, note, via, shift["id"])
    log(by, user_id, f"checked out at {clock.local(at):%H:%M}", note)


def start_break(user_id):
    shift = open_shift(user_id)
    if not shift:
        raise Problem("Check in before you start a break.")
    if open_break(shift["id"]):
        raise Problem("You are already on a break.")
    stop_task(user_id)
    run("INSERT INTO breaks (shift_id, started_at) VALUES (?, ?)",
        shift["id"], clock.to_stamp(clock.now()))


def end_break(user_id):
    shift = open_shift(user_id)
    pause = shift and open_break(shift["id"])
    if not pause:
        raise Problem("You are not on a break.")
    run("UPDATE breaks SET ended_at = ? WHERE id = ?", clock.to_stamp(clock.now()), pause["id"])


def own_task(task_id, user_id):
    task = one("SELECT * FROM tasks WHERE id = ? AND assigned_to = ?", task_id, user_id)
    if not task:
        raise Problem("This task is not on your list.")
    return task


def start_task(task_id, user_id):
    task = own_task(task_id, user_id)
    shift = open_shift(user_id)
    if not shift:
        raise Problem("Check in before you start the task.")
    if open_break(shift["id"]):
        raise Problem("End your break before you start the task.")
    if task["status"] == "done":
        raise Problem("This task is already finished.")
    stop_task(user_id)
    run("INSERT INTO work_logs (task_id, user_id, started_at) VALUES (?, ?, ?)",
        task_id, user_id, clock.to_stamp(clock.now()))
    run("UPDATE tasks SET status = 'doing' WHERE id = ?", task_id)


def stop_task(user_id):
    run("UPDATE work_logs SET ended_at = ? WHERE user_id = ? AND ended_at IS NULL",
        clock.to_stamp(clock.now()), user_id)


def finish_task(task_id, user_id):
    task = own_task(task_id, user_id)
    if task["status"] == "done":
        return
    stamp = clock.to_stamp(clock.now())
    run("UPDATE work_logs SET ended_at = ? WHERE task_id = ? AND ended_at IS NULL", stamp, task_id)
    run("UPDATE tasks SET status = 'done', finished_at = ? WHERE id = ?", stamp, task_id)
    log(user_id, user_id, f"finished “{task['title']}”")


def _length(row, until):
    end = clock.from_stamp(row["ended_at"]) if row["ended_at"] else until
    return (end - clock.from_stamp(row["started_at"])).total_seconds()


class Shift:
    """A shift row together with its breaks, ready for a template."""

    def __init__(self, row, breaks, workday):
        self.row = row
        self.breaks = breaks
        self.id = row["id"]
        self.user_id = row["user_id"]
        self.start = clock.local(row["started_at"])
        self.end = clock.local(row["ended_at"]) if row["ended_at"] else None
        self.day = self.start.date()
        self.forgotten = is_forgotten(row)
        self.on_break = self.end is None and any(b["ended_at"] is None for b in breaks)
        self.edited = bool(row["in_note"] or row["out_note"])
        self.notes = " / ".join(n for n in (row["in_note"], row["out_note"]) if n)
        self.workday = workday
        self.expected = datetime.combine(self.day, time.fromisoformat(row["starts_at"]), clock.zone())

    @property
    def break_seconds(self):
        return sum(_length(b, clock.now()) for b in self.breaks)

    @property
    def worked(self):
        # nobody worked 30 hours, they just forgot to check out
        if self.forgotten:
            return 0
        return max(0, _length(self.row, clock.now()) - self.break_seconds)


def load_shifts(first_day, last_day, user_id=None):
    start, _ = clock.day_bounds(first_day)
    _, end = clock.day_bounds(last_day)
    sql = """SELECT s.*, u.starts_at, u.workdays FROM shifts s JOIN users u ON u.id = s.user_id
             WHERE s.started_at >= ? AND s.started_at < ?"""
    args = [start, end]
    if user_id:
        sql += " AND s.user_id = ?"
        args.append(user_id)
    rows = all_rows(sql + " ORDER BY s.started_at", *args)

    breaks = {}
    for b in all_rows("""SELECT b.* FROM breaks b JOIN shifts s ON s.id = b.shift_id
                         WHERE s.started_at >= ? AND s.started_at < ? ORDER BY b.started_at""", start, end):
        breaks.setdefault(b["shift_id"], []).append(b)
    free = holidays.between(first_day, last_day)
    found = []
    for r in rows:
        day = clock.local(r["started_at"]).date()
        found.append(Shift(r, breaks.get(r["id"], []), holidays.works_on(r, day) and day not in free))
    return found


def shifts_on(day, user_id=None):
    """Shifts for one day. For today that includes a night shift still running."""
    if day != clock.today():
        return load_shifts(day, day, user_id)
    recent = load_shifts(day - timedelta(days=1), day, user_id)
    return [s for s in recent if s.day == day or (s.end is None and not s.forgotten)]


def by_day(shifts):
    days = {}
    for s in shifts:
        days.setdefault((s.user_id, s.day), []).append(s)
    return days


def minutes_late(day_shifts):
    """Only the first check-in of the day can be late, and never on a day off."""
    first = day_shifts[0]
    if not first.workday:
        return 0
    late = int((first.start - first.expected).total_seconds() // 60)
    return late if late > int(setting("grace_minutes")) else 0


def summary(user_id, first_day, last_day, shifts=None):
    if shifts is None:
        shifts = load_shifts(first_day, last_day, user_id)
    mine = [s for s in shifts if s.user_id == user_id]
    days = by_day(mine)
    return {
        "days": len(days),
        "worked": sum(s.worked for s in mine),
        "on_break": sum(s.break_seconds for s in mine if not s.forgotten),
        "late": sum(1 for d in days.values() if minutes_late(d)),
        "forgotten": sum(s.forgotten for s in mine),
    }
