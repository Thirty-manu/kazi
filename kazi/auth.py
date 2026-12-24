import secrets
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import clock, limit, sample, words
from .db import get_db, log, one, run, save_setting, setting

bp = Blueprint("auth", __name__)

MIN_PASSWORD = 8
# checked when the email is unknown, so both cases take equally long
NOBODY = generate_password_hash(secrets.token_hex())


@bp.before_app_request
def load_user():
    g.user = None
    if request.endpoint == "static":
        return None
    if session.get("user_id"):
        g.user = one("SELECT * FROM users WHERE id = ? AND active = 1 AND session_no = ?",
                     session["user_id"], session.get("session_no"))
    # the phone company can't send our token, its link has a secret in it instead
    if request.method == "POST" and request.endpoint != "door.ussd":
        sent = request.form.get("csrf", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            flash("The page was open for too long. Try again.", "error")
            return redirect(url_for("auth.login"))
    if g.user and g.user["must_change_password"] and request.endpoint not in ("auth.password", "auth.logout", "auth.language", "auth.privacy"):
        return redirect(url_for("auth.password"))
    return None


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def needs(*roles):
    def wrap(view):
        @wraps(view)
        def inner(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("auth.login"))
            if g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return inner
    return wrap


def sign_in(user):
    door_pass = session.get("door_until")
    session.clear()
    if door_pass:
        session["door_until"] = door_pass
    session["user_id"] = user["id"]
    session["session_no"] = user["session_no"]
    session.permanent = True


def add_user(name, email, password, role, **extra):
    cols = dict(name=name, email=email, role=role, password_hash=generate_password_hash(password),
                created_at=clock.to_stamp(clock.now()), **extra)
    marks = ", ".join("?" for _ in cols)
    return run(f"INSERT INTO users ({', '.join(cols)}) VALUES ({marks})", *cols.values()).lastrowid


@bp.get("/")
def home():
    if g.user is None:
        if not one("SELECT 1 FROM users"):
            return redirect(url_for("auth.setup"))
        return render_template("front.html", contact=setting("contact_phone"))
    return redirect(url_for("admin.board" if g.user["role"] == "admin" else "me.day"))


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    if one("SELECT 1 FROM users"):
        return redirect(url_for("auth.home"))
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in ("company", "name", "email")}
        password = request.form.get("password", "")
        online = current_app.config["ONLINE"]
        given = request.form.get("setup_code", "").strip().encode()
        if online and limit.reached("setup"):
            flash("The setup code was wrong too many times. Wait five minutes, then try again.", "error")
        elif online and not secrets.compare_digest(given, current_app.config["SETUP_CODE"].encode()):
            limit.miss("setup")
            flash("The setup code is not correct.", "error")
        elif not all(form.values()):
            flash("Write an answer in each box.", "error")
        elif len(password) < MIN_PASSWORD:
            flash(f"For the password, use {MIN_PASSWORD} characters or more.", "error")
        else:
            save_setting("company", form["company"])
            user_id = add_user(form["name"], form["email"], password, "admin")
            # everyone who has the code knows the sample passwords, so never online
            if request.form.get("sample") and not online:
                sample.fill(user_id)
            get_db().commit()
            sign_in(one("SELECT * FROM users WHERE id = ?", user_id))
            return redirect(url_for("auth.home"))
    return render_template("setup.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if not one("SELECT 1 FROM users"):
        return redirect(url_for("auth.setup"))
    if g.user:
        return redirect(url_for("auth.home"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        key = ("login", limit.visitor(), email)
        # an address can be faked, so each account also has a limit of its own
        account = ("account", email)
        if limit.reached(key) or limit.reached(account, 30):
            flash("The password was wrong too many times. Wait five minutes, then try again.", "error")
            return render_template("login.html"), 429
        user = one("SELECT * FROM users WHERE email = ? AND active = 1", email)
        right = check_password_hash(user["password_hash"] if user else NOBODY, request.form.get("password", ""))
        if user and right:
            limit.clear(key)
            limit.clear(account)
            sign_in(user)
            return redirect(url_for("auth.home"))
        limit.miss(key)
        limit.miss(account)
        flash("The email or the password is not correct.", "error")
    return render_template("login.html")


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/password", methods=["GET", "POST"])
def password():
    if g.user is None:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        new = request.form.get("new", "")
        if not check_password_hash(g.user["password_hash"], request.form.get("current", "")):
            flash("Your current password is not correct.", "error")
        elif len(new) < MIN_PASSWORD:
            flash(f"Use {MIN_PASSWORD} characters or more.", "error")
        elif new == request.form.get("current"):
            flash("The new password must be different from the current password.", "error")
        else:
            # bumping session_no signs out every other device
            run("""UPDATE users SET password_hash = ?, must_change_password = 0,
                   session_no = session_no + 1 WHERE id = ?""", generate_password_hash(new), g.user["id"])
            log(g.user["id"], g.user["id"], "changed their password")
            get_db().commit()
            sign_in(one("SELECT * FROM users WHERE id = ?", g.user["id"]))
            flash("Password changed.")
            return redirect(url_for("auth.home"))
    return render_template("password.html")


@bp.get("/language/<code>")
def language(code):
    if code in words.LANGUAGES:
        session["lang"] = code
        if g.user:
            run("UPDATE users SET lang = ? WHERE id = ?", code, g.user["id"])
            get_db().commit()
    return redirect(url_for("auth.account" if g.user else "auth.login"))


@bp.route("/account", methods=["GET", "POST"])
@needs("admin", "employee")
def account():
    if request.method == "POST":
        pin = request.form.get("pin", "").strip()
        theme = request.form.get("theme")
        lang = request.form.get("lang")
        if pin and not (pin.isdecimal() and pin.isascii() and len(pin) == 4 and len(set(pin)) > 1):
            flash("A PIN has four digits. Do not use the same digit four times.", "error")
            return redirect(url_for("auth.account"))
        if theme in ("auto", "light", "dark") and lang in words.LANGUAGES:
            run("UPDATE users SET theme = ?, lang = ? WHERE id = ?", theme, lang, g.user["id"])
        if pin:
            run("UPDATE users SET pin_hash = ? WHERE id = ?", generate_password_hash(pin), g.user["id"])
        get_db().commit()
        flash("Your changes are saved.")
        return redirect(url_for("auth.account"))
    return render_template("account.html")


@bp.get("/privacy")
def privacy():
    return render_template("privacy.html")
