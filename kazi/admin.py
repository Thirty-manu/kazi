import csv
import io
import secrets
import sqlite3
from datetime import time, timedelta
from urllib.parse import quote

from flask import (Blueprint, Response, abort, current_app, flash, g, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import attendance, clock, companies, headsup, holidays, leave, quick, team
from .attendance import Problem
from .auth import add_user, needs
from .db import all_rows, get_db, log, one, run, save_setting, secret_setting, setting, use
from .door import tidy_phone
from .me import TASKS_WITH_TIME, timesheet
from .shared import employees, plain
from .strip import Window

bp = Blueprint("admin", __name__, url_prefix="/admin")

# the order people appear on the board
STATES = {
    "forgotten": "Did not check out",
    "in": "At work",
    "break": "On break",
    "missing": "Not at work yet",
    "absent": "Absent",
    "out": "Left for today",
    "leave": "On leave",
    "off": "Day off",
}


def find_employee(user_id):
    person = one("SELECT * FROM users WHERE id = ? AND role = 'employee'", user_id)
    return person or abort(404)


def board_data(day):
    is_today = day == clock.today()
    shifts = attendance.shifts_on(day)
    window = Window(day, shifts)
    holiday = holidays.between(day, day).get(day)
    gone = leave.away(day, day)
    left_open = {r["user_id"]: r for r in all_rows("SELECT * FROM shifts WHERE ended_at IS NULL")} if is_today else {}
    working_on = {r["user_id"]: r["title"] for r in all_rows(
        """SELECT w.user_id, t.title FROM work_logs w JOIN tasks t ON t.id = w.task_id
           WHERE w.ended_at IS NULL""")} if is_today else {}

    rows = []
    for person in employees():
        found = [s for s in shifts if s.user_id == person["id"]]
        late = attendance.minutes_late(found) if found else 0
        still_open = left_open.get(person["id"]) if is_today else next(
            (s.row for s in found if s.end is None), None)
        if still_open and attendance.is_forgotten(still_open):
            state = "forgotten"
        elif still_open:
            state = "break" if attendance.open_break(still_open["id"]) else "in"
        elif found:
            state = "out"
        elif person["id"] in gone:
            state = "leave"
        elif holiday or not holidays.works_on(person, day):
            state = "off"
        else:
            state = "missing" if is_today else "absent"
        rows.append({
            "person": person, "state": state, "late": late,
            "arrived": found[0].start if found else None,
            "left": found[-1].end if found else None,
            "since": clock.local(still_open["started_at"]) if still_open else None,
            "worked": sum(s.worked for s in found),
            "edited": next((s.notes for s in found if s.edited), ""),
            "bars": window.bars(found, late),
            "task": working_on.get(person["id"]),
        })
    order = list(STATES)
    rows.sort(key=lambda r: (order.index(r["state"]), r["person"]["name"]))
    counts = {s: sum(r["state"] == s for r in rows) for s in STATES}
    return dict(rows=rows, window=window, counts=counts, day=day, is_today=is_today, states=STATES, holiday=holiday,
                late_count=sum(bool(r["late"]) for r in rows))


@bp.get("")
@needs("admin")
def board():
    today = clock.today()
    day = min(clock.parse_day(request.args.get("day"), today), today)
    page = "admin/_board.html" if request.args.get("part") else "admin/board.html"
    data = board_data(day)
    extra = {}
    if page == "admin/board.html" and data["is_today"]:
        counts = data["counts"]
        extra = {"notes": headsup.look(employees()), "waiting": one(
                     "SELECT COUNT(*) AS n FROM leaves WHERE status = 'pending'")["n"],
                 "rollcall": team.open_rollcall(),
                 "whatsapp": "https://wa.me/?text=" + quote(
                     f"*{setting('company')}*, {day:%A} {day.day} {day:%B}\n"
                     f"Here now: {counts['in'] + counts['break']}\nNot in yet: {counts['missing']}\n"
                     f"Late: {data['late_count']}\nOn leave: {counts['leave']}")}
    return render_template(page, **data, **extra, yesterday=day - timedelta(days=1),
                           tomorrow=day + timedelta(days=1))


@bp.post("/clock/<int:user_id>/<action>")
@needs("admin")
def clock_someone(user_id, action):
    person = find_employee(user_id)
    note = request.form.get("note", "").strip()
    try:
        if not note:
            raise Problem("Write a reason. Kazi keeps the reason with the time.")
        at = clock.parse_form_time(request.form.get("at"))
        if action == "in":
            if not person["active"]:
                raise Problem("This account is switched off.")
            attendance.check_in(user_id, g.user["id"], at, note)
            flash(f"Checked in {person['name']}.")
        elif action == "out":
            attendance.check_out(user_id, g.user["id"], at, note)
            flash(f"Checked out {person['name']}.")
        else:
            abort(404)
        get_db().commit()
    except (Problem, ValueError) as problem:
        get_db().rollback()
        flash(str(problem), "error")
    return redirect(url_for("admin.board"))


@bp.post("/clock/everyone-out")
@needs("admin")
def everyone_out():
    note = request.form.get("note", "").strip()
    if not note:
        flash("Write a reason. Kazi keeps the reason with the time.", "error")
        return redirect(url_for("admin.board"))
    # shifts left open from another day need their real time, not this one
    here = [r for r in all_rows("SELECT * FROM shifts WHERE ended_at IS NULL") if not attendance.is_forgotten(r)]
    for shift in here:
        attendance.check_out(shift["user_id"], g.user["id"], note=note)
    get_db().commit()
    flash(f"Checked out {len(here)} {'person' if len(here) == 1 else 'people'}.")
    return redirect(url_for("admin.board"))


@bp.get("/tasks")
@needs("admin")
def tasks():
    show = "done" if request.args.get("show") == "done" else "open"
    where = "t.status = 'done'" if show == "done" else "t.status != 'done'"
    order = "t.finished_at DESC" if show == "done" else "running DESC, t.urgent DESC, t.due_on IS NULL, t.due_on, t.id"
    rows = all_rows(f"{TASKS_WITH_TIME} WHERE {where} GROUP BY t.id ORDER BY {order} LIMIT 200",
                    clock.to_stamp(clock.now()))
    phones = {p["id"]: p["phone"] for p in employees()}
    return render_template("admin/tasks.html", tasks=rows, show=show, people=employees(),
                           whatsapp=lambda t: task_message(t, phones.get(t["assigned_to"])))


def task_message(task, phone):
    if not phone:
        return None
    lines = [f"*{task['title']}*", task["details"], f"Due {task['due_on']}" if task["due_on"] else "",
             "This one is urgent." if task["urgent"] else ""]
    return f"https://wa.me/{phone}?text=" + quote("\n".join(filter(None, lines)))


@bp.post("/tasks/quick")
@needs("admin")
def quick_task():
    try:
        person, title, due, urgent = quick.read(request.form.get("line", "")[:300], employees(), clock.today())
    except Problem as problem:
        flash(str(problem), "error")
        return redirect(url_for("admin.tasks"))
    save_task(title, "", person, int(urgent), due and due.isoformat())
    when = f", due {due:%A}" if due else ""
    flash(f"“{title}” is with {person['name']}{when}{', marked urgent' if urgent else ''}.")
    return redirect(url_for("admin.tasks"))


def save_task(title, details, person, urgent, due):
    run("""INSERT INTO tasks (title, details, assigned_to, created_by, urgent, due_on, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        title, details, person["id"], g.user["id"], urgent, due, clock.to_stamp(clock.now()))
    log(g.user["id"], person["id"], f"assigned “{title}”")
    get_db().commit()


def task_form():
    title = request.form.get("title", "").strip()
    if not title:
        raise Problem("Write a title for the task.")
    person = one("SELECT * FROM users WHERE id = ? AND role = 'employee' AND active = 1",
                 request.form.get("assigned_to"))
    if not person:
        raise Problem("Select a person for the task.")
    due = clock.parse_day(request.form.get("due_on"))
    return title, request.form.get("details", "").strip(), person, int("urgent" in request.form), due and due.isoformat()


@bp.post("/tasks")
@needs("admin")
def add_task():
    try:
        title, details, person, urgent, due = task_form()
    except Problem as problem:
        flash(str(problem), "error")
        return redirect(url_for("admin.tasks"))
    save_task(title, details, person, urgent, due)
    flash(f"Task assigned to {person['name']}.")
    return redirect(url_for("admin.tasks"))


@bp.route("/tasks/<int:task_id>", methods=["GET", "POST"])
@needs("admin")
def edit_task(task_id):
    task = one("SELECT * FROM tasks WHERE id = ?", task_id) or abort(404)
    if request.method == "GET":
        return render_template("admin/task_edit.html", task=task, people=employees())
    try:
        title, details, person, urgent, due = task_form()
    except Problem as problem:
        flash(str(problem), "error")
        return redirect(url_for("admin.edit_task", task_id=task_id))
    if person["id"] != task["assigned_to"]:
        run("UPDATE work_logs SET ended_at = ? WHERE task_id = ? AND ended_at IS NULL",
            clock.to_stamp(clock.now()), task_id)
        log(g.user["id"], person["id"], f"assigned “{title}”")
    status = task["status"]
    if "reopen" in request.form and status == "done":
        status = "todo"
        log(g.user["id"], person["id"], f"reopened “{title}”")
    run("""UPDATE tasks SET title = ?, details = ?, assigned_to = ?, urgent = ?, due_on = ?, status = ?,
           finished_at = CASE WHEN ? = 'done' THEN finished_at END WHERE id = ?""",
        title, details, person["id"], urgent, due, status, status, task_id)
    get_db().commit()
    flash("Task saved.")
    return redirect(url_for("admin.tasks"))


@bp.post("/tasks/<int:task_id>/delete")
@needs("admin")
def delete_task(task_id):
    task = one("SELECT * FROM tasks WHERE id = ?", task_id) or abort(404)
    run("DELETE FROM tasks WHERE id = ?", task_id)
    log(g.user["id"], task["assigned_to"], f"deleted “{task['title']}”")
    get_db().commit()
    flash("Task deleted.")
    return redirect(url_for("admin.tasks"))


def is_online():
    return current_app.config["ONLINE"]


def person_form(user_id=0):
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    if not name or "@" not in email:
        raise Problem("Write a name and a correct email address.")
    try:
        starts = time.fromisoformat(request.form.get("starts_at", "")).strftime("%H:%M")
    except ValueError:
        raise Problem("Set the time when this person starts work.")
    phone = request.form.get("phone", "").strip()
    if phone:
        phone = tidy_phone(phone)
        if not phone:
            raise Problem("This is not a Kenyan phone number. Use this format: 0712 345 678.")
        if one("SELECT 1 FROM users WHERE phone = ? AND id != ?", phone, user_id):
            raise Problem("A different person has this phone number.")
    workdays = "".join(d for d in "1234567" if d in request.form.getlist("workdays"))
    if not workdays:
        raise Problem("Select one working day or more.")
    rate = request.form.get("hourly_rate", "").strip()
    if rate and not (rate.isdecimal() and 0 < int(rate) < 1_000_000):
        raise Problem("Write the hourly rate in shillings, without cents.")
    return dict(name=name, email=email, job_title=request.form.get("job_title", "").strip(), starts_at=starts,
                phone=phone, workdays=workdays, hourly_rate=int(rate) if rate else None,
                works_at="field" if request.form.get("works_at") == "field" else "site")


@bp.route("/people", methods=["GET", "POST"])
@needs("admin")
def people():
    if request.method == "POST":
        try:
            form = person_form()
            if is_online():
                if len(employees()) >= companies.MOST_PEOPLE:
                    raise Problem(f"During the trial, a business can have {companies.MOST_PEOPLE} employees.")
                companies.claim(form["email"], g.company)
            password = secrets.token_urlsafe(8)
            user_id = add_user(password=password, role="employee", must_change_password=1, **form)
            log(g.user["id"], user_id, "added to the team")
            get_db().commit()
            flash(f"{form['name']} is added. The first password is {password} and Kazi asks for a new one at the "
                  "first login. Copy it now, because Kazi shows it only once.")
            return redirect(url_for("admin.person", user_id=user_id))
        except Problem as problem:
            flash(str(problem), "error")
        except sqlite3.IntegrityError:
            flash("A different person has this email address.", "error")
    return render_template("admin/people.html", people=employees(active_only=False))


@bp.route("/people/<int:user_id>", methods=["GET", "POST"])
@needs("admin")
def person(user_id):
    who = find_employee(user_id)
    if request.method == "POST":
        try:
            form = person_form(user_id)
            if is_online() and form["email"].lower() != who["email"].lower():
                if one("SELECT 1 FROM users WHERE email = ?", form["email"]):
                    raise Problem("A different person has this email address.")
                companies.claim(form["email"], g.company)
                companies.release(who["email"], g.company)
                run("UPDATE users SET is_sample = 0 WHERE id = ?", user_id)
            run(f"UPDATE users SET {', '.join(f'{column} = ?' for column in form)} WHERE id = ?",
                *form.values(), user_id)
            get_db().commit()
            flash("Details saved.")
        except Problem as problem:
            flash(str(problem), "error")
        except sqlite3.IntegrityError:
            flash("A different person has this email address.", "error")
        return redirect(url_for("admin.person", user_id=user_id))
    today = clock.today()
    first = today - timedelta(days=29)
    shifts = attendance.load_shifts(first, today, user_id)
    return render_template("admin/person.html", who=who, rows=timesheet(shifts),
                           total=attendance.summary(user_id, first, today, shifts))


@bp.post("/people/<int:user_id>/password")
@needs("admin")
def reset_password(user_id):
    who = find_employee(user_id)
    if is_online() and who["is_sample"]:
        flash("This is a sample employee. Write a real email address and save it before you make a password.", "error")
        return redirect(url_for("admin.person", user_id=user_id))
    password = secrets.token_urlsafe(8)
    run("""UPDATE users SET password_hash = ?, must_change_password = 1,
           session_no = session_no + 1 WHERE id = ?""", generate_password_hash(password), user_id)
    log(g.user["id"], user_id, "reset their password")
    get_db().commit()
    flash(f"New password for {who['name']}: {password}. Copy it now, because Kazi shows it only once.")
    return redirect(url_for("admin.person", user_id=user_id))


@bp.post("/people/<int:user_id>/active")
@needs("admin")
def switch_active(user_id):
    who = find_employee(user_id)
    if who["active"] and attendance.open_shift(user_id):
        flash(f"Check out {who['name']} before you switch the account off.", "error")
        return redirect(url_for("admin.person", user_id=user_id))
    run("UPDATE users SET active = 1 - active, session_no = session_no + 1 WHERE id = ?", user_id)
    log(g.user["id"], user_id, "switched the account off" if who["active"] else "switched the account back on")
    get_db().commit()
    flash(f"{who['name']}'s account is {'off. Their records are kept' if who['active'] else 'back on'}.")
    return redirect(url_for("admin.person", user_id=user_id))


def report_range():
    today = clock.today()
    first = clock.parse_day(request.args.get("from"), today.replace(day=1))
    last = clock.parse_day(request.args.get("to"), today)
    return (first, last) if first <= last else (last, first)


@bp.get("/reports")
@needs("admin")
def reports():
    first, last = report_range()
    shifts = attendance.load_shifts(first, last)
    finished = {r["assigned_to"]: r["n"] for r in all_rows(
        """SELECT assigned_to, COUNT(*) AS n FROM tasks
           WHERE status = 'done' AND finished_at >= ? AND finished_at < ? GROUP BY assigned_to""",
        clock.day_bounds(first)[0], clock.day_bounds(last)[1])}
    rows = [{"person": p, "finished": finished.get(p["id"], 0),
             **attendance.summary(p["id"], first, last, shifts)} for p in employees(active_only=False)]
    rows = [r for r in rows if r["person"]["active"] or r["days"]]
    return render_template("admin/reports.html", rows=rows, first=first, last=last,
                           most=max([r["worked"] for r in rows], default=0) or 1)


@bp.get("/reports.csv")
@needs("admin")
def reports_csv():
    first, last = report_range()
    names = {p["id"]: p["name"] for p in employees(active_only=False)}
    out = io.StringIO()
    sheet = csv.writer(out)
    sheet.writerow(["Name", "Date", "Check in", "Check out", "Break (min)", "Worked (hours)", "Notes"])
    for s in attendance.load_shifts(first, last):
        if s.user_id not in names:
            continue
        sheet.writerow([plain(names[s.user_id]), s.day, f"{s.start:%H:%M}",
                        f"{s.end:%H:%M}" if s.end else "",
                        "" if s.forgotten else round(s.break_seconds / 60),
                        "" if s.forgotten else round(s.worked / 3600, 2),
                        plain(s.notes or ("No check-out" if s.forgotten else ""))])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": f"attachment; filename=timesheet_{first}_to_{last}.csv"})


@bp.get("/activity")
@needs("admin")
def activity():
    rows = all_rows("""SELECT a.*, x.name AS actor, y.name AS subject FROM activity a
                       LEFT JOIN users x ON x.id = a.actor_id LEFT JOIN users y ON y.id = a.subject_id
                       ORDER BY a.id DESC LIMIT 200""")
    return render_template("admin/activity.html", rows=rows)


@bp.route("/settings", methods=["GET", "POST"])
@needs("admin")
def settings():
    if request.method == "POST":
        company = request.form.get("company", "").strip()
        contact = request.form.get("contact_phone", "").strip()
        numbers = {"grace_minutes": (0, 120), "week_hours": (1, 60), "annual_leave": (21, 60)}
        given = {name: request.form.get(name, "") for name in numbers}
        if not company:
            flash("Enter a company name.", "error")
        elif contact and not tidy_phone(contact):
            flash("This is not a Kenyan phone number. Use this format: 0712 345 678.", "error")
        elif not all(v.isdecimal() and numbers[k][0] <= int(v) <= numbers[k][1] for k, v in given.items()):
            flash("One of the numbers is too low or too high. The law gives a minimum of 21 days of annual leave.", "error")
        else:
            save_setting("company", company)
            if g.company == companies.FIRST:
                save_setting("contact_phone", tidy_phone(contact) or "")
            for name, value in given.items():
                save_setting(name, value)
            for name in ("door_on", "ussd_on"):
                save_setting(name, "1" if name in request.form else "0")
            get_db().commit()
            flash("Settings saved.")
        return redirect(url_for("admin.settings"))
    samples = one("SELECT COUNT(*) AS n FROM users WHERE is_sample = 1")["n"]
    today = clock.today()
    return render_template(
        "admin/settings.html", setting=setting, samples=samples, owner=g.company == companies.FIRST,
        door_link=url_for("door.screen", key=secret_setting("door_link"), _external=True),
        ussd_link=url_for("door.ussd", key=secret_setting("ussd_link"), _external=True),
        coming=holidays.between(today, today + timedelta(days=365)),
        added={r["day"] for r in all_rows("SELECT day FROM holidays")}, mood=team.mood_last_week())


@bp.post("/settings/links")
@needs("admin")
def new_links():
    for name in ("door_link", "ussd_link", "door_key"):
        run("DELETE FROM settings WHERE name = ?", name)
    log(g.user["id"], g.user["id"], "made new door and USSD links")
    get_db().commit()
    flash("The new links are ready. The old links do not work now.")
    return redirect(url_for("admin.settings"))


@bp.post("/holidays")
@needs("admin")
def add_holiday():
    day = clock.parse_day(request.form.get("day"))
    name = request.form.get("name", "").strip()[:80]
    if not day or not name:
        flash("Write a date and a name for the holiday.", "error")
    else:
        run("INSERT INTO holidays VALUES (?, ?) ON CONFLICT (day) DO UPDATE SET name = excluded.name",
            day.isoformat(), name)
        get_db().commit()
        flash(f"{name} added.")
    return redirect(url_for("admin.settings"))


@bp.post("/holidays/<day>/delete")
@needs("admin")
def delete_holiday(day):
    run("DELETE FROM holidays WHERE day = ?", day)
    get_db().commit()
    flash("Holiday removed.")
    return redirect(url_for("admin.settings"))


@bp.post("/settings/remove-samples")
@needs("admin")
def remove_samples():
    run("DELETE FROM users WHERE is_sample = 1")
    get_db().commit()
    flash("The sample employees are removed, together with their hours and tasks.")
    return redirect(url_for("admin.people"))


@bp.post("/settings/delete-business")
@needs("admin")
def delete_business():
    if g.company == companies.FIRST:
        abort(403)
    if not check_password_hash(g.user["password_hash"], request.form.get("password", "")):
        flash("The password is not correct. Your business is not deleted.", "error")
        return redirect(url_for("admin.settings"))
    company = g.company
    use(None)
    companies.remove(company)
    session.clear()
    flash("Your business and all its data are deleted.")
    return redirect(url_for("auth.login"))
