"""Reads one-line tasks such as "Brian fix the router by Friday urgent"."""
import re
from datetime import timedelta

from .attendance import Problem

WEEKDAYS = {}
for number, names in enumerate([
    "monday mon jumatatu", "tuesday tue jumanne", "wednesday wed jumatano", "thursday thu alhamisi",
    "friday fri ijumaa", "saturday sat jumamosi", "sunday sun jumapili",
]):
    WEEKDAYS.update(dict.fromkeys(names.split(), number))

SOON = {"today": 0, "leo": 0, "tomorrow": 1, "kesho": 1}
WHEN = re.compile(r"\b(?:by |on |before |kabla ya )?(" + "|".join([*SOON, *WEEKDAYS]) + r")\b", re.I)
URGENT = re.compile(r"\b(urgent|asap|haraka)\b|!+", re.I)


def read(text, people, today):
    names = {}
    for p in people:
        for part in {p["name"].lower(), p["name"].lower().split()[0]}:
            names.setdefault(part, []).append(p)
    found = None
    for name in sorted(names, key=len, reverse=True):
        spot = re.search(rf"\b{re.escape(name)}\b", text, re.I)
        if spot:
            if len(names[name]) > 1:
                raise Problem(f"More than one person has the name {name.title()}. Use the full name.")
            found = names[name][0]
            text = text[:spot.start()] + text[spot.end():]
            break
    if not found:
        raise Problem("Start with the name of an employee. For example: “Brian fix the router by Friday”.")

    urgent = bool(URGENT.search(text))
    text = URGENT.sub("", text)
    due = None
    dates = list(WHEN.finditer(text))
    if dates:
        when = dates[-1]
        word = when[1].lower()
        ahead = SOON[word] if word in SOON else (WEEKDAYS[word] - today.weekday()) % 7
        due = today + timedelta(days=ahead)
        text = text[:when.start()] + text[when.end():]
    title = re.sub(r"\s+", " ", text).strip(" ,.:;-")
    title = re.sub(r"^(to|please|should)\s+", "", title, flags=re.I)
    if not title:
        raise Problem("After the name, write what the person must do.")
    return found, title[:1].upper() + title[1:120], due, urgent
