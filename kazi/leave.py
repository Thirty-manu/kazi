from datetime import date, timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import clock, holidays
from .attendance import Problem
from .auth import needs
from .db import all_rows, get_db, log, one, run, setting

bp = Blueprint("leave", __name__)

# days allowed a year; annual comes from settings
KINDS = {
    "annual": ("Annual leave", None),
    "sick": ("Sick leave", 14),
    "maternity": ("Maternity leave", 90),
    "paternity": ("Paternity leave", 14),
    "compassionate": ("Compassionate leave", None),
}


def days_between(first, last):
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def count_days(person, kind, first, last):
    """Annual leave only uses up working days. The rest run on calendar days."""
    if kind != "annual":
        return (last - first).days + 1
    free = holidays.between(first, last)
    return sum(1 for d in days_between(first, last) if holidays.works_on(person, d) and d not in free)


def used(person, kind, year):
    total = 0
    for row in all_rows("SELECT * FROM leaves WHERE user_id = ? AND kind = ? AND status = 'approved'",
                        person["id"], kind):
        first = max(date.fromisoformat(row["first_day"]), date(year, 1, 1))
        last = min(date.fromisoformat(row["last_day"]), date(year, 12, 31))
        if first <= last:
            total += count_days(person, kind, first, last)
    return total


def allowance(kind):
    return int(setting("annual_leave")) if kind == "annual" else KINDS[kind][1]


def away(first, last):
    """{user_id: {days they're on approved leave}}"""
    found = {}
    for row in all_rows("SELECT * FROM leaves WHERE status = 'approved' AND first_day <= ? AND last_day >= ?",
                        last.isoformat(), first.isoformat()):
        start = max(first, date.fromisoformat(row["first_day"]))
        end = min(last, date.fromisoformat(row["last_day"]))
        found.setdefault(row["user_id"], set()).update(days_between(start, end))
    return found


def describe(row, person):
    first, last = date.fromisoformat(row["first_day"]), date.fromisoformat(row["last_day"])
    return {**dict(row), "first": first, "last": last, "name": KINDS[row["kind"]][0],
            "days": count_days(person, row["kind"], first, last)}


@bp.route("/me/leave", methods=["GET", "POST"])
@needs("employee")
def mine():
    if request.method == "POST":
        try:
            ask()
            get_db().commit()
            flash("Your request is sent.")
        except Problem as problem:
            get_db().rollback()
            flash(str(problem), "error")
        return redirect(url_for("leave.mine"))
    today = clock.today()
    rows = all_rows("SELECT * FROM leaves WHERE user_id = ? ORDER BY first_day DESC", g.user["id"])
    coming = holidays.between(today, today + timedelta(days=120))
    return render_template("me_leave.html", kinds=KINDS, rows=[describe(r, g.user) for r in rows],
                           left=allowance("annual") - used(g.user, "annual", today.year), coming=coming)


def ask():
    kind = request.form.get("kind")
    first = clock.parse_day(request.form.get("first_day"))
    last = clock.parse_day(request.form.get("last_day"))
    if kind not in KINDS or not first or not last:
        raise Problem("Select the type of leave and the two dates.")
    if last < first:
        raise Problem("The last day is before the first day.")
    if (last - first).days > 120:
        raise Problem("This is more than 120 days. Make sure that the dates are correct.")
    if count_days(g.user, kind, first, last) == 0:
        raise Problem("These days are not working days for you.")
    if one("""SELECT 1 FROM leaves WHERE user_id = ? AND status != 'declined'
              AND first_day <= ? AND last_day >= ?""", g.user["id"], last.isoformat(), first.isoformat()):
        raise Problem("You already have leave on some of those days.")
    run("""INSERT INTO leaves (user_id, kind, first_day, last_day, note, created_at) VALUES (?, ?, ?, ?, ?, ?)""",
        g.user["id"], kind, first.isoformat(), last.isoformat(),
        request.form.get("note", "").strip()[:200], clock.to_stamp(clock.now()))


@bp.post("/me/leave/<int:leave_id>/cancel")
@needs("employee")
def cancel(leave_id):
    gone = run("DELETE FROM leaves WHERE id = ? AND user_id = ? AND status = 'pending'", leave_id, g.user["id"])
    get_db().commit()
    if gone.rowcount:
        flash("The request is cancelled.")
    else:
        flash("You can cancel a request only before your admin answers it.", "error")
    return redirect(url_for("leave.mine"))


@bp.get("/admin/leave")
@needs("admin")
def requests():
    people = {p["id"]: p for p in all_rows("SELECT * FROM users WHERE role = 'employee'")}
    year = clock.today().year
    rows = []
    for r in all_rows("SELECT * FROM leaves ORDER BY status != 'pending', first_day DESC LIMIT 200"):
        person = people[r["user_id"]]
        item = describe(r, person)
        limit = allowance(r["kind"])
        item["person"] = person
        item["left"] = limit - used(person, r["kind"], year) if limit else None
        rows.append(item)
    return render_template("admin/leave.html", waiting=[r for r in rows if r["status"] == "pending"],
                           decided=[r for r in rows if r["status"] != "pending"])


@bp.post("/admin/leave/<int:leave_id>/<answer>")
@needs("admin")
def decide(leave_id, answer):
    row = one("SELECT l.*, u.name FROM leaves l JOIN users u ON u.id = l.user_id WHERE l.id = ?", leave_id)
    if not row or answer not in ("approved", "declined"):
        abort(404)
    run("UPDATE leaves SET status = ?, decided_by = ? WHERE id = ?", answer, g.user["id"], leave_id)
    log(g.user["id"], row["user_id"], f"leave {answer}, {row['first_day']} to {row['last_day']}")
    get_db().commit()
    flash(f"Leave {answer} for {row['name']}.")
    return redirect(url_for("leave.requests"))
