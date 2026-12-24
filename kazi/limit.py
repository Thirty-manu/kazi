"""Slows down anyone guessing passwords, PINs or door codes."""
import time

from flask import request

MAX_TRIES = 5
LOCKED_FOR = 5 * 60

misses = {}


def visitor():
    """The visitor's own address, as passed on by whatever stands in front of Kazi."""
    return request.headers.get("X-Forwarded-For") or request.remote_addr


def _recent(key):
    return [t for t in misses.get(key, []) if time.time() - t < LOCKED_FOR]


def reached(key, allowed=MAX_TRIES):
    return len(_recent(key)) >= allowed


def miss(key):
    if len(misses) > 5000:
        for old in [k for k in misses if not _recent(k)]:
            del misses[old]
    misses[key] = _recent(key) + [time.time()]


def clear(key):
    misses.pop(key, None)
