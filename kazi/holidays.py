"""Kenyan public holidays, worked out for any year.

Idd-ul-Fitr and Idd-ul-Adha follow the moon and are only fixed when the
Gazette notice comes out, so an admin adds those by hand. Same for one-off
holidays.
"""
from datetime import date, timedelta

from .db import all_rows

FIXED = [
    (1, 1, "New Year's Day"),
    (5, 1, "Labour Day"),
    (6, 1, "Madaraka Day"),
    (10, 10, "Mazingira Day"),
    (10, 20, "Mashujaa Day"),
    (12, 12, "Jamhuri Day"),
    (12, 25, "Christmas Day"),
    (12, 26, "Boxing Day"),
]


def easter(year):
    # Butcher's method for the Gregorian calendar
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def kenyan(year):
    sunday = easter(year)
    found = {date(year, m, d): name for m, d, name in FIXED}
    found[sunday - timedelta(days=2)] = "Good Friday"
    found[sunday + timedelta(days=1)] = "Easter Monday"
    # one that lands on a Sunday moves to the next day that isn't a holiday already
    for day in sorted(d for d in found if d.weekday() == 6):
        name = found.pop(day)
        while day in found or day.weekday() == 6:
            day += timedelta(days=1)
        found[day] = name
    return found


def between(first, last):
    found = {}
    for year in range(first.year, last.year + 1):
        found.update(kenyan(year))
    found.update({date.fromisoformat(r["day"]): r["name"] for r in all_rows("SELECT * FROM holidays")})
    return {day: name for day, name in sorted(found.items()) if first <= day <= last}


def works_on(person, day):
    return str(day.isoweekday()) in person["workdays"]
