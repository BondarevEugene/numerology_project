"""Numerology's isolated administration plane; never queries private record payloads."""

import hashlib
import hmac
import json
import os
import re
from contextlib import contextmanager
from datetime import UTC, datetime

from flask import (
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

FEATURES = {
    "public_library": "Публичная библиотека статей",
    "daily_focus": "Фокус дня",
    "atlas": "Музей чисел",
    "personality": "Лаборатория личности",
    "scientific_profile": "Психологический профиль",
    "reflection": "Точка осмысления",
    "change_route": "Маршрут изменений",
    "cycles": "Личные циклы",
    "pair": "Пространство двоих",
    "portrait": "Личный портрет",
    "lila": "Лила",
    "development_book": "Книга развития",
    "situation_library": "Библиотека ситуаций",
}
SCOPE_ROLES = {"owner", "admin", "editor", "support"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS num_admin_access (
    user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
    role TEXT CHECK(role IN ('editor','support') OR role IS NULL),
    suspended INTEGER NOT NULL DEFAULT 0 CHECK(suspended IN (0,1))
);
CREATE TABLE IF NOT EXISTS num_admin_email (
    address TEXT PRIMARY KEY,
    user_id INTEGER REFERENCES account(id) ON DELETE SET NULL,
    granted_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS num_admin_owner (
    user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS num_admin_feature (
    key TEXT PRIMARY KEY, enabled INTEGER NOT NULL CHECK(enabled IN (0,1))
);
CREATE TABLE IF NOT EXISTS num_admin_feature_revision (
    id INTEGER PRIMARY KEY CHECK(id=1), counter INTEGER NOT NULL
);
INSERT OR IGNORE INTO num_admin_feature_revision VALUES(1,0);
CREATE TABLE IF NOT EXISTS num_admin_article (
    id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL, summary TEXT NOT NULL, body TEXT NOT NULL,
    live_title TEXT, live_summary TEXT, live_body TEXT, published_at TEXT,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS num_admin_audit (
    id INTEGER PRIMARY KEY, actor INTEGER NOT NULL,
    action TEXT NOT NULL, target TEXT NOT NULL, at TEXT NOT NULL
);
"""


def _now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def _strong(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{32,128}", value)) and len(set(value)) >= 12


def _separate(value, *others):
    cfg = current_app.config
    return _strong(value) and all(value != cfg.get(key) for key in (
        "SECRET_KEY", "PILOT_CODE", "TELEGRAM_BRIDGE_TOKEN", "TELEGRAM_PEPPER", *others
    ))


def _owner_config(db):
    """Only an explicitly configured, existing account can become owner."""
    cfg = current_app.config
    raw_id = str(cfg.get("NUMEROLOGY_ADMIN_OWNER_ID") or "")
    login = cfg.get("NUMEROLOGY_ADMIN_OWNER_LOGIN") or ""
    if raw_id:
        if login or not re.fullmatch(r"[1-9][0-9]{0,17}", raw_id):
            return None
        row = db().execute("SELECT id FROM account WHERE id=?", (int(raw_id),)).fetchone()
        return (row[0], None) if row else None
    secret = cfg.get("NUMEROLOGY_ADMIN_OWNER_SECRET") or ""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,23}", login) or not _separate(secret, "NUMEROLOGY_ADMIN_API_TOKEN", "NUMEROLOGY_ADMIN_WRITE_TOKEN"):
        return None
    row = db().execute("SELECT id FROM account WHERE login=?", (login,)).fetchone()
    return (row[0], hashlib.sha256(secret.encode()).hexdigest()) if row else None


def _owner_uid(db):
    config = _owner_config(db)
    if not config:
        return None
    uid, fingerprint = config
    if fingerprint is None:
        return uid
    row = db().execute("SELECT fingerprint FROM num_admin_owner WHERE user_id=?", (uid,)).fetchone()
    return uid if row and hmac.compare_digest(row[0], fingerprint) else None


def is_suspended(db, uid):
    if _owner_uid(db) == uid:
        return False
    row = db().execute("SELECT suspended FROM num_admin_access WHERE user_id=?", (uid,)).fetchone()
    return bool(row and row[0])


def role_for(db, uid):
    """An email grant is bound to one verified account, never to typed text."""
    owner = _owner_uid(db)
    if owner is None or uid is None:
        return None
    if uid == owner:
        return "owner"
    conn = db()
    row = conn.execute("SELECT role,suspended FROM num_admin_access WHERE user_id=?", (uid,)).fetchone()
    if row and row["suspended"]:
        return None
    if conn.execute(
        "SELECT 1 FROM num_admin_email r JOIN num_email_address e ON e.user_id=r.user_id AND e.address=r.address "
        "WHERE r.user_id=?", (uid,)
    ).fetchone():
        return "admin"
    return row["role"] if row else None


def admin_role(db):
    user = getattr(g, "user", None)
    return role_for(db, user["id"]) if user else None


def can_edit_knowledge(db):
    return admin_role(db) in {"owner", "admin", "editor"}


def claim_admin_email(conn, uid, address):
    """Only from successful OTP verification within its transaction; no role through form fields."""
    conn.execute(
        "UPDATE num_admin_email SET user_id=? WHERE address=? AND user_id IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM num_email_address WHERE address=? AND user_id<>?)",
        (uid, address, address, uid)
    )


def email_grants(db):
    return db().execute(
        "SELECT r.address,r.user_id,a.login,CASE WHEN e.user_id IS NOT NULL AND COALESCE(na.suspended,0)=0 "
        "THEN 'active' WHEN r.user_id IS NULL THEN 'pending' ELSE 'inactive' END AS state "
        "FROM num_admin_email r LEFT JOIN account a ON a.id=r.user_id "
        "LEFT JOIN num_email_address e ON e.user_id=r.user_id AND e.address=r.address "
        "LEFT JOIN num_admin_access na ON na.user_id=r.user_id ORDER BY r.address LIMIT 200"
    ).fetchall()


def feature_enabled(db, key):
    """Unknown flags fail closed; known flags default enabled, independent env gates still apply."""
    if key not in FEATURES:
        return False
    row = db().execute("SELECT enabled FROM num_admin_feature WHERE key=?", (key,)).fetchone()
    return row is None or bool(row[0])


def _feature_snapshot(db):
    rows = dict(db().execute(
        "SELECT key,enabled FROM num_admin_feature UNION ALL "
        "SELECT '__revision__',counter FROM num_admin_feature_revision WHERE id=1"
    ).fetchall())
    revision_number = rows.pop("__revision__")
    features = {key: bool(rows.get(key,1)) for key in FEATURES}
    payload = json.dumps([revision_number,features],sort_keys=True)
    return features, hashlib.sha256(payload.encode()).hexdigest()


def _set_feature(connection, db, key, state, actor):
    if feature_enabled(db,key) == state:
        return
    connection.execute("INSERT INTO num_admin_feature VALUES(?,?) ON CONFLICT(key) DO UPDATE SET enabled=excluded.enabled", (key,int(state)))
    connection.execute("UPDATE num_admin_feature_revision SET counter=counter+1 WHERE id=1")
    _audit(connection,actor,"feature."+("enable" if state else "disable"),key)


def published_articles(db):
    if not feature_enabled(db, "public_library"):
        return []
    return db().execute(
        "SELECT id,slug,live_title AS title,live_summary AS summary,live_body AS body,published_at "
        "FROM num_admin_article WHERE published_at IS NOT NULL ORDER BY published_at DESC,id DESC"
    ).fetchall()


def published_article(db, slug):
    if not feature_enabled(db, "public_library"):
        return None
    return db().execute(
        "SELECT id,slug,live_title AS title,live_summary AS summary,live_body AS body,published_at "
        "FROM num_admin_article WHERE slug=? AND published_at IS NOT NULL", (slug,)
    ).fetchone()


def _counts(db):
    # Only aggregate counts, no birth dates, individual histories, names, tokens or notes.
    connection = db()
    existing = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    tables = {
        "accounts": "account", "readings": "numerology_reading", "routes": "route",
        "telegram_links": "telegram_link", "observations": "numerology_observation",
        "lila_games": "lila_game", "reflections": "reflection_entry", "goals": "change_goal",
    }
    counts = {key: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
              for key, table in tables.items() if table in existing}
    counts["published_articles"] = connection.execute(
        "SELECT COUNT(*) FROM num_admin_article WHERE published_at IS NOT NULL").fetchone()[0]
    return counts


def _audit(connection, actor, action, target):
    connection.execute("INSERT INTO num_admin_audit(actor,action,target,at) VALUES(?,?,?,?)",
                       (actor, action, str(target), _now()))


@contextmanager
def _write(db, roles):
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        if admin_role(db) not in roles:
            abort(403)
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def _integer(name):
    value = request.form.get(name, "")
    if not re.fullmatch(r"[1-9][0-9]{0,17}", value):
        abort(400)
    return int(value)


def _text(name, maximum, *, required=True):
    value = request.form.get(name, "").strip()
    if len(value) > maximum or (required and not value):
        abort(400)
    return value


def _csrf():
    from flask import session
    expected = session.get("csrf", "")
    supplied = request.form.get("csrf", "")
    if not expected or not hmac.compare_digest(expected.encode(), supplied.encode()):
        abort(400)


def register(app, db):
    app.config.setdefault("NUMEROLOGY_ADMIN_OWNER_ID", os.getenv("NUMEROLOGY_ADMIN_OWNER_ID", ""))
    app.config.setdefault("NUMEROLOGY_ADMIN_OWNER_LOGIN", os.getenv("NUMEROLOGY_ADMIN_OWNER_LOGIN", ""))
    app.config.setdefault("NUMEROLOGY_ADMIN_OWNER_SECRET", os.getenv("NUMEROLOGY_ADMIN_OWNER_SECRET", ""))
    app.config.setdefault("NUMEROLOGY_ADMIN_API_TOKEN", os.getenv("NUMEROLOGY_ADMIN_API_TOKEN", ""))
    app.config.setdefault("NUMEROLOGY_ADMIN_WRITE_TOKEN", os.getenv("NUMEROLOGY_ADMIN_WRITE_TOKEN", ""))
    with app.app_context():
        db().executescript(SCHEMA)

    @app.get("/admin")
    def numerology_admin():
        role = admin_role(db)
        if role is None:
            config = _owner_config(db)
            if config and config[1] and getattr(g, "user", None) and g.user["id"] == config[0]:
                return render_template("numerology_admin.html", bootstrap=True)
            abort(404)
        connection = db()
        members = []
        if role in {"owner", "support"}:
            members = connection.execute(
                "SELECT a.id,a.login,na.role,COALESCE(na.suspended,0) AS suspended "
                "FROM account a LEFT JOIN num_admin_access na ON a.id=na.user_id ORDER BY a.id LIMIT 200"
            ).fetchall()
            members = [{**dict(member), "effective_role": role_for(db, member["id"])} for member in members]
        articles = []
        if role in {"owner", "admin", "editor"}:
            articles = connection.execute("SELECT * FROM num_admin_article ORDER BY id DESC LIMIT 100").fetchall()
        audit = connection.execute(
            "SELECT actor,action,target,at FROM num_admin_audit ORDER BY id DESC LIMIT 100"
        ).fetchall() if role == "owner" else []
        from account_security import data_requests, security_metrics
        from commerce import policy
        from email_delivery import configured, paused

        workshop_counts = None
        if role == "owner":
            # Only operational totals; never select a situation, choice, or note.
            workshop_counts = connection.execute(
                "SELECT COUNT(*) AS total,COALESCE(SUM(chosen IS NOT NULL),0) AS chosen,"
                "COALESCE(SUM(reviewed_at IS NOT NULL),0) AS reviewed FROM decision_worksheet"
            ).fetchone()
        return render_template("numerology_admin.html", role=role, counts=_counts(db),
                               workshop_counts=workshop_counts,
                               mail_configured=configured(), mail_paused=paused(db),
                               members=members, articles=articles, audit=audit, features=FEATURES,
                               feature_states={key: feature_enabled(db,key) for key in FEATURES},
                               owner_uid=_owner_uid(db),
                               grants=email_grants(db) if role == "owner" else [],
                               access_result=request.args.get("access_result"),
                               security_metrics=security_metrics(db) if role == "owner" else None,
                               data_requests=data_requests(db) if role == "owner" else [],
                               payment_policy=policy(db) if role == "owner" else None)

    @app.post("/admin/bootstrap")
    def numerology_admin_bootstrap():
        _csrf()
        connection = db()
        try:
            connection.execute("BEGIN IMMEDIATE")
            config = _owner_config(db)
            if not config or not config[1] or not getattr(g,"user",None) or g.user["id"] != config[0]:
                abort(404)
            if not hmac.compare_digest(hashlib.sha256(request.form.get("owner_secret","").encode()).hexdigest(), config[1]):
                abort(403)
            if _owner_uid(db) != config[0]:
                connection.execute("INSERT INTO num_admin_owner VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET fingerprint=excluded.fingerprint", config)
                _audit(connection, config[0], "owner.bootstrap", config[0])
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        return redirect(url_for("numerology_admin"),303)

    @app.post("/admin/access/email")
    def numerology_admin_email_access():
        _csrf()
        if admin_role(db) != "owner":
            abort(404)
        from email_delivery import normalize_address

        address = normalize_address(request.form.get("address", ""))
        action = request.form.get("action")
        result = "saved"
        if not address or action not in {"grant", "revoke"} or request.form.get("confirm") != "1":
            result = "invalid"
        else:
            with _write(db, {"owner"}) as conn:
                if action == "revoke":
                    conn.execute("DELETE FROM num_admin_email WHERE address=?", (address,))
                    _audit(conn, g.user["id"], "role.email.revoke", "email grant")
                    result = "revoked"
                else:
                    current = conn.execute("SELECT user_id FROM num_admin_email WHERE address=?", (address,)).fetchone()
                    matches = conn.execute("SELECT user_id FROM num_email_address WHERE address=? LIMIT 2", (address,)).fetchall()
                    if current:
                        result = "exists"
                    elif len(matches) > 1:
                        result = "ambiguous"
                    elif conn.execute("SELECT COUNT(*) FROM num_admin_email").fetchone()[0] >= 200:
                        result = "limit"
                    else:
                        uid = matches[0]["user_id"] if matches else None
                        conn.execute("INSERT INTO num_admin_email VALUES(?,?,?)", (address, uid, _now()))
                        _audit(conn, g.user["id"], "role.email.grant", uid or "pending email grant")
                        result = "saved" if uid else "pending"
        return redirect(url_for("numerology_admin", access_result=result, _anchor="roles"), 303)

    @app.post("/admin/access")
    def numerology_admin_access():
        _csrf()
        with _write(db, {"owner"}) as connection:
            user_id = _integer("user_id")
            target = connection.execute("SELECT 1 FROM account WHERE id=?", (user_id,)).fetchone()
            if not target or user_id == _owner_uid(db):
                abort(400)
            action = request.form.get("action","")
            if action == "role":
                role = request.form.get("role","")
                if role not in {"", "editor", "support"}:
                    abort(400)
                connection.execute("INSERT INTO num_admin_access(user_id,role) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET role=excluded.role",
                                   (user_id, role or None))
                _audit(connection, g.user["id"], "role."+(role or "client"), user_id)
            elif action in {"suspend","restore"}:
                connection.execute("INSERT INTO num_admin_access(user_id,suspended) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET suspended=excluded.suspended",
                                   (user_id, int(action == "suspend")))
                _audit(connection,g.user["id"],"access."+action,user_id)
            else:
                abort(400)
        return redirect(url_for("numerology_admin") + "#accounts",303)

    @app.post("/admin/features")
    def numerology_admin_features():
        _csrf()
        with _write(db, {"owner"}) as connection:
            key, state = request.form.get("key"), request.form.get("enabled")
            if key not in FEATURES or state not in {"0","1"}:
                abort(400)
            _set_feature(connection,db,key,state=="1",g.user["id"])
        return redirect(url_for("numerology_admin")+"#features",303)

    @app.post("/admin/articles")
    def numerology_admin_articles():
        from editorial_cms import archive_state, ensure_baseline, meta, publish, save_version, unpublish, validate_media

        _csrf()
        with _write(db, {"owner","admin","editor"}) as connection:
            action = request.form.get("action","")
            slug = _text("slug",80)
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*",slug):
                abort(400)
            ensure_baseline(connection,slug,g.user["id"])
            if action == "save":
                title, summary, body = _text("title",160), _text("summary",500), _text("body",2000)
                if archive_state(connection,slug):
                    abort(409)
                validate_media(connection,body,meta(connection,slug))
                connection.execute("INSERT INTO num_admin_article(slug,title,summary,body,updated_at) VALUES(?,?,?,?,?) "
                                   "ON CONFLICT(slug) DO UPDATE SET title=excluded.title,summary=excluded.summary,body=excluded.body,updated_at=excluded.updated_at",
                                   (slug,title,summary,body,_now()))
                save_version(connection,slug,g.user["id"],"legacy-save")
            elif action == "publish":
                publish(connection,slug,g.user["id"])
            elif action == "unpublish":
                unpublish(connection,slug,g.user["id"])
            else:
                abort(400)
            _audit(connection,g.user["id"],"article."+action,slug)
        return redirect(url_for("numerology_admin")+"#articles",303)

    @app.get("/api/admin/v1/status")
    @app.get("/api/ops/v1/status")
    def numerology_admin_api_status():
        token = app.config.get("NUMEROLOGY_ADMIN_API_TOKEN","")
        supplied = request.headers.get("Authorization","")
        if not _separate(token,"NUMEROLOGY_ADMIN_OWNER_SECRET","NUMEROLOGY_ADMIN_WRITE_TOKEN") or not _owner_uid(db):
            abort(404)
        if not hmac.compare_digest(supplied.encode(), ("Bearer "+token).encode()):
            abort(401)
        features, revision = _feature_snapshot(db)
        capabilities = ["aggregate:read"]
        if _separate(app.config.get("NUMEROLOGY_ADMIN_WRITE_TOKEN"),
                     "NUMEROLOGY_ADMIN_OWNER_SECRET","NUMEROLOGY_ADMIN_API_TOKEN"):
            capabilities.append("features:write")
        return jsonify({"version":"1","product":"numerology","scope":"aggregate:read","status":"ok",
                        "capabilities":capabilities,"counts":_counts(db),
                        "features":features,"revision":revision})

    @app.post("/api/ops/v1/features")
    def numerology_admin_api_features():
        token = app.config.get("NUMEROLOGY_ADMIN_WRITE_TOKEN","")
        if not _separate(token,"NUMEROLOGY_ADMIN_OWNER_SECRET","NUMEROLOGY_ADMIN_API_TOKEN"):
            abort(404)
        if not hmac.compare_digest(request.headers.get("Authorization","").encode(), ("Bearer "+token).encode()):
            abort(401)
        if not request.is_json:
            abort(415)
        data = request.get_json()
        if (not isinstance(data,dict) or set(data) != {"revision","flags"}
                or not isinstance(data["revision"],str)
                or not re.fullmatch(r"[0-9a-f]{64}",data["revision"])
                or not isinstance(data["flags"],dict) or not data["flags"]
                or any(key not in FEATURES or type(value) is not bool for key,value in data["flags"].items())):
            abort(400)
        connection = db()
        try:
            connection.execute("BEGIN IMMEDIATE")
            if _owner_uid(db) is None:
                abort(404)
            features, revision = _feature_snapshot(db)
            if not hmac.compare_digest(revision,data["revision"]):
                connection.rollback()
                return jsonify({"status":"conflict","features":features,"revision":revision}),409
            for key,state in data["flags"].items():
                # Actor zero is reserved for the authenticated ops service; no account identity.
                _set_feature(connection,db,key,state,0)
            features, revision = _feature_snapshot(db)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        return jsonify({"version":"1","product":"numerology","status":"ok","features":features,"revision":revision})
