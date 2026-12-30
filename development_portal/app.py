"""Изолированный пилот портала развития; даты и данные Telegram не используются."""

import asyncio
import hashlib
import os
import re
import secrets
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from flask import (
    Flask,
    Response,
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

import telegram_bridge as bridge
from tracks import TRACKS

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
CREATE TABLE IF NOT EXISTS owner_recovery_used (
    id INTEGER PRIMARY KEY, digest TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    epoch TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS numerology_reading (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    birth TEXT NOT NULL, saved TEXT NOT NULL, UNIQUE(user_id,birth)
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
        SUITE_ENABLED=False,
        PERSONALITY_V2_ENABLED=os.getenv("NUMEROLOGY_PERSONALITY_V2_ENABLED") == "1",
        PERSONALITY_V2_CATALOG=None,
        KNOWLEDGE_CATALOG=None,
        SOCIAL_CATALOG=None,
        PATTERNS_CATALOG=None,
        PAIR_DEPTH_CATALOG=None,
        LOCALIZED_CATALOG=None,
        NUMEROLOGY_ATLAS_ENABLED=False,
        EMAIL_DELIVERY_ENABLED=os.getenv("NUMEROLOGY_EMAIL_ENABLED") == "1",
        EMAIL_API_KEY=os.getenv("NUMEROLOGY_BREVO_API_KEY", ""),
        EMAIL_FROM=os.getenv("NUMEROLOGY_EMAIL_FROM", ""),
        EMAIL_TRANSPORT=None,
        OWNER_RECOVERY_DIGEST=os.getenv("NUMEROLOGY_OWNER_RECOVERY_DIGEST", ""),
        OWNER_RECOVERY_DEADLINE=os.getenv("NUMEROLOGY_OWNER_RECOVERY_DEADLINE", ""),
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
    if app.config["SUITE_ENABLED"] and not app.config.get("TESTING"):
        from backup_guard import startup
        startup(app.config["DATABASE"])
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
    if app.config["SUITE_ENABLED"] and app.config["KNOWLEDGE_CATALOG"] is None:
        from numerology_bot.knowledge_store import KnowledgeCatalog, open_knowledge

        knowledge_path = Path(app.config["DATABASE"]).with_name("numerology-knowledge-v1.sqlite3")
        open_knowledge(knowledge_path)
        app.config["KNOWLEDGE_CATALOG"] = KnowledgeCatalog.from_env(knowledge_path)
        if not app.config.get("TESTING") and os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL") and knowledge_path.is_absolute() and knowledge_path.resolve().is_relative_to(Path("/data")):
            from knowledge_health import startup as check_catalog
            check_catalog(app.config["KNOWLEDGE_CATALOG"])
    if app.config["SUITE_ENABLED"] and app.config["SOCIAL_CATALOG"] is None:
        from numerology_bot.social_knowledge import SocialCatalog
        path=Path(app.config["DATABASE"]).with_name("numerology-social-v1.sqlite3")
        app.config["SOCIAL_CATALOG"]=SocialCatalog.from_env(path)
    if app.config["SUITE_ENABLED"] and app.config["PATTERNS_CATALOG"] is None:
        from numerology_bot.portrait_patterns import PatternsCatalog
        path = Path(app.config["DATABASE"]).with_name("numerology-patterns-v1.sqlite3")
        app.config["PATTERNS_CATALOG"] = PatternsCatalog.from_env(path)
    if app.config["SUITE_ENABLED"] and app.config["PAIR_DEPTH_CATALOG"] is None:
        from numerology_bot.pair_depth import PairDepthCatalog
        path = Path(app.config["DATABASE"]).with_name("numerology-pair-depth-v1.sqlite3")
        app.config["PAIR_DEPTH_CATALOG"] = PairDepthCatalog.from_env(path)
    if app.config["SUITE_ENABLED"] and app.config["LOCALIZED_CATALOG"] is None:
        from numerology_bot.localized_catalog import LocalizedCatalog
        path=Path(app.config["DATABASE"]).with_name("numerology-localized-v1.sqlite3")
        app.config["LOCALIZED_CATALOG"]=LocalizedCatalog.from_env(path)
    dummy_hash = generate_password_hash(secrets.token_urlsafe(32))

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    def recovery_epoch(uid):
        row = db().execute(
            "SELECT epoch FROM owner_recovery_used WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        return row[0] if row else None

    # These routes contain only editorial material, no dates or private records.
    public_endpoints = {"home", "public_articles", "public_article", "robots", "sitemap",
                        "numerology_atlas", "numerology_atlas_number", "numerology_lo_shu", "numerology_arcana"}
    feature_routes = {
        "daily_focus": "daily_focus", "personality_lab": "personality", "personality_verify": "personality", "self_discovery": "personality",
        "scientific_profile": "scientific_profile", "reflection_point": "reflection",
        "change_route": "change_route", "development_vector": "change_route", "cabinet_cycles": "cycles", "numerology_pair": "pair",
        "cabinet_reading": "portrait", "personality_map_portrait": "portrait",
        "lila_home": "lila", "lila_game": "lila", "lila_start": "lila", "lila_action": "lila",
        "development_book": "development_book", "situation_library": "situation_library",
        "numerology_atlas": "atlas", "numerology_atlas_number": "atlas", "numerology_lo_shu": "atlas",
        "numerology_arcana": "atlas", "public_articles": "public_library",
        "public_article": "public_library",
    }

    @app.before_request
    def authenticate():
        if request.endpoint in {"reflection_point", "change_route", "self_discovery", "development_vector", "personality_verify"}:
            request.max_content_length = 24_000
        if request.endpoint in {"year_preview", "number_preview"}:
            request.max_content_length = 1024
        if request.endpoint in {"duo_board", "duo_join"}:
            request.max_content_length = 8192
        if request.endpoint == "commerce_webhook":
            request.max_content_length = 32768
        if request.endpoint in {"admin_knowledge", "admin_portrait_catalog"}:
            request.max_content_length = 128_000
        elif request.endpoint == "learning_editor":
            request.max_content_length = 96_000
        elif request.endpoint == "numerology_admin_articles":
            request.max_content_length = 24_000
        elif request.endpoint == "editorial_edit":
            request.max_content_length = 512_000
        elif request.endpoint == "editorial_upload":
            request.max_content_length = 8_100_000
            request.max_form_memory_size = 131072
            request.max_form_parts = 8
        g.user = None
        user_id = session.get("uid")
        if user_id is not None:
            g.user = (
                db()
                .execute("SELECT id, login FROM account WHERE id = ?", (user_id,))
                .fetchone()
            )
            if not g.user or recovery_epoch(user_id) != session.get("recovery_epoch"):
                session.clear()
                g.user = None
        if app.config["SUITE_ENABLED"]:
            from numerology_admin import feature_enabled, is_suspended
            if g.user and is_suspended(db, g.user["id"]):
                session.clear()
                g.user = None
                abort(403)
            if request.endpoint in feature_routes and not feature_enabled(db, feature_routes[request.endpoint]):
                abort(404)
        if request.endpoint == "editorial_upload":
            from editorial_cms import require_editor
            require_editor(db)
        if request.method == "POST" and request.endpoint not in {
            "telegram_claim",
            "telegram_issue", "advice_service", "notification_preferences_bridge", "news_delivery_endpoint", "news_campaign_worker", "news_email_unsubscribe",
            "numerology_admin_api_features",
            "commerce_api_update", "commerce_webhook", "commerce_return",
            # Read-only calculations; no session or record mutation.
            "year_preview", "number_preview",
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
        indexable = (app.config["SUITE_ENABLED"] and request.method in {"GET", "HEAD"}
                     and request.endpoint in public_endpoints and request.endpoint not in {"library_search", "year_story_image"} and not request.args
                     and response.status_code == 200 and not g.user)
        response.headers["X-Robots-Tag"] = "index, follow" if indexable else "noindex, nofollow"
        if indexable and request.endpoint not in {"sitemap", "robots"}:
            from urllib.parse import quote
            response.headers["Link"] = '<https://numerologyportal-production.up.railway.app' + quote(request.path) + '>; rel="canonical"'
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; form-action 'self'; "
            "img-src 'self'; font-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        if request.endpoint in {"public_article","editorial_preview","editorial_index","editorial_edit"}:
            response.headers["Content-Security-Policy"] += "; media-src 'self'"
        if request.endpoint == "commerce_order":
            response.headers["Content-Security-Policy"] = response.headers["Content-Security-Policy"].replace("form-action 'self';", "form-action 'self' https://secure.wayforpay.com;")
        return response

    @app.context_processor
    def form_helpers():
        if "csrf" not in session and (request.endpoint not in public_endpoints or g.user):
            session["csrf"] = secrets.token_urlsafe(32)
        flags = {}
        role = None
        if app.config["SUITE_ENABLED"]:
            from numerology_admin import FEATURES, admin_role, feature_enabled
            flags = {key: feature_enabled(db, key) for key in FEATURES}
            role = admin_role(db) if g.user else None
        if app.config["SUITE_ENABLED"]:
            from notification_preferences import locale, words
            notification_lang=locale(request.args.get("lang") or session.get("notification_locale"))
            notification_copy=words(notification_lang)
        else:
            notification_lang="ru"
            notification_copy={}
        return {
            "notification_lang":notification_lang,
            "notification_copy":notification_copy,
            "csrf": session.get("csrf", ""),
            "bridge_enabled": enabled,
            "suite_enabled": app.config["SUITE_ENABLED"],
            "atlas_enabled": app.config["NUMEROLOGY_ATLAS_ENABLED"] and flags.get("atlas", True),
            "feature_flags": flags,
            "admin_role": role,
        }

    def sign_in(uid):
        if app.config["SUITE_ENABLED"]:
            from numerology_admin import is_suspended
            if is_suspended(db, uid):
                session.clear()
                abort(403)
        duo_pending = session.get("duo_pending")
        duo_continue = session.get("duo_continue")
        session.clear()
        session.permanent = True
        session["uid"] = uid
        epoch = recovery_epoch(uid)
        if epoch:
            session["recovery_epoch"] = epoch
        if app.config["SUITE_ENABLED"] and duo_pending:
            session["duo_pending"] = duo_pending
            return redirect(url_for("duo_join"), 303)
        if app.config["SUITE_ENABLED"] and duo_continue:
            return redirect(url_for("duo_board"), 303)
        return redirect(
            url_for("cabinet" if app.config["SUITE_ENABLED"] else "graph"), code=303
        )

    @app.get("/")
    def home():
        if app.config["SUITE_ENABLED"]:
            return render_template("numerology_home.html", view="home")
        return render_template("portal.html", view="home")

    @app.get("/cabinet")
    def cabinet():
        if not app.config["SUITE_ENABLED"]:
            return redirect(url_for("graph"))
        if not g.user:
            return redirect(url_for("login"))
        count = (
            db()
            .execute("SELECT COUNT(*) FROM route WHERE user_id=?", (g.user["id"],))
            .fetchone()[0]
        )
        linked = bool(
            db()
            .execute("SELECT 1 FROM telegram_link WHERE user_id=?", (g.user["id"],))
            .fetchone()
        )
        readings = (
            db()
            .execute(
                "SELECT id,birth,saved FROM numerology_reading WHERE user_id=? ORDER BY id DESC LIMIT 50",
                (g.user["id"],),
            )
            .fetchall()
        )
        from personality_map import current_map

        return render_template(
            "numerology_home.html",
            view="cabinet",
            personality=current_map(db(), g.user["id"]),
            archived=count,
            linked=linked,
            readings=readings,
        )

    @app.route("/cabinet/reading", methods=["GET", "POST"])
    def cabinet_reading():
        if not app.config["SUITE_ENABLED"]:
            abort(404)
        if not g.user:
            return redirect(url_for("login"))
        from flask import send_file
        from hr_v82 import parse_birth
        from numerology_bot.extended_pdf import ReportFacts
        from numerology_bot.knowledge_store import cases_from_rows, matrix_reading
        from numerology_bot.portrait_patterns import line_reading
        from numerology_bot.portrait_report import load_report

        async def load_editorial(birth_date, locale="ru"):
            return await load_report(
                birth_date,app.config["KNOWLEDGE_CATALOG"],app.config["SOCIAL_CATALOG"],
                patterns_catalog=app.config["PATTERNS_CATALOG"],locale=locale,localized_catalog=app.config["LOCALIZED_CATALOG"],
            )

        uid = g.user["id"]
        report = error = None
        editorial = source = rows = knowledge_source = None
        social = social_source = patterns = None
        publication = None
        birth = ""
        reading_id = request.args.get("id", type=int)
        if reading_id is not None:
            row = (
                db()
                .execute(
                    "SELECT birth FROM numerology_reading WHERE user_id=? AND id=?",
                    (uid, reading_id),
                )
                .fetchone()
            )
            if not row:
                abort(404)
            birth = row["birth"]
            report = ReportFacts.day(parse_birth(birth))
        if request.method == "POST":
            action = request.form.get("action")
            if action == "delete":
                try:
                    entry_id = int(request.form.get("id", ""))
                except ValueError:
                    abort(400)
                if request.form.get("confirm") != "1":
                    abort(400)
                with db():
                    if (
                        not db()
                        .execute(
                            "DELETE FROM numerology_reading WHERE user_id=? AND id=?",
                            (uid, entry_id),
                        )
                        .rowcount
                    ):
                        abort(404)
                return redirect(url_for("cabinet"), code=303)
            if action not in {"preview", "save", "pdf", "pdf_v2_day", "email", "buy"}:
                abort(400)
            birth = request.form.get("birth", "")
            try:
                value = parse_birth(birth)
                report = ReportFacts.day(value)
            except ValueError:
                error = "Введите корректную дату."
            if report and action == "buy":
                from commerce import order_for
                revision = request.form.get("revision", type=int)
                if request.form.get("purchase_consent") != "1" or revision is None:
                    abort(400)
                reference = order_for(db, uid, value.isoformat(), revision)
                if reference:
                    return redirect(url_for("commerce_order", reference=reference), 303)
                return redirect(url_for("commerce_orders"), 303)
            if report and action in {"pdf", "pdf_v2_day", "email"}:
                from commerce import access as commerce_access
                if not commerce_access(db, uid, value.isoformat())["allowed"]:
                    return render_template("numerology_commerce_locked.html"), 402
                if action == "email":
                    from email_delivery import readiness
                    ready, address = readiness(db, uid)
                    if not ready or not address or request.form.get("email_consent") != "1":
                        return redirect(url_for("cabinet_email", result="required" if ready else "disabled"), code=303)
                from io import BytesIO

                from numerology_bot.localized_catalog import LocalizationUnavailable
                locale=request.form.get("report_locale","ru")
                try:
                    if locale not in {"ru","uk","en"}:
                        raise ValueError("unsupported locale")
                    publication=asyncio.run(load_editorial(report.birth,locale))
                    pair=None
                    partner_raw=request.form.get("partner_birth","").strip()
                    if partner_raw:
                        from numerology_admin import feature_enabled
                        if not feature_enabled(db,"pair"):
                            abort(403)
                        if locale!="ru":
                            raise LocalizationUnavailable("Full expanded pair section is only available in Russian")
                        if request.form.get("partner_consent")!="1":
                            raise ValueError("partner consent required")
                        if action=="email" and request.form.get("pair_email_consent")!="1":
                            raise ValueError("pair email consent required")
                        partner=parse_birth(partner_raw)
                        from numerology_bot.paired_report import calculate_comparison
                        depth,_=asyncio.run(app.config["PAIR_DEPTH_CATALOG"].get())
                        pair=calculate_comparison(report.birth,partner,publication.rows,
                                                   publication.patterns["pairs"],depth)
                    pdf=publication.render(pair=pair)
                except LocalizationUnavailable:
                    publication=None
                    error="Полный отчёт на выбранном языке либо парный раздел ещё не опубликован. Выбери доступную редакцию."
                except ValueError:
                    publication=None
                    error = "Проверь даты и согласие на парный раздел (при отправке — также согласие на почту). Полный текст доступен ниже."
                else:
                    if action == "email":
                        from email_delivery import send_report
                        result = send_report(db, uid, "portrait", pdf)
                        return redirect(url_for("cabinet_email", result=result), code=303)
                    return send_file(
                        BytesIO(pdf),
                        mimetype="application/pdf",
                        as_attachment=True,
                        download_name="Numerology-portrait-v2.pdf",
                    )
            if report and action == "save":
                if request.form.get("confirm") != "1":
                    error = "Подтверди сохранение даты расчёта в личном кабинете."
                else:
                    with db():
                        db().execute("BEGIN IMMEDIATE")
                        exists = (
                            db()
                            .execute(
                                "SELECT id FROM numerology_reading WHERE user_id=? AND birth=?",
                                (uid, birth),
                            )
                            .fetchone()
                        )
                        if exists:
                            entry_id = exists[0]
                        else:
                            total = (
                                db()
                                .execute(
                                    "SELECT COUNT(*) FROM numerology_reading WHERE user_id=?",
                                    (uid,),
                                )
                                .fetchone()[0]
                            )
                            if total >= 50:
                                error = (
                                    "В архиве уже 50 расчётов. Удали ненужную запись."
                                )
                            else:
                                entry_id = (
                                    db()
                                    .execute(
                                        "INSERT INTO numerology_reading(user_id,birth,saved) VALUES(?,?,?)",
                                        (uid, birth, datetime.now(UTC).isoformat()),
                                    )
                                    .lastrowid
                                )
                    if not error:
                        return redirect(
                            url_for("cabinet_reading", id=entry_id), code=303
                        )
        visual_portrait = None
        if report:
            from numerology_portrait import portrait

            visual_portrait = portrait(parse_birth(birth))
            if publication is None:
                publication=asyncio.run(load_editorial(report.birth))
            editorial,source,rows,knowledge_source=publication.editorial,publication.source,publication.rows,publication.knowledge_source
            social,social_source,patterns=publication.social,publication.social_source,publication.patterns
        from commerce import access as commerce_access
        return render_template(
            "numerology_reading.html",
            payment=commerce_access(db, uid, parse_birth(birth).isoformat()) if report else None,
            report=report,
            portrait=visual_portrait,
            birth=birth,
            error=error,
            reading_id=reading_id,
            editorial=editorial,
            editorial_source=source,
            context_cases=cases_from_rows(editorial.number, rows) if editorial else (),
            matrix_detail=matrix_reading(report.counts, rows) if editorial else (),
            knowledge_source=knowledge_source,
            social=social,social_source=social_source,
            patterns=patterns, lines=line_reading(report.counts,patterns) if patterns else (),
            report_locales=app.config["LOCALIZED_CATALOG"].ready,
            today=datetime.now(UTC).date().isoformat(),
        ), 400 if error else 200

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.user:
            return redirect(
                url_for("cabinet" if app.config["SUITE_ENABLED"] else "graph"), code=303
            )
        error = None
        campaign = None
        if app.config["SUITE_ENABLED"]:
            from marketing import signup_campaign

            campaign = signup_campaign(request.form if request.method == "POST" else request.args)
        if request.method == "POST":
            login = request.form.get("login", "").strip().lower()
            password = request.form.get("password", "")
            invite = request.form.get("invite", "")
            if app.config["SUITE_ENABLED"]:
                from account_security import reserve

                if not reserve(db, "register", login[:24], limit=6, overall=60):
                    return render_template("portal.html", view="register", error="Слишком много попыток. Попробуй позже."), 429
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
                        if app.config["SUITE_ENABLED"]:
                            from marketing import record_registration

                            accepted = request.form.getlist("marketing_consent") == ["1"]
                            record_registration(db(), cur.lastrowid, campaign if accepted else None)
                    response=sign_in(cur.lastrowid)
                    if app.config["SUITE_ENABLED"]:
                        from notification_preferences import locale
                        session["notification_welcome"]=True
                        session["notification_locale"]=locale(request.form.get("notification_lang"))
                        if response.location in {url_for("duo_join"), url_for("duo_board")}:
                            return response
                        return redirect(url_for("notification_preferences"),303)
                    return response
                except sqlite3.IntegrityError:
                    error = "Этот логин уже занят."
        return render_template(
            "portal.html", view="register", error=error, signup_campaign=campaign,
        ), 400 if error else 200

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user:
            return redirect(
                url_for("cabinet" if app.config["SUITE_ENABLED"] else "graph"), code=303
            )
        error = None
        if request.method == "POST":
            name = request.form.get("login", "").strip().lower()
            password = request.form.get("password", "")
            if app.config["SUITE_ENABLED"]:
                from account_security import reserve

                if not reserve(db, "login", name[:24], limit=8):
                    return render_template("portal.html", view="login", error="Слишком много попыток. Попробуй через 10 минут."), 429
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
                if app.config["SUITE_ENABLED"]:
                    from account_security import clear_attempts

                    clear_attempts(db, "login", name[:24])
                return sign_in(row["id"])
            error = "Не удалось войти. Проверь логин и пароль."
        return render_template(
            "portal.html", view="login", error=error
        ), 400 if error else 200

    def owner_recovery_config():
        digest = app.config["OWNER_RECOVERY_DIGEST"]
        try:
            deadline = int(app.config["OWNER_RECOVERY_DEADLINE"])
        except (TypeError, ValueError):
            return None
        now = int(time.time())
        # Disabled by default; a time-bounded high-entropy code approved by the owner.
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or not now < deadline <= now + 86400:
            return None
        return digest, deadline

    @app.route("/owner-recovery", methods=["GET", "POST"])
    def owner_recovery():
        config = owner_recovery_config()
        if not config:
            abort(404)
        if g.user:
            return redirect(url_for("cabinet" if app.config["SUITE_ENABLED"] else "graph"), code=303)
        digest, deadline = config
        error = None
        login_name = None
        if db().execute("SELECT 1 FROM owner_recovery_used WHERE digest=?", (digest,)).fetchone():
            abort(404)
        action = request.form.get("action", "") if request.method == "POST" else ""
        if action == "verify":
            code = request.form.get("code", "")
            session.pop("owner_recovery", None)
            if len(code) != 32 or not secrets.compare_digest(hashlib.sha256(code.encode()).hexdigest(), digest):
                error = "Код недействителен или истёк."
            else:
                # Only the original closed pilot with a single unlinked account is eligible.
                rows = db().execute("SELECT id,login FROM account LIMIT 2").fetchall()
                if len(rows) != 1 or db().execute(
                    "SELECT 1 FROM telegram_link WHERE user_id=?", (rows[0]["id"],)
                ).fetchone():
                    error = "Автоматическое восстановление недоступно. Обратись к владельцу портала."
                else:
                    login_name = rows[0]["login"]
                    session["owner_recovery"] = [digest, rows[0]["id"], min(deadline, int(time.time()) + 600)]
        elif action == "reset":
            proof = session.get("owner_recovery")
            if not isinstance(proof, list) or len(proof) != 3 or proof[0] != digest or proof[2] < int(time.time()):
                abort(403)
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            if request.form.get("confirm_account") != "1" or not 12 <= len(password) <= 128 or password != confirm:
                error = "Подтверди аккаунт и дважды введи одинаковый пароль от 12 символов."
                row = db().execute("SELECT login FROM account WHERE id=?", (proof[1],)).fetchone()
                login_name = row["login"] if row else None
            else:
                new_hash = generate_password_hash(password)
                connection = db()
                try:
                    connection.execute("BEGIN IMMEDIATE")
                    rows = connection.execute("SELECT id,login FROM account LIMIT 2").fetchall()
                    if len(rows) != 1 or rows[0]["id"] != proof[1] or connection.execute(
                        "SELECT 1 FROM telegram_link WHERE user_id=?", (proof[1],)
                    ).fetchone() or not owner_recovery_config():
                        connection.rollback()
                        abort(409)
                    connection.execute(
                        "INSERT INTO owner_recovery_used(digest,user_id,epoch) VALUES(?,?,?)",
                        (digest, proof[1], secrets.token_urlsafe(24)),
                    )
                    connection.execute("UPDATE account SET password_hash=? WHERE id=?", (new_hash, proof[1]))
                    connection.execute("DELETE FROM telegram_pair WHERE user_id=?", (proof[1],))
                    connection.execute("DELETE FROM telegram_ticket WHERE user_id=?", (proof[1],))
                    connection.commit()
                except sqlite3.IntegrityError:
                    connection.rollback()
                    abort(409)
                return sign_in(proof[1])
        elif request.method == "POST":
            abort(400)
        return render_template(
            "portal.html", view="owner_recovery", error=error, login_name=login_name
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
            elif action == "advice_off" and app.config["SUITE_ENABLED"]:
                with db():
                    db().execute("DELETE FROM daily_advice_subscription WHERE user_id=?", (uid,))
                    db().execute("DELETE FROM daily_advice_attempt WHERE user_id=?", (uid,))
                return redirect(url_for("telegram_settings"), code=303)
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
            advice_subscription=db().execute("SELECT number,timezone,minute FROM daily_advice_subscription WHERE user_id=?", (uid,)).fetchone() if app.config["SUITE_ENABLED"] else None,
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
        tracks = (
            {k: v for k, v in TRACKS.items() if k in routes}
            if app.config["SUITE_ENABLED"]
            else TRACKS
        )
        return render_template(
            "portal.html", view="graph", tracks=tracks, routes=routes
        )

    @app.post("/tracks/<slug>/start")
    def start_track(slug):
        if app.config["SUITE_ENABLED"]:
            abort(403)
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
        if app.config["SUITE_ENABLED"]:
            abort(403)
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

    if app.config["SUITE_ENABLED"]:
        from account_security import register as register_account_security
        from advice_delivery import register as register_advice_delivery
        from advice_preview import register as register_advice_preview
        from change_route import register as register_change_route
        from commerce import register as register_commerce
        from daily_focus import register as register_focus
        from development_book import register as register_book
        from development_vector import register as register_vector
        from editorial_cms import register as register_editorial
        from email_delivery import register as register_email
        from footer_cms import register as register_footer
        from knowledge_admin import register as register_knowledge_admin
        from knowledge_health import register as register_knowledge_health
        from legal_center import PUBLIC_ENDPOINTS as LEGAL_ENDPOINTS
        from duo import register as register_duo
        from legal_center import register as register_legal
        from library_workspace import register as register_library
        from lila_portal import register as register_lila
        from marketing import register as register_marketing
        from news_campaigns import register as register_news_campaigns
        from notification_preferences import register as register_notifications
        from numerology_admin import register as register_admin
        from numerology_atlas import register as register_atlas
        from numerology_cycles import register as register_cycles
        from numerology_pair import register as register_pair
        from personality_lab import register as register_lab
        from personality_map import register as register_map
        from personality_verify import register as register_verify
        from portrait_catalog_admin import register as register_portrait_catalog
        from public_articles import PUBLIC_ENDPOINTS as ARTICLE_ENDPOINTS
        from public_articles import register as register_articles
        from public_encyclopedia import PUBLIC_ENDPOINTS as ENCYCLOPEDIA_ENDPOINTS
        from public_encyclopedia import register as register_encyclopedia
        from reflection_point import register as register_reflection
        from scientific_profile import register as register_profile
        from self_discovery import register as register_discovery
        from situation_library import register as register_situations
        from technical_api import register as register_technical_api
        from year_explorer import IMAGE_ENDPOINT, PREVIEW_ENDPOINTS
        from year_explorer import PUBLIC_ENDPOINTS as YEAR_ENDPOINTS
        from year_explorer import register as register_year

        register_lila(app, db)
        register_cycles(app, db)
        register_year(app)
        public_endpoints.update(YEAR_ENDPOINTS)
        public_endpoints.update(PREVIEW_ENDPOINTS)
        public_endpoints.add(IMAGE_ENDPOINT)
        feature_routes.update({endpoint: "cycles" for endpoint in (*YEAR_ENDPOINTS, *PREVIEW_ENDPOINTS, IMAGE_ENDPOINT)})
        register_pair(app, db)
        register_lab(app, db)
        register_reflection(app, db)
        register_profile(app, db)
        register_situations(app)
        register_book(app, db)
        register_email(app, db)
        register_notifications(app, db, bridge_enabled=enabled, pepper=pepper, api_bridge=api_bridge)
        register_map(app, db)
        register_change_route(app, db)
        register_vector(app, db)
        register_verify(app, db)
        register_admin(app, db)
        register_advice_preview(app, db)
        register_advice_delivery(app, db, bridge_enabled=enabled, pepper=pepper)
        register_knowledge_admin(app, db)
        register_portrait_catalog(app, db)
        register_knowledge_health(app, db)
        register_focus(app, db)
        register_articles(app, db)
        register_editorial(app, db)
        register_news_campaigns(app, db, bridge_enabled=enabled, pepper=pepper, api_bridge=api_bridge)
        register_encyclopedia(app, db)
        register_library(app, db)
        register_discovery(app, db)
        register_commerce(app, db)
        register_marketing(app, db)
        register_account_security(app, db, sign_in)
        register_technical_api(app, db)
        register_footer(app, db)
        register_legal(app)
        register_duo(app, db)
        public_endpoints.update(LEGAL_ENDPOINTS)
        public_endpoints.add("library_search")
        feature_routes["library_search"] = "public_library"
        public_endpoints.update(ARTICLE_ENDPOINTS)
        public_endpoints.update(ENCYCLOPEDIA_ENDPOINTS)
        feature_routes.update({endpoint: "public_library" for endpoint in ENCYCLOPEDIA_ENDPOINTS})
        if app.config["NUMEROLOGY_ATLAS_ENABLED"]:
            register_atlas(app, db)

        @app.get("/robots.txt")
        def robots():
            return Response("User-agent: *\nDisallow: /cabinet\nDisallow: /admin\nDisallow: /api\nDisallow: /graph\nDisallow: /telegram\nDisallow: /login\nDisallow: /register\nDisallow: /owner-recovery\nSitemap: https://numerologyportal-production.up.railway.app/sitemap.xml\n", mimetype="text/plain")

        @app.get("/sitemap.xml")
        def sitemap():
            from xml.etree.ElementTree import Element, SubElement, tostring

            from numerology_admin import feature_enabled, published_articles
            from learning_collections import sitemap_paths as learning_sitemap_paths
            from situation_cases import CASES

            from legal_content import DOCS

            paths = ["/", "/legal", *[f"/legal/{slug}" for slug in DOCS["uk"]]]
            if feature_enabled(db, "cycles"):
                paths.append("/year")
            if feature_enabled(db, "public_library"):
                paths += ["/learn", "/learn/matrix", "/learn/evidence", "/learn/practice",
                          "/learn/situations", "/articles"]
                paths += [f"/learn/numbers/{n}" for n in range(1, 10)]
                paths += learning_sitemap_paths()
                paths += [f"/learn/situations/{case.id}" for case in CASES]
                paths += [url_for("public_article", slug=row["slug"]) for row in published_articles(db)]
            if app.config["NUMEROLOGY_ATLAS_ENABLED"] and feature_enabled(db, "atlas"):
                paths += ["/atlas", "/atlas/lo-shu", "/atlas/arcana"]
            root = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
            for path in paths:
                SubElement(SubElement(root, "url"), "loc").text = "https://numerologyportal-production.up.railway.app" + path
            return Response(tostring(root, encoding="utf-8", xml_declaration=True), mimetype="application/xml")

    return app
