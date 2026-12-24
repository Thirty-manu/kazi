"""The people side: shout-outs, the mood check, streaks and roll calls."""
import sqlite3
from datetime import timedelta

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from . import attendance, clock, holidays, leave
from .auth import needs
from .db import all_rows, get_db, log, one, run

bp = Blueprint("team", __name__)

MOODS = {1: "I have stress", 2: "Not bad", 3: "Good", 4: "Very good"}
FEWEST_ANSWERS = 4


@bp.route("/team", methods=["GET", "POST"])
@needs("admin", "employee")
def wall():
    if request.method == "POST":
        message = request.form.get("message", "").strip()[:240]
        to = one("SELECT * FROM users WHERE id = ? AND active = 1", request.form.get("to_id"))
        if not message or not to:
            flash("Select a person and write a message.", "error")
        elif to["id"] == g.user["id"]:
            flash("You cannot give a shout-out to yourself.", "error")
        else:
            run("INSERT INTO shouts (from_id, to_id, message, created_at) VALUES (?, ?, ?, ?)",
                g.user["id"], to["id"], message, clock.to_stamp(clock.now()))
            get_db().commit()
            flash("Shout-out posted.")
        return redirect(url_for("team.wall"))
    shouts = all_rows("""SELECT s.*, a.name AS sender, b.name AS receiver FROM shouts s
                         JOIN users a ON a.id = s.from_id JOIN users b ON b.id = s.to_id
                         ORDER BY s.id DESC LIMIT 50""")
    people = all_rows("SELECT id, name FROM users WHERE active = 1 AND id != ? ORDER BY name", g.user["id"])
    today = clock.today()
    gone = leave.away(today, today)
    # everyone can see who's away, only admins can see why
    return render_template("team.html", shouts=shouts, people=people,
                           gone=[p["name"] for p in people if p["id"] in gone],
                           coming=list(holidays.between(today, today + timedelta(days=90)).items())[:3])


@bp.post("/team/<int:shout_id>/delete")
@needs("admin", "employee")
def delete_shout(shout_id):
    shout = one("SELECT * FROM shouts WHERE id = ?", shout_id) or abort(404)
    if g.user["role"] != "admin" and g.user["id"] not in (shout["from_id"], shout["to_id"]):
        abort(403)
    run("DELETE FROM shouts WHERE id = ?", shout_id)
    get_db().commit()
    return redirect(url_for("team.wall"))


@bp.post("/me/vibe/<int:mood>")
@needs("employee")
def vibe(mood):
    if mood not in MOODS:
        abort(404)
    today = clock.today().isoformat()
    first = run("INSERT OR IGNORE INTO vibe_given VALUES (?, ?)", g.user["id"], today).rowcount
    if first:
        run("INSERT INTO vibes VALUES (?, ?, 1) ON CONFLICT (day, mood) DO UPDATE SET total = total + 1", today, mood)
        flash("Thank you. No person can see which answer is yours.")
    get_db().commit()
    return redirect(url_for("me.day"))


def mood_last_week():
    """Last full week only, and only with enough answers to hide in."""
    today = clock.today()
    monday = today - timedelta(days=today.weekday() + 7)
    rows = all_rows("SELECT mood, SUM(total) AS n FROM vibes WHERE day BETWEEN ? AND ? GROUP BY mood",
                    monday.isoformat(), (monday + timedelta(days=6)).isoformat())
    total = sum(r["n"] for r in rows)
    if total < FEWEST_ANSWERS:
        return None
    counts = {r["mood"]: r["n"] for r in rows}
    return {"total": total, "parts": [(MOODS[m], counts.get(m, 0), round(counts.get(m, 0) / total * 100))
                                      for m in sorted(MOODS, reverse=True)]}


def streak(person):
    """Days in a row on time. Leave, holidays and rest days don't break it."""
    today = clock.today()
    start = today - timedelta(days=120)
    shifts = attendance.by_day(attendance.load_shifts(start, today, person["id"]))
    free = holidays.between(start, today)
    gone = leave.away(start, today).get(person["id"], set())
    count, day = 0, today
    while day >= start:
        found = shifts.get((person["id"], day))
        expected = holidays.works_on(person, day) and day not in free and day not in gone
        if found and expected:
            if attendance.minutes_late(found):
                break
            count += 1
        elif expected and day != today:
            break
        day -= timedelta(days=1)
    return count


def open_rollcall():
    return one("SELECT * FROM rollcalls WHERE ended_at IS NULL")


def rollcall_waiting_for(user_id):
    return one("""SELECT r.* FROM rollcalls r JOIN rollcall_people p ON p.rollcall_id = r.id
                  WHERE r.ended_at IS NULL AND p.user_id = ? AND p.safe_at IS NULL""", user_id)


@bp.get("/me/alert")
@needs("employee")
def alert():
    return jsonify(rollcall=bool(rollcall_waiting_for(g.user["id"])))


def mark_safe(rollcall_id, user_id):
    run("UPDATE rollcall_people SET safe_at = ? WHERE rollcall_id = ? AND user_id = ? AND safe_at IS NULL",
        clock.to_stamp(clock.now()), rollcall_id, user_id)


@bp.post("/me/safe")
@needs("employee")
def safe():
    current = open_rollcall()
    if current:
        mark_safe(current["id"], g.user["id"])
        get_db().commit()
        flash("Your admin can now see that you are safe.")
    return redirect(url_for("me.day"))


@bp.route("/admin/rollcall", methods=["GET", "POST"])
@needs("admin")
def rollcall():
    if request.method == "POST":
        reason = request.form.get("reason", "").strip()[:200]
        if not reason:
            flash("Write what the problem is.", "error")
            return redirect(url_for("admin.board"))
        here = [r["user_id"] for r in all_rows("SELECT * FROM shifts WHERE ended_at IS NULL")
                if not attendance.is_forgotten(r)]
        if not here:
            flash("There are no people at work now, so a roll call is not necessary.", "error")
            return redirect(url_for("admin.board"))
        try:
            new = run("INSERT INTO rollcalls (reason, started_at) VALUES (?, ?)", reason, clock.to_stamp(clock.now()))
            for user_id in here:
                run("INSERT INTO rollcall_people (rollcall_id, user_id) VALUES (?, ?)", new.lastrowid, user_id)
            log(g.user["id"], g.user["id"], "started a roll call", reason)
            get_db().commit()
        except sqlite3.IntegrityError:
            get_db().rollback()  # someone else started one a moment ago
        return redirect(url_for("team.rollcall"))
    current = one("SELECT * FROM rollcalls ORDER BY id DESC LIMIT 1")
    people = all_rows("""SELECT u.id, u.name, u.phone, p.safe_at FROM rollcall_people p JOIN users u ON u.id = p.user_id
                         WHERE p.rollcall_id = ? ORDER BY p.safe_at IS NOT NULL, u.name""",
                      current["id"]) if current else []
    page = "admin/_rollcall.html" if request.args.get("part") else "admin/rollcall.html"
    return render_template(page, call=current, people=people, missing=sum(p["safe_at"] is None for p in people))


@bp.post("/admin/rollcall/safe/<int:user_id>")
@needs("admin")
def someone_safe(user_id):
    current = open_rollcall()
    if current:
        mark_safe(current["id"], user_id)
        get_db().commit()
    return redirect(url_for("team.rollcall"))


@bp.post("/admin/rollcall/end")
@needs("admin")
def end_rollcall():
    current = open_rollcall()
    if current:
        run("UPDATE rollcalls SET ended_at = ? WHERE id = ?", clock.to_stamp(clock.now()), current["id"])
        log(g.user["id"], g.user["id"], "ended the roll call", current["reason"])
        get_db().commit()
        flash("Roll call ended.")
    return redirect(url_for("team.rollcall"))
