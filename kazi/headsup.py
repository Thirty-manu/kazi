"""Plain rules that spot things an admin would want to know early."""
from datetime import timedelta

from . import attendance, clock, holidays, leave
from .db import all_rows, setting

LONG_WITHOUT_BREAK = 5 * 3600


def look(people):
    today = clock.today()
    start = today - timedelta(days=35)
    shifts = attendance.load_shifts(start, today)
    days = attendance.by_day(shifts)
    gone = leave.away(today, today)
    notes = []
    for p in people:
        first = p["name"].split()[0]
        notes += filter(None, (
            near_overtime(p, first, shifts, today),
            no_rest(p, first, days, today),
            late_pattern(p, first, days, today),
            no_break(p, first, shifts),
        ))
    names = {p["id"]: p["name"].split()[0] for p in people}
    for t in all_rows("SELECT * FROM tasks WHERE status != 'done' AND (urgent = 1 OR due_on < ?)", today.isoformat()):
        if t["assigned_to"] not in names:
            continue
        who = names[t["assigned_to"]]
        if t["assigned_to"] in gone:
            notes.append(f"{who} is on leave and has the task “{t['title']}”. You can give the task to a different person.")
        elif t["due_on"] and t["due_on"] < today.isoformat():
            notes.append(f"“{t['title']}” is late. The task is with {who}.")
    for day, name in holidays.between(today + timedelta(days=1), today + timedelta(days=3)).items():
        notes.append(f"{name} is on {day:%A}. The pay for work on that day is double.")
    return notes


def near_overtime(p, first, shifts, today):
    monday = today - timedelta(days=today.weekday())
    free = holidays.between(monday, today)
    worked = sum(s.worked for s in shifts if s.user_id == p["id"] and s.day >= monday
                 and s.day not in free and holidays.works_on(p, s.day)) / 3600
    limit = int(setting("week_hours"))
    if worked >= limit:
        return f"{first} worked more than {limit} hours this week and is now on overtime."
    if worked >= limit * 0.9:
        return f"{first} is {limit - worked:.0f} hours from overtime this week."
    return None


def no_rest(p, first, days, today):
    row = 0
    day = today if (p["id"], today) in days else today - timedelta(days=1)
    while (p["id"], day) in days:
        row += 1
        day -= timedelta(days=1)
    return f"{first} worked {row} days without a rest day. The law gives one rest day in each week." if row >= 7 else None


def late_pattern(p, first, days, today):
    for weekday in range(7):
        back = (today.weekday() - weekday) % 7
        seen = [days[(p["id"], d)] for d in (today - timedelta(days=back + 7 * n) for n in range(4))
                if (p["id"], d) in days]
        late = sum(bool(attendance.minutes_late(found)) for found in seen)
        if late >= 3:
            name = (today - timedelta(days=back)).strftime("%A")
            return f"{first} was late on {late} of the last {len(seen)} {name}s. Speak with {first} to find the cause."
    return None


def no_break(p, first, shifts):
    for s in shifts:
        if s.user_id == p["id"] and s.end is None and not s.forgotten and not s.breaks and s.worked > LONG_WITHOUT_BREAK:
            return f"{first} worked {clock.hours_minutes(s.worked)} without a break."
    return None
