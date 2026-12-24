import os
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, Response, g, jsonify, render_template, request, session, url_for

from . import admin, auth, clock, companies, db, door, leave, me, pay, team, words

NAME = "Kazi"


def secret_key(folder):
    path = Path(folder) / "secret_key"
    if not path.exists():
        path.touch(mode=0o600)
        path.write_text(secrets.token_hex(32))
    return path.read_text()


def saved_text(folder, name):
    path = Path(folder) / name
    return path.read_text().strip() if path.exists() else ""


class PublicAddress:
    """Behind Vercel the app sees its host's name, so links are told the real one."""

    def __init__(self, wsgi, address):
        self.wsgi = wsgi
        self.scheme, _, self.host = address.rstrip("/").partition("://")

    def __call__(self, environ, start_response):
        environ["wsgi.url_scheme"] = self.scheme
        environ["HTTP_HOST"] = self.host
        return self.wsgi(environ, start_response)


def create_app(**config):
    app = Flask(__name__, instance_path=os.environ.get("KAZI_DATA", str(Path(__file__).parent.parent / "instance")))
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        DATABASE=os.path.join(app.instance_path, "kazi.db"),
        TIMEZONE=os.environ.get("KAZI_TIMEZONE", "Africa/Nairobi"),
        SESSION_COOKIE_NAME="kazi",
        SESSION_COOKIE_SAMESITE="Lax",
        # online.sh sets KAZI_ONLINE, which also protects the first setup
        ONLINE=os.environ.get("KAZI_ONLINE") == "1",
        # set KAZI_HTTPS=1 once this sits behind https
        SESSION_COOKIE_SECURE=os.environ.get("KAZI_HTTPS") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=14),
        MAX_CONTENT_LENGTH=256 * 1024,
    )
    app.config.update(config)
    app.secret_key = app.config.get("SECRET_KEY") or secret_key(app.instance_path)

    if app.config["ONLINE"]:
        app.config["SESSION_COOKIE_SECURE"] = True
        app.config["SETUP_CODE"] = saved_text(app.instance_path, "setup_code") or secrets.token_hex(16)
        address = saved_text(app.instance_path, "public_address")
        if address:
            app.wsgi_app = PublicAddress(app.wsgi_app, address)

    db.prepare(app, app.config["DATABASE"])
    if app.config["ONLINE"]:
        with app.app_context():
            companies.prepare(db.setting("company"), [
                r["email"] for r in db.all_rows("SELECT email FROM users WHERE is_sample = 0")])
    app.teardown_appcontext(db.close_db)
    for part in (auth, me, admin, leave, pay, door, team):
        app.register_blueprint(part.bp)

    app.add_template_filter(clock.hours_minutes, "hm")
    app.add_template_filter(clock.local, "local")

    @app.template_filter("day")
    def day(value):
        value = clock.parse_day(value) if isinstance(value, str) else value
        return f"{value:%a} {value.day} {value:%b}"

    @app.template_filter("money")
    def money(shillings):
        return f"KSh {shillings:,}"

    @app.context_processor
    def shared():
        user = g.get("user")
        lang = user["lang"] if user else session.get("lang", "en")
        return {"t": words.speaker(lang), "lang": lang, "languages": words.LANGUAGES,
                "app_name": NAME, "company": db.setting("company") if g.get("company") else NAME, "user": user,
                "csrf": auth.csrf_token, "online": app.config["ONLINE"], "signup_open": auth.signup_open(), "today": clock.today(),
                "now_input": clock.local(clock.now()).strftime("%Y-%m-%dT%H:%M")}

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/sw.js")
    def service_worker():
        # served from the root so it covers the whole site
        return app.send_static_file("sw.js")

    @app.get("/offline")
    def offline():
        return render_template("offline.html")

    # only the public page belongs in a search engine
    @app.get("/robots.txt")
    def robots():
        return Response(f"User-agent: *\nDisallow: /door/\nDisallow: /ussd/\nSitemap: {url_for('sitemap', _external=True)}\n",
                        mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap():
        return Response('<?xml version="1.0" encoding="UTF-8"?>\n'
                        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                        f"<url><loc>{url_for('auth.home', _external=True)}</loc></url></urlset>\n",
                        mimetype="application/xml")

    @app.get("/app.webmanifest")
    def manifest():
        reply = jsonify(name=NAME, short_name=NAME, start_url="/login", display="standalone",
                        background_color="#f2f0fb", theme_color="#3b1fd6",
                        icons=[{"src": url_for("static", filename="icon.svg"), "sizes": "any", "type": "image/svg+xml"}])
        reply.mimetype = "application/manifest+json"
        return reply

    @app.errorhandler(403)
    @app.errorhandler(404)
    def lost(error):
        return render_template("lost.html", code=error.code), error.code

    return app
