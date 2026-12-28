"""Explicit, account-scoped report delivery; never an automatic mail campaign."""

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from flask import abort, current_app, g, redirect, render_template, request, session, url_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS num_email_address (
    user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
    address TEXT NOT NULL,
    verified_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS num_email_challenge (
    user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
    address TEXT NOT NULL,
    nonce TEXT NOT NULL,
    digest TEXT NOT NULL,
    expiration INTEGER NOT NULL,
    remaining INTEGER NOT NULL CHECK(remaining BETWEEN 0 AND 5)
);
CREATE TABLE IF NOT EXISTS num_email_settings (
    id INTEGER PRIMARY KEY CHECK(id=1),
    paused INTEGER NOT NULL CHECK(paused IN (0,1))
);
INSERT OR IGNORE INTO num_email_settings VALUES(1,0);
CREATE TABLE IF NOT EXISTS num_email_event (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    target TEXT NOT NULL,
    kind TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending','accepted','rejected','unknown')),
    created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS num_email_event_user_time ON num_email_event(user_id, created);
CREATE INDEX IF NOT EXISTS num_email_event_target_time ON num_email_event(target, created);
CREATE INDEX IF NOT EXISTS num_email_event_time ON num_email_event(created);
"""
KINDS = {"duo_invite": "Приглашение для двоих", "verification": "Подтверждение адреса", "portrait": "Личный портрет", "book": "Книга развития", "recovery": "Восстановление доступа"}
STATES = {"pending": "Запрос обрабатывается", "accepted": "Принято почтовым сервисом",
          "rejected": "Не принято почтовым сервисом", "unknown": "Результат неизвестен"}
RESULTS = {
    "code": "Код передан почтовому сервису. Проверь входящие письма и спам.",
    "verified": "Почта подтверждена. Теперь можно отправлять отчёты.",
    "wrong": "Код неверный или устарел. Проверь письмо или запроси новый код.",
    "removed": "Адрес удалён. Письма на него больше не отправляются.",
    "limit": "Лимит отправки исчерпан. Попробуй позже или скачай PDF.",
    "disabled": "Отправка не настроена или временно отключена. PDF можно скачать.",
    "required": "Сначала подтверди свой адрес и согласись на отправку документа.",
    "accepted": "Почтовый сервис принял отчёт. Проверь входящие письма и спам.",
    "rejected": "Почтовый сервис не принял запрос. Документ можно скачать.",
    "unknown": "Не удалось подтвердить ответ сервиса. Проверь почту; автоматической повторной отправки не будет.",
}
MAX_PDF_BYTES = 2 * 1024 * 1024


def normalize_address(raw):
    """Conservative ASCII mailboxes; reject display names, lists and header injection."""
    if not isinstance(raw, str):
        return None
    raw = raw.strip()
    if len(raw) > 254 or not raw.isascii() or raw.count("@") != 1:
        return None
    local, domain = raw.rsplit("@", 1)
    if len(local) > 64 or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+", local):
        return None
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return None
    labels = domain.lower().split(".")
    if len(labels) < 2 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in labels):
        return None
    return local + "@" + domain.lower()


def configured():
    cfg = current_app.config
    return bool(cfg["EMAIL_DELIVERY_ENABLED"] and normalize_address(cfg["EMAIL_FROM"])
                and (cfg["EMAIL_API_KEY"] or (cfg["TESTING"] and cfg.get("EMAIL_TRANSPORT"))))


def _hash(*parts):
    key = str(current_app.config["SECRET_KEY"]).encode()
    return hmac.new(key, json.dumps(parts, ensure_ascii=True).encode(), hashlib.sha256).hexdigest()


def _address(db, uid):
    row = db().execute("SELECT address FROM num_email_address WHERE user_id=?", (uid,)).fetchone()
    return row[0] if row else None


def paused(db):
    return bool(db().execute("SELECT paused FROM num_email_settings WHERE id=1").fetchone()[0])


def enabled(db):
    return configured() and not paused(db)


def readiness(db, uid):
    return enabled(db), _address(db, uid)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _transport(address, subject, body, filename=None, pdf=None):
    cfg = current_app.config
    if pdf is not None and (not pdf.startswith(b"%PDF-") or len(pdf) > MAX_PDF_BYTES):
        return "rejected"
    if cfg["TESTING"] and cfg.get("EMAIL_TRANSPORT"):
        result = cfg["EMAIL_TRANSPORT"](address, subject, body, filename, pdf)
        return result if result in {"accepted", "rejected", "unknown"} else "unknown"
    payload = {"sender": {"name": "Numerology", "email": cfg["EMAIL_FROM"]},
               "to": [{"email": address}], "subject": subject, "textContent": body}
    if pdf is not None:
        payload["attachment"] = [{"name": filename, "content": base64.b64encode(pdf).decode("ascii")}]
    req = Request("https://api.brevo.com/v3/smtp/email", data=json.dumps(payload).encode(),
                  headers={"api-key": cfg["EMAIL_API_KEY"], "Content-Type": "application/json",
                           "Accept": "application/json"}, method="POST")
    try:
        with build_opener(NoRedirect()).open(req, timeout=12) as response:
            result = json.loads(response.read(8192))
            return "accepted" if response.status == 201 and isinstance(result, dict) and result.get("messageId") else "unknown"
    except HTTPError as error:
        return "rejected" if 400 <= error.code < 500 else "unknown"
    except (URLError, OSError, ValueError, TypeError):
        return "unknown"


def _reserve(conn, uid, address, kind, now):
    """Call under BEGIN IMMEDIATE so concurrent requests cannot bypass limits."""
    target = _hash("email-target", address.casefold())
    conn.execute("DELETE FROM num_email_event WHERE created < ?", (now - 30*86400,))
    conn.execute("UPDATE num_email_event SET state='unknown' WHERE state='pending' AND created<?",
                 (now-120,))
    conn.execute("DELETE FROM num_email_challenge WHERE expiration < ?", (now,))
    if conn.execute("SELECT 1 FROM num_email_event WHERE user_id=? AND created>?",
                    (uid, now-60)).fetchone():
        return None
    for clause, params, limit in (
        ("user_id=? AND created>?", (uid, now-3600), 4),
        ("target=? AND created>?", (target, now-86400), 8),
        ("user_id=? AND created>?", (uid, now-86400), 8),
        ("created>?", (now-86400,), 80),
    ):
        if conn.execute(f"SELECT count(*) FROM num_email_event WHERE {clause}", params).fetchone()[0] >= limit:
            return None
    event = secrets.token_urlsafe(18)
    conn.execute("INSERT INTO num_email_event VALUES (?,?,?,?,?,?)",
                 (event, uid, target, kind, "pending", now))
    return event


def _finish(conn, event, result):
    with conn:
        conn.execute("UPDATE num_email_event SET state=? WHERE id=? AND state='pending'", (result, event))


def send_report(db, uid, kind, pdf):
    """Send only to the current verified recipient after an explicit user action."""
    if kind not in {"portrait", "book"} or not enabled(db):
        return "disabled"
    if request.form.get("email_consent") != "1":
        return "required"
    conn = db()
    now = int(time.time())
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        address = _address(db, uid)
        if not address:
            return "required"
        if paused(db):
            return "disabled"
        event = _reserve(conn, uid, address, kind, now)
    if not event:
        return "limit"
    name = "Numerology-portrait.pdf" if kind == "portrait" else "Numerology-development-book.pdf"
    title = KINDS[kind]
    result = _transport(address, f"Numerology · {title}",
                        "Ты запросил отправку этого PDF в своём кабинете Numerology. "
                        "Вложение может содержать личные сведения. Не пересылай его без необходимости.",
                        name, pdf)
    _finish(conn, event, result)
    return result


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)
        g.pop("db").close()

    @app.context_processor
    def email_context():
        if not g.user:
            return {"email_available": False, "email_verified": None}
        available, address = readiness(db, g.user["id"])
        return {"email_available": available, "email_verified": address}

    @app.post("/admin/email/switch")
    def admin_email_switch():
        from numerology_admin import _audit, _write, admin_role

        if admin_role(db) != "owner":
            abort(404)
        state = request.form.get("paused")
        if state not in {"0", "1"}:
            abort(400)
        with _write(db, {"owner"}) as conn:
            conn.execute("UPDATE num_email_settings SET paused=? WHERE id=1", (int(state),))
            _audit(conn, g.user["id"], "email.pause" if state == "1" else "email.resume", "email_delivery")
        return redirect(url_for("numerology_admin", _anchor="email"), code=303)

    @app.route("/cabinet/email", methods=["GET", "POST"])
    def cabinet_email():
        if not g.user:
            return redirect(url_for("login"))
        uid = g.user["id"]
        conn = db()
        now = int(time.time())
        if request.method == "POST":
            action = request.form.get("action")
            if action == "remove":
                with conn:
                    conn.execute("DELETE FROM num_email_address WHERE user_id=?", (uid,))
                    conn.execute("DELETE FROM num_password_reset WHERE user_id=?", (uid,))
                    conn.execute("DELETE FROM num_email_challenge WHERE user_id=?", (uid,))
                result = "removed"
            elif not enabled(db):
                result = "disabled"
            elif action == "request":
                address = normalize_address(request.form.get("address", ""))
                if not address or request.form.get("consent") != "1":
                    abort(400)
                nonce, code = secrets.token_urlsafe(18), f"{secrets.randbelow(1000000):06d}"
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    event = _reserve(conn, uid, address, "verification", now)
                    if event:
                        conn.execute("INSERT INTO num_email_challenge VALUES (?,?,?,?,?,5) "
                                     "ON CONFLICT(user_id) DO UPDATE SET address=excluded.address,nonce=excluded.nonce,"
                                     "digest=excluded.digest,expiration=excluded.expiration,remaining=5",
                                     (uid, address, nonce, _hash("verification", uid, address, nonce, code), now+600))
                if not event:
                    result = "limit"
                else:
                    state = _transport(address, "Numerology · Подтверждение почты",
                                       f"Код подтверждения: {code}. Действует 10 минут. "
                                       "Если ты не запрашивал подтверждение, просто проигнорируй письмо.")
                    _finish(conn, event, state)
                    if state == "rejected":
                        with conn:
                            conn.execute("DELETE FROM num_email_challenge WHERE user_id=? AND nonce=?", (uid, nonce))
                    result = "code" if state == "accepted" else state
            elif action == "verify":
                supplied = request.form.get("code", "")
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    row = conn.execute("SELECT * FROM num_email_challenge WHERE user_id=?", (uid,)).fetchone()
                    if not row or now >= row["expiration"] or row["remaining"] < 1:
                        conn.execute("DELETE FROM num_email_challenge WHERE user_id=?", (uid,))
                        result = "wrong"
                    elif re.fullmatch(r"[0-9]{6}", supplied) and hmac.compare_digest(
                        row["digest"], _hash("verification", uid, row["address"], row["nonce"], supplied)
                    ):
                        conn.execute("INSERT INTO num_email_address VALUES (?,?,?) "
                                     "ON CONFLICT(user_id) DO UPDATE SET address=excluded.address,verified_at=excluded.verified_at",
                                     (uid, row["address"], now))
                        from numerology_admin import claim_admin_email

                        claim_admin_email(conn, uid, row["address"])
                        conn.execute("DELETE FROM num_password_reset WHERE user_id=?", (uid,))
                        conn.execute("DELETE FROM num_email_challenge WHERE user_id=?", (uid,))
                        result = "verified"
                    else:
                        conn.execute("UPDATE num_email_challenge SET remaining=remaining-1 WHERE user_id=?", (uid,))
                        result = "wrong"
            else:
                abort(400)
            if result == "verified" and session.get("duo_pending"):
                return redirect(url_for("duo_join"), 303)
            return redirect(url_for("cabinet_email", result=result), code=303)
        with conn:
            conn.execute("DELETE FROM num_email_challenge WHERE user_id=? AND expiration<=?", (uid, now))
            conn.execute("UPDATE num_email_event SET state='unknown' WHERE user_id=? AND state='pending' AND created<?",
                         (uid, now-120))
        pending = conn.execute("SELECT address FROM num_email_challenge WHERE user_id=? AND remaining>0",
                               (uid,)).fetchone()
        history = [
            {"kind": KINDS[row["kind"]], "state": STATES[row["state"]],
             "at": datetime.fromtimestamp(row["created"], UTC).strftime("%d.%m.%Y %H:%M UTC")}
            for row in conn.execute(
                "SELECT kind,state,created FROM num_email_event WHERE user_id=? AND created>=? "
                "ORDER BY created DESC LIMIT 25", (uid, now-30*86400)
            )
        ]
        return render_template("email_delivery.html", pending=pending,
                               history=history, message=RESULTS.get(request.args.get("result")))
