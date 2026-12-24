"""Every business that registers gets a database file of its own.

Nothing is shared between them, so a mistake in a query can't show one
business the staff of another. The small list kept here only knows which
email belongs to which file. On a laptop there is one business and no list.
"""
import sqlite3
from pathlib import Path

from flask import current_app

FIRST = 1
MOST_COMPANIES = 300
MOST_AN_HOUR = 40
MOST_PEOPLE = 50


class Full(Exception):
    pass


def _beside(suffix):
    first = Path(current_app.config["DATABASE"])
    return first.with_name(first.stem + suffix)


def path(company):
    if company == FIRST:
        return Path(current_app.config["DATABASE"])
    return _beside("-companies") / f"{int(company)}.db"


def _list():
    con = sqlite3.connect(_beside("-list.db"), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def prepare(first_name, first_emails):
    _beside("-companies").mkdir(mode=0o700, exist_ok=True)
    con = _list()
    con.executescript("""
        CREATE TABLE IF NOT EXISTS companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS logins (
            email TEXT PRIMARY KEY COLLATE NOCASE,
            company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE
        );
    """)
    with con:
        con.execute("INSERT OR IGNORE INTO companies (id, name) VALUES (?, ?)", (FIRST, first_name))
        con.executemany("INSERT OR IGNORE INTO logins VALUES (?, ?)", [(e, FIRST) for e in first_emails])
    con.close()


def _ask(sql, *args):
    con = _list()
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _change(sql, *args):
    con = _list()
    try:
        with con:
            con.execute(sql, args)
    finally:
        con.close()


def everyone():
    return _ask("""SELECT c.*, COUNT(l.email) AS logins FROM companies c
                   LEFT JOIN logins l ON l.company_id = c.id GROUP BY c.id ORDER BY c.id""")


def exists(company):
    return isinstance(company, int) and bool(_ask("SELECT 1 FROM companies WHERE id = ?", company)) and path(company).exists()


def of(email):
    found = _ask("SELECT company_id FROM logins WHERE email = ?", email)
    return found[0]["company_id"] if found else None


def claim(email, company):
    """Raises sqlite3.IntegrityError when someone else has the email."""
    if of(email) != company:
        _change("INSERT INTO logins VALUES (?, ?)", email, company)


def release(email, company):
    _change("DELETE FROM logins WHERE email = ? AND company_id = ?", email, company)


def add(name, email):
    con = _list()
    try:
        with con:
            total = con.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
            lately = con.execute("""SELECT COUNT(*) FROM companies
                                    WHERE created_at > datetime('now', '-1 hour')""").fetchone()[0]
            if total >= MOST_COMPANIES or lately >= MOST_AN_HOUR:
                raise Full
            company = con.execute("INSERT INTO companies (name) VALUES (?)", (name,)).lastrowid
            con.execute("INSERT INTO logins VALUES (?, ?)", (email, company))
        return company
    finally:
        con.close()


def remove(company):
    assert company != FIRST
    _change("DELETE FROM companies WHERE id = ?", company)
    for end in ("", "-journal"):
        Path(str(path(company)) + end).unlink(missing_ok=True)
