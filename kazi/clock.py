"""Time helpers. The database speaks UTC, people speak Nairobi time."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import current_app

STAMP = "%Y-%m-%d %H:%M:%S"


def zone():
    return ZoneInfo(current_app.config["TIMEZONE"])


def now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def to_stamp(moment):
    return moment.astimezone(timezone.utc).strftime(STAMP)


def from_stamp(text):
    return datetime.strptime(text, STAMP).replace(tzinfo=timezone.utc)


def local(moment):
    if isinstance(moment, str):
        moment = from_stamp(moment)
    return moment.astimezone(zone())


def today():
    return local(now()).date()


def day_bounds(day):
    start = datetime.combine(day, time.min, zone())
    end = datetime.combine(day + timedelta(days=1), time.min, zone())
    return to_stamp(start), to_stamp(end)


def parse_day(text, fallback=None):
    try:
        return date.fromisoformat(text or "")
    except ValueError:
        return fallback


def parse_form_time(text):
    """Read a datetime-local input. Blank means right now."""
    if not text:
        return now()
    try:
        moment = datetime.fromisoformat(text).replace(tzinfo=zone())
    except ValueError:
        raise ValueError("This time is not correct. Select the time again.")
    # the picker stops at minutes, so "this minute" means now
    if timedelta(0) <= now() - moment < timedelta(minutes=1):
        return now()
    return moment


def hours_minutes(seconds):
    minutes = int(seconds) // 60
    return f"{minutes // 60}h {minutes % 60:02d}m"
