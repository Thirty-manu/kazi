"""What an employee sees."""
import json
from datetime import datetime, timedelta, timezone

from flask import Blueprint, Response, flash, g, jsonify, redirect, render_template, request, url_for

from . import attendance, clock, door, holidays, pay, team
from .attendance import Problem
from .auth import needs
from .db import all_rows, get_db, one, setting
from .strip import Window

bp = Blueprint("me", __name__, url_prefix="/me")

TASKS_WITH_TIME = """
    SELECT t.*, u.name AS person,
           COALESCE(SUM(strftime('%s', COALESCE(w.ended_at, ?)) - strftime('%s', w.started_at)), 0) AS seconds,
           MAX(w.id IS NOT NULL AND w.ended_at IS NULL) AS running
    FROM tasks t JOIN users u ON u.id = t.assigned_to
    LEFT JOIN work_logs w ON w.task_id = t.id
"""


@bp.get("")
@needs("employee")
def day():
    me = g.user["id"]
    today = clock.today()
    shifts = attendance.shifts_on(today, me)
    current = attendance.open_shift(me)
    forgotten = current if current and attendance.is_forgotten(current) else None
    late = attendance.minutes_late(shifts) if shifts else 0
    window = Window(today, shifts)
    tasks = all_rows(TASKS_WITH_TIME + """
        WHERE t.assigned_to = ? AND (t.status != 'done' OR t.finished_at >= ?)
        GROUP BY t.id
        ORDER BY t.status = 'done', running DESC, t.urgent DESC, t.due_on IS NULL, t.due_on, t.id""",
        clock.to_stamp(clock.now()), me, clock.day_bounds(today)[0])

    state = "out"
    if forgotten:
        state = "forgotten"
    elif current:
        state = "break" if attendance.open_break(current["id"]) else "in"

    return render_template(
        "me_day.html", state=state, shifts=shifts, late=late, window=window,
        bars=window.bars(shifts, late), tasks=tasks,
        since=clock.local(current["started_at"]) if current else None,
        worked=sum(s.worked for s in shifts),
        week=attendance.summary(me, today - timedelta(days=today.weekday()), today),
        need_door=door.must_scan(g.user), holiday=holidays.between(today, today).get(today),
        streak=team.streak(g.user), rollcall=team.rollcall_waiting_for(me),
        vibe_open=not one("SELECT 1 FROM vibe_given WHERE user_id = ? AND day = ?", me, today.isoformat()))


@bp.post("/clock/<action>")
@needs("employee")
def clock_action(action):
    me = g.user["id"]
    via = "door" if setting("door_on") == "1" and g.user["works_at"] == "site" else ""
    try:
        if action in ("in", "out") and door.must_scan(g.user):
            raise Problem("Scan the code at the door before you check in or check out.")
        if action == "in":
            attendance.check_in(me, me, via=via)
            flash("You are checked in.")
        elif action == "out":
            current = attendance.open_shift(me)
            if current and attendance.is_forgotten(current):
                raise Problem("Write the time when you left before you continue.")
            attendance.check_out(me, me, via=via)
            flash("You are checked out.")
        elif action == "break":
            attendance.start_break(me)
        elif action == "resume":
            attendance.end_break(me)
        elif action == "forgot":
            if not request.form.get("at"):
                raise Problem("Select the time when you left.")
            attendance.check_out(me, me, clock.parse_form_time(request.form["at"]),
                                 "The employee did not check out and added this time later")
            flash("The time is saved. Your admin can see that you added it later.")
        get_db().commit()
    except (Problem, ValueError) as problem:
        get_db().rollback()
        flash(str(problem), "error")
    return redirect(url_for("me.day"))


@bp.post("/tasks/<int:task_id>/<action>")
@needs("employee")
def task_action(task_id, action):
    try:
        if action == "start":
            attendance.start_task(task_id, g.user["id"])
        elif action == "pause":
            attendance.own_task(task_id, g.user["id"])
            attendance.stop_task(g.user["id"])
        elif action == "finish":
            attendance.finish_task(task_id, g.user["id"])
            flash("The task is finished.")
        get_db().commit()
    except Problem as problem:
        get_db().rollback()
        flash(str(problem), "error")
    return redirect(url_for("me.day"))


@bp.get("/history")
@needs("employee")
def history():
    today = clock.today()
    first = today - timedelta(days=29)
    shifts = attendance.load_shifts(first, today, g.user["id"])
    month = today.replace(day=1)
    return render_template("me_history.html", rows=timesheet(shifts), month=month,
                           earned=pay.earnings(g.user, month, today),
                           total=attendance.summary(g.user["id"], first, today, shifts))


def timesheet(shifts):
    """Newest day first, each with its own strip."""
    rows = []
    for (_, day), found in reversed(attendance.by_day(shifts).items()):
        late = attendance.minutes_late(found)
        window = Window(day, found)
        rows.append({"day": day, "shifts": found, "late": late, "window": window,
                     "bars": window.bars(found, late), "worked": sum(s.worked for s in found)})
    return rows


@bp.post("/sync")
@needs("employee")
def sync():
    """Takes check-ins a phone saved while it had no connection."""
    me = g.user["id"]
    try:
        punches = json.loads(request.form.get("punches", "[]"))[:20]
        punches = sorted((datetime.fromtimestamp(int(p["at"]), timezone.utc), p["kind"]) for p in punches)
    except (ValueError, KeyError, TypeError, OverflowError, OSError):
        return jsonify(error="unreadable"), 400
    if setting("door_on") == "1" and g.user["works_at"] == "site":
        flash("You must check in at the door. Kazi did not use the times from your phone.", "error")
        return jsonify(ok=True)
    for at, kind in punches:
        try:
            if clock.now() - at > attendance.FORGOTTEN_AFTER:
                raise Problem("A saved time is too old. Ask your admin to add it.")
            act = {"in": attendance.check_in, "out": attendance.check_out}.get(kind)
            if act:
                act(me, me, at, "The phone kept this time while it was offline", "offline")
                get_db().commit()
                flash(f"Your check-{kind} time, {clock.local(at):%H:%M}, is now in Kazi. The phone kept it while you were offline.")
        except Problem as problem:
            get_db().rollback()
            flash(str(problem), "error")
    return jsonify(ok=True)


@bp.get("/data.json")
@needs("employee")
def my_data():
    """Everything held about one person, for the right of access in the Data Protection Act."""
    me = g.user["id"]
    hidden = {"password_hash", "pin_hash", "session_no"}
    data = {"account": {k: g.user[k] for k in g.user.keys() if k not in hidden}}
    for name, sql in {
        "shifts": "SELECT * FROM shifts WHERE user_id = ?",
        "breaks": "SELECT b.* FROM breaks b JOIN shifts s ON s.id = b.shift_id WHERE s.user_id = ?",
        "tasks": "SELECT * FROM tasks WHERE assigned_to = ?",
        "time_on_tasks": "SELECT * FROM work_logs WHERE user_id = ?",
        "leave": "SELECT * FROM leaves WHERE user_id = ?",
        "shout_outs_received": "SELECT message, created_at FROM shouts WHERE to_id = ?",
        "shout_outs_sent": "SELECT message, created_at FROM shouts WHERE from_id = ?",
        "roll_calls": "SELECT * FROM rollcall_people WHERE user_id = ?",
        "activity": "SELECT what, note, created_at FROM activity WHERE subject_id = ?",
    }.items():
        data[name] = [dict(r) for r in all_rows(sql, me)]
    return Response(json.dumps(data, indent=2, ensure_ascii=False), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=my-kazi-data.json"})
