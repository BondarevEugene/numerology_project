"""Изолированный пилот портала развития; даты и данные Telegram не используются."""

import os
import re
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from tracks import TRACKS
import telegram_bridge as bridge

USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,23}", re.ASCII)
SCHEMA = """
PRAGMA journal_mode = WAL;
CREATE TABLE IF NOT EXISTS account (
    id INTEGER PRIMARY KEY, login TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS route (
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    track TEXT NOT NULL, started TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0
        CHECK(completed BETWEEN 0 AND 3),
    PRIMARY KEY(user_id, track)
);
"""


def create_app(settings=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("DEVELOPMENT_PORTAL_SECRET"),
        PILOT_CODE=os.getenv("DEVELOPMENT_PORTAL_INVITE"),
        DATABASE=os.getenv(
            "DEVELOPMENT_PORTAL_DATABASE",
            str(Path(app.instance_path) / "portal.sqlite3"),
        ),
        SESSION_COOKIE_NAME="numerology_route",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=4096,
        TELEGRAM_BRIDGE_TOKEN=os.getenv("DEVELOPMENT_PORTAL_TELEGRAM_TOKEN", ""),
        TELEGRAM_PEPPER=os.getenv("DEVELOPMENT_PORTAL_TELEGRAM_PEPPER", ""),
        TELEGRAM_BOT_USERNAME=os.getenv("DEVELOPMENT_PORTAL_BOT_USERNAME", ""),
    )
    if settings:
        app.config.update(settings)
    key = app.config["SECRET_KEY"] or ""
    pilot = app.config["PILOT_CODE"] or ""
    if len(key) < 32 or not 16 <= len(pilot) <= 128 or key == pilot:
        raise RuntimeError(
            "Set separate DEVELOPMENT_PORTAL_SECRET and DEVELOPMENT_PORTAL_INVITE."
        )
    secret = app.config["TELEGRAM_BRIDGE_TOKEN"]
    pepper = app.config["TELEGRAM_PEPPER"]
    username = app.config["TELEGRAM_BOT_USERNAME"].lstrip("@")
    enabled = bool(
        re.fullmatch(r"[A-Za-z0-9_-]{32,128}", secret)
        and re.fullmatch(r"[A-Za-z0-9_-]{32,128}", pepper)
        and len({secret, pepper, key, pilot}) == 4
        and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", username)
    )
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"], timeout=5)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    with app.app_context():
        db().executescript(SCHEMA + bridge.SCHEMA)
        g.pop("db").close()
    dummy_hash = generate_password_hash(secrets.token_urlsafe(32))

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    @app.before_request
    def authenticate():
        g.user = None
        user_id = session.get("uid")
        if user_id is not None:
            g.user = (
                db()
                .execute("SELECT id, login FROM account WHERE id = ?", (user_id,))
                .fetchone()
            )
            if not g.user:
                session.clear()
        if request.method == "POST" and request.endpoint not in {
            "telegram_claim",
            "telegram_issue",
        }:
            expected = session.get("csrf", "")
            supplied = request.form.get("csrf", "")
            if not expected or not secrets.compare_digest(
                expected.encode(), supplied.encode()
            ):
                abort(400)

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; form-action 'self'; "
            "img-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    @app.context_processor
    def form_helpers():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return {"csrf": session["csrf"], "bridge_enabled": enabled}

    def sign_in(uid):
        session.clear()
        session.permanent = True
        session["uid"] = uid
        return redirect(url_for("graph"), code=303)

    @app.get("/")
    def home():
        return render_template("portal.html", view="home")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.user:
            return redirect(url_for("graph"), code=303)
        error = None
        if request.method == "POST":
            login = request.form.get("login", "").strip().lower()
            password = request.form.get("password", "")
            invite = request.form.get("invite", "")
            if not secrets.compare_digest(pilot.encode(), invite.encode()):
                error = "Проверь код закрытого пилота."
            elif not USERNAME.fullmatch(login) or not 12 <= len(password) <= 128:
                error = "Логин: 3–24 латинских символа. Пароль: от 12 до 128 символов."
            else:
                try:
                    with db():
                        cur = db().execute(
                            "INSERT INTO account (login, password_hash) VALUES (?, ?)",
                            (login, generate_password_hash(password)),
                        )
                    return sign_in(cur.lastrowid)
                except sqlite3.IntegrityError:
                    error = "Этот логин уже занят."
        return render_template(
            "portal.html", view="register", error=error
        ), 400 if error else 200

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user:
            return redirect(url_for("graph"), code=303)
        error = None
        if request.method == "POST":
            name = request.form.get("login", "").strip().lower()
            password = request.form.get("password", "")
            row = (
                db()
                .execute("SELECT * FROM account WHERE login = ?", (name,))
                .fetchone()
            )
            digest = row["password_hash"] if row else dummy_hash
            if (
                12 <= len(password) <= 128
                and check_password_hash(digest, password)
                and row
            ):
                return sign_in(row["id"])
            error = "Не удалось войти. Проверь логин и пароль."
        return render_template(
            "portal.html", view="login", error=error
        ), 400 if error else 200

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("home"), code=303)

    def api_bridge():
        if not enabled:
            abort(404)
        auth = request.headers.get("Authorization", "")
        if not secrets.compare_digest(auth.encode(), ("Bearer " + secret).encode()):
            abort(403)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            abort(400)
        return payload

    @app.post("/api/telegram/v1/claim")
    def telegram_claim():
        payload = api_bridge()
        if set(payload) != {"token", "telegram_id"}:
            abort(400)
        try:
            code = bridge.claim(db(), pepper, payload["token"], payload["telegram_id"])
        except ValueError:
            return jsonify(error="unavailable"), 409
        return jsonify(code=code)

    @app.post("/api/telegram/v1/issue")
    def telegram_issue():
        payload = api_bridge()
        if set(payload) != {"telegram_id"}:
            abort(400)
        try:
            token = bridge.issue(db(), pepper, payload["telegram_id"])
        except ValueError:
            return jsonify(error="not_linked"), 409
        return jsonify(token=token)

    @app.route("/telegram", methods=["GET", "POST"])
    def telegram_settings():
        if not enabled:
            abort(404)
        if not g.user:
            return redirect(url_for("login"))
        uid = g.user["id"]
        linked = bool(
            db()
            .execute("SELECT 1 FROM telegram_link WHERE user_id=?", (uid,))
            .fetchone()
        )
        link = error = None
        if request.method == "POST":
            action = request.form.get("action")
            if action == "begin":
                try:
                    token = bridge.begin(db(), uid)
                    link = f"https://t.me/{username}?start=pair_{token}"
                except ValueError:
                    error = "Аккаунт уже связан."
            elif action == "confirm":
                if bridge.confirm(db(), pepper, uid, request.form.get("code", "")):
                    return redirect(url_for("telegram_settings"), code=303)
                error = "Код не подтверждён. Проверь код или начни заново."
            elif action == "revoke" and request.form.get("confirm") == "1":
                bridge.revoke(db(), uid)
                return redirect(url_for("telegram_settings"), code=303)
            else:
                abort(400)
        pending = bool(
            db()
            .execute(
                "SELECT 1 FROM telegram_pair WHERE user_id=? AND expires>strftime('%s','now')",
                (uid,),
            )
            .fetchone()
        )
        return render_template(
            "portal.html",
            view="telegram",
            linked=linked,
            link=link,
            pending=pending,
            error=error,
        )

    @app.route("/telegram/login", methods=["GET", "POST"])
    def telegram_login():
        if not enabled:
            abort(404)
        error = None
        if request.method == "POST":
            uid = bridge.redeem(
                db(), request.form.get("token", ""), g.user["id"] if g.user else None
            )
            if uid is not None:
                return sign_in(uid)
            error = "Ссылка истекла, уже использована или открыт другой аккаунт."
        return render_template("portal.html", view="telegram_login", error=error)

    @app.get("/graph")
    def graph():
        if not g.user:
            return redirect(url_for("login"))
        rows = (
            db()
            .execute(
                "SELECT track, started, completed FROM route WHERE user_id = ?",
                (g.user["id"],),
            )
            .fetchall()
        )
        routes = {row["track"]: row for row in rows}
        return render_template(
            "portal.html", view="graph", tracks=TRACKS, routes=routes
        )

    @app.post("/tracks/<slug>/start")
    def start_track(slug):
        if not g.user or slug not in TRACKS:
            abort(404)
        started = datetime.now(UTC).date().isoformat()
        with db():
            db().execute(
                "INSERT OR IGNORE INTO route(user_id, track, started) VALUES (?, ?, ?)",
                (g.user["id"], slug, started),
            )
        return redirect(url_for("graph", _anchor=slug), code=303)

    @app.post("/tracks/<slug>/steps/<int:step>")
    def finish_step(slug, step):
        if not g.user or slug not in TRACKS or not 1 <= step <= len(TRACKS[slug].steps):
            abort(404)
        with db():
            updated = (
                db()
                .execute(
                    "UPDATE route SET completed = ? WHERE user_id = ? AND track = ? AND completed = ?",
                    (step, g.user["id"], slug, step - 1),
                )
                .rowcount
            )
        if not updated:
            abort(409)
        return redirect(url_for("graph", _anchor=slug), code=303)

    return app
