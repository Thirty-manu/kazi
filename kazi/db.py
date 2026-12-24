import secrets
import sqlite3

from flask import current_app, g

from . import clock

DEFAULTS = {
    "company": "My company",
    "grace_minutes": "10",
    "week_hours": "52",
    "annual_leave": "21",
    "door_on": "0",
    "ussd_on": "0",
    "contact_phone": "",
}

# columns that came after the first version
ADDED = {
    "users": {
        "phone": "TEXT NOT NULL DEFAULT ''",
        "workdays": "TEXT NOT NULL DEFAULT '123456'",
        "works_at": "TEXT NOT NULL DEFAULT 'site'",
        "hourly_rate": "INTEGER",
        "pin_hash": "TEXT NOT NULL DEFAULT ''",
        "lang": "TEXT NOT NULL DEFAULT 'en'",
        "theme": "TEXT NOT NULL DEFAULT 'auto'",
    },
    "shifts": {
        "in_via": "TEXT NOT NULL DEFAULT ''",
        "out_via": "TEXT NOT NULL DEFAULT ''",
    },
}


def connect(path):
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_error=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def prepare(app):
    con = connect(app.config["DATABASE"])
    # WAL needs a local disk, and online hosts often use a shared one
    con.execute(f"PRAGMA journal_mode = {'DELETE' if app.config['ONLINE'] else 'WAL'}")
    with app.open_resource("schema.sql", "r") as f:
        con.executescript(f.read())
    for table, columns in ADDED.items():
        have = {row["name"] for row in con.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    con.commit()
    con.close()


def all_rows(sql, *args):
    return get_db().execute(sql, args).fetchall()


def one(sql, *args):
    return get_db().execute(sql, args).fetchone()


def run(sql, *args):
    return get_db().execute(sql, args)


def setting(name):
    row = one("SELECT value FROM settings WHERE name = ?", name)
    return row["value"] if row else DEFAULTS[name]


def secret_setting(name):
    """A random value made the first time it's asked for, used in private links."""
    row = one("SELECT value FROM settings WHERE name = ?", name)
    if row:
        return row["value"]
    value = secrets.token_urlsafe(18)
    save_setting(name, value)
    get_db().commit()
    return value


def save_setting(name, value):
    run("INSERT INTO settings VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value",
        name, value)


def log(actor_id, subject_id, what, note=""):
    run("INSERT INTO activity (actor_id, subject_id, what, note, created_at) VALUES (?, ?, ?, ?, ?)",
        actor_id, subject_id, what, note, clock.to_stamp(clock.now()))
