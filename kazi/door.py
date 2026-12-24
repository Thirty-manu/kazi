"""Ways to check in other than the app: the door screen, a PIN, and USSD.

The door screen shows a code that changes every 30 seconds, so a photo of it
sent to a friend is useless by the time they try it.
"""
import hashlib
import hmac
import io
import re
import time

import segno
from flask import (Blueprint, Response, abort, current_app, flash, g, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import attendance, clock, companies, limit
from .attendance import Problem
from .db import all_rows, get_db, one, secret_setting, setting, use

bp = Blueprint("door", __name__)

CODE_LASTS = 30
PASS_LASTS = 3 * 60
NO_PIN = generate_password_hash("no pin set")


def _digest(step):
    return hmac.new(secret_setting("door_key").encode(), str(step).encode(), hashlib.sha256).hexdigest()


def _step():
    return int(time.time()) // CODE_LASTS


def link_code(step=None):
    code = _digest(_step() if step is None else step)[:20]
    return f"{g.company}.{code}" if current_app.config["ONLINE"] else code


def digits(step=None):
    return f"{int(_digest(_step() if step is None else step)[20:34], 16) % 1_000_000:06d}"


def matches(given, maker):
    """The code before this one still counts, for people who type slowly."""
    now = _step()
    return any(hmac.compare_digest(given.encode(), maker(step).encode()) for step in (now, now - 1))


def must_scan(user):
    return (setting("door_on") == "1" and user["works_at"] == "site"
            and (session.get("door_until", 0) < time.time()
                 or session.get("door_company", companies.FIRST) != g.company))


def let_through():
    session["door_until"] = time.time() + PASS_LASTS
    session["door_company"] = g.company
    flash("The door code is correct.")


def find_company(text):
    """Private links and door codes start with the number of their business."""
    if not current_app.config["ONLINE"]:
        return
    number, dot, _ = text.partition(".")
    company = companies.FIRST if not dot else int(number) if number.isdecimal() and len(number) < 10 else 0
    if not companies.exists(company):
        abort(404)
    use(company)


def check_key(key, name):
    find_company(key)
    if not hmac.compare_digest(key.encode(), secret_setting(name).encode()):
        abort(404)


@bp.get("/door/<key>")
def screen(key):
    check_key(key, "door_link")
    people = all_rows("""SELECT id, name FROM users WHERE role = 'employee' AND active = 1
                         AND pin_hash != '' ORDER BY name""")
    page = "_door_code.html" if request.args.get("part") else "door.html"
    host = request.host.rsplit(":", 1)[0]
    return render_template(page, key=key, digits=digits(), people=people, stuck=host in ("127.0.0.1", "localhost"),
                           seconds=CODE_LASTS - int(time.time()) % CODE_LASTS)


@bp.get("/door/<key>/code.svg")
def picture(key):
    check_key(key, "door_link")
    out = io.BytesIO()
    segno.make(url_for("door.scan", code=link_code(), _external=True), error="m").save(
        out, kind="svg", scale=10, border=3, dark="#17113f", light="#ffffff")
    return Response(out.getvalue(), mimetype="image/svg+xml", headers={"Cache-Control": "no-store"})


@bp.get("/d/<code>")
def scan(code):
    find_company(code)
    if not matches(code, link_code):
        flash("This code is old. Scan the code at the door again.", "error")
        return redirect(url_for("auth.login"))
    let_through()
    return redirect(url_for("auth.login"))


@bp.post("/me/door")
def type_code():
    if g.user is None:
        return redirect(url_for("auth.login"))
    key = ("door", g.company, g.user["id"])
    if limit.reached(key):
        flash("The code was wrong too many times. Wait five minutes, then try again.", "error")
    elif matches(request.form.get("code", "").replace(" ", ""), digits):
        limit.clear(key)
        let_through()
    else:
        limit.miss(key)
        flash("This is not the code that the door screen shows now.", "error")
    return redirect(url_for("me.day"))


def right_pin(person, pin):
    key = ("pin", g.company, person["id"] if person else 0)
    if limit.reached(key):
        raise Problem("The PIN was wrong too many times. Wait five minutes, then try again.")
    ok = check_password_hash(person["pin_hash"] if person and person["pin_hash"] else NO_PIN, pin)
    if not (person and person["pin_hash"] and ok):
        limit.miss(key)
        raise Problem("The PIN is not correct.")
    limit.clear(key)


@bp.post("/door/<key>/pin")
def use_pin(key):
    check_key(key, "door_link")
    person = one("SELECT * FROM users WHERE id = ? AND active = 1 AND role = 'employee'", request.form.get("user_id"))
    try:
        right_pin(person, request.form.get("pin", ""))
        first_name = person["name"].split()[0]
        current = attendance.open_shift(person["id"])
        if current and attendance.is_forgotten(current):
            raise Problem(f"{first_name}, you did not check out last time. Ask your admin to correct the time.")
        if current:
            attendance.check_out(person["id"], person["id"], via="pin")
            flash(f"Kwaheri {first_name}! Checked out at {clock.local(clock.now()):%H:%M}.")
        else:
            attendance.check_in(person["id"], person["id"], via="pin")
            flash(f"Karibu {first_name}! Checked in at {clock.local(clock.now()):%H:%M}.")
        get_db().commit()
    except Problem as problem:
        get_db().rollback()
        flash(str(problem), "error")
    return redirect(url_for("door.screen", key=key))


def tidy_phone(text):
    """07xx, 01xx, 254xx and +254xx all become 254xxxxxxxxx. Anything else is None."""
    number = re.sub(r"[\s()+-]", "", text)
    if re.fullmatch(r"0[17]\d{8}", number):
        number = "254" + number[1:]
    return number if re.fullmatch(r"254[17]\d{8}", number) else None


@bp.post("/ussd/<key>")
def ussd(key):
    """Speaks the Africa's Talking format: CON keeps the menu open, END closes it."""
    check_key(key, "ussd_link")
    if setting("ussd_on") != "1":
        return say("END The USSD service is switched off.")
    phone = tidy_phone(request.form.get("phoneNumber", ""))
    person = phone and one("SELECT * FROM users WHERE phone = ? AND active = 1 AND role = 'employee'", phone)
    if not person:
        return say("END Kazi does not know this number. Ask your admin to add it.")

    keys = [k for k in request.form.get("text", "").split("*") if k]
    if not keys:
        return say(f"CON {setting('company')}\n1. Check in\n2. Check out\n3. My hours this week")
    if keys[0] not in ("1", "2", "3"):
        return say("END Select 1, 2 or 3.")
    if len(keys) == 1:
        return say("CON Enter your PIN")
    try:
        right_pin(person, keys[1])
        if keys[0] == "3":
            today = clock.today()
            week = attendance.summary(person["id"], today - clock.timedelta(days=today.weekday()), today)
            return say(f"END {clock.hours_minutes(week['worked'])} in {week['days']} days this week.")
        if setting("door_on") == "1" and person["works_at"] == "site":
            raise Problem("You must check in at the door. Use the door screen.")
        if keys[0] == "1":
            attendance.check_in(person["id"], person["id"], via="ussd")
            answer = f"END Checked in at {clock.local(clock.now()):%H:%M}. Kazi njema!"
        else:
            current = attendance.open_shift(person["id"])
            if current and attendance.is_forgotten(current):
                raise Problem("You did not check out last time. Ask your admin to correct the time.")
            attendance.check_out(person["id"], person["id"], via="ussd")
            answer = f"END Checked out at {clock.local(clock.now()):%H:%M}. Asante!"
        get_db().commit()
        return say(answer)
    except Problem as problem:
        get_db().rollback()
        return say(f"END {problem}")


def say(text):
    return Response(text, mimetype="text/plain")
