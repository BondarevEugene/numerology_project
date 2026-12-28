"""Account protection for Numerology, independent of OmniFactory and Telegram."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import UTC, datetime

from flask import (
    abort,
    current_app,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS num_auth_attempt (
    scope TEXT NOT NULL, identity TEXT NOT NULL, at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS num_auth_attempt_lookup ON num_auth_attempt(scope,identity,at);
CREATE INDEX IF NOT EXISTS num_auth_attempt_time ON num_auth_attempt(at);
CREATE TABLE IF NOT EXISTS num_password_reset (
    user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
    address TEXT NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL,
    expires INTEGER NOT NULL, remaining INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS num_data_request (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('pending','reviewed','cancelled')),
    created INTEGER NOT NULL, updated INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS num_data_open ON num_data_request(user_id) WHERE status IN ('pending','reviewed');
"""
NOTICE = {
    "sent": "Если аккаунт и подтверждённая почта доступны, код отправлен. Проверьте входящие и спам.",
    "unavailable": "Восстановление по почте пока отключено. Если ранее привязан Telegram, можно войти через бота.",
    "wrong": "Не удалось восстановить пароль. Проверьте данные или запросите новый код.",
    "changed": "Пароль изменён. Прежние сеансы завершены. Войдите с новым паролем.",
    "requested": "Запрос на удаление передан владельцу. Данные пока не удалены.",
    "cancelled": "Запрос отменён.",
    "password": "Пароль изменён, остальные сеансы завершены.",
    "sessions": "Другие сеансы завершены.",
    "limited": "Слишком много попыток. Попробуйте через несколько минут.",
}


def key(*values):
    return hmac.new(str(current_app.config["SECRET_KEY"]).encode(),
                    json.dumps(values, ensure_ascii=True).encode(), hashlib.sha256).hexdigest()


def reserve(db, scope, identity, *, limit=8, window=600, overall=180):
    """Serialize quota reservation; no raw email, login or IP stored."""
    conn = db()
    now = int(time.time())
    hashed = key("attempt", scope, identity)
    # Remote address may be a shared proxy; use it only for a generous global bound.
    origin = key("origin", scope, request.remote_addr or "unknown")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM num_auth_attempt WHERE at<?", (now-86400,))
        for bucket, digest, cap in ((scope, hashed, limit), (scope+":source", origin, overall)):
            if conn.execute("SELECT count(*) FROM num_auth_attempt WHERE scope=? AND identity=? AND at>?",
                            (bucket, digest, now-window)).fetchone()[0] >= cap:
                return False
        conn.executemany("INSERT INTO num_auth_attempt VALUES(?,?,?)",
                         [(scope, hashed, now), (scope+":source", origin, now)])
    return True


def clear_attempts(db, scope, identity):
    with db():
        db().execute("DELETE FROM num_auth_attempt WHERE scope=? AND identity=?",
                     (scope,key("attempt",scope,identity)))


def rotate(conn, uid):
    """Revoke every prior signed session via the existing per-account recovery epoch."""
    epoch = secrets.token_urlsafe(24)
    conn.execute("INSERT INTO owner_recovery_used(digest,user_id,epoch) VALUES(?,?,?)",
                 (secrets.token_hex(32),uid,epoch))
    conn.execute("DELETE FROM telegram_pair WHERE user_id=?", (uid,))
    conn.execute("DELETE FROM telegram_ticket WHERE user_id=?", (uid,))
    return epoch


def data_requests(db):
    return db().execute(
        "SELECT r.id,r.user_id,r.status,r.created,a.login FROM num_data_request r JOIN account a ON a.id=r.user_id "
        "WHERE r.status IN ('pending','reviewed') ORDER BY r.created LIMIT 100"
    ).fetchall()


def security_metrics(db):
    conn=db()
    return {
        "requests": conn.execute("SELECT count(*) FROM num_data_request WHERE status='pending'").fetchone()[0],
        "verified": conn.execute("SELECT count(*) FROM num_email_address").fetchone()[0],
    }


def export_account(conn, uid):
    tables = {
        "route", "numerology_reading", "change_goal", "change_review", "daily_focus_entry", "lila_game",
        "personality_checkin", "personality_experiment", "reflection_entry", "profile_ipip", "profile_ipip_draft",
        "profile_preferences", "num_library_save", "self_discovery_day", "numerology_observation",
        "personality_map_selection", "num_email_address", "num_data_request", "decision_worksheet", "decision_revision",
        "personality_hypothesis_observation", "development_vector",
    }
    output = {
        "format":"numerology-account-export-v1",
        "created":datetime.now(UTC).isoformat(),
        "account":dict(conn.execute("SELECT id,login FROM account WHERE id=?", (uid,)).fetchone()),
        "records":{table:[dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE user_id=?", (uid,))]
                   for table in sorted(tables)},
    }
    output["records"]["lila_move"] = [dict(r) for r in conn.execute(
        "SELECT m.* FROM lila_move m JOIN lila_game g ON g.id=m.game_id WHERE g.user_id=?", (uid,))]
    output["records"]["change_goal_experiment"] = [dict(r) for r in conn.execute(
        "SELECT l.* FROM change_goal_experiment l JOIN change_goal g ON g.id=l.goal_id "
        "JOIN personality_experiment e ON e.id=l.experiment_id WHERE g.user_id=? AND e.user_id=?", (uid,uid))]
    for table in ("development_vector_day", "development_vector_review"):
        output["records"][table] = [dict(r) for r in conn.execute(
            f"SELECT child.* FROM {table} child JOIN development_vector v ON v.id=child.vector_id WHERE v.user_id=?",
            (uid,))]
    # Delivery metadata belongs to the account; transport identifiers and tokens do not.
    output["records"]["daily_advice_subscription"] = [dict(r) for r in conn.execute(
        "SELECT number,timezone,minute,topics,first_day FROM daily_advice_subscription WHERE user_id=?", (uid,))]
    output["records"]["daily_advice_attempt"] = [dict(r) for r in conn.execute(
        "SELECT day,state FROM daily_advice_attempt WHERE user_id=?", (uid,))]
    output["records"]["orders"] = [dict(r) for r in conn.execute(
        "SELECT o.reference,o.product,o.amount_minor,o.currency,o.state,o.created,o.paid_at,s.birth "
        "FROM num_commerce_order o JOIN num_commerce_subject s ON s.reference=o.reference AND s.user_id=o.user_id "
        "WHERE o.user_id=?", (uid,))]
    return output


def register(app, db, sign_in):
    with app.app_context():
        db().executescript(SCHEMA)
        g.pop("db").close()

    @app.route("/password-recovery", methods=["GET","POST"])
    def password_recovery():
        from email_delivery import _address, _finish, _reserve, _transport, enabled

        if g.user:
            return redirect(url_for("account_security"),303)
        message = NOTICE.get(request.args.get("result"))
        ready = enabled(db)
        if request.method == "POST":
            name = request.form.get("login","").strip().lower()[:24]
            action = request.form.get("action")
            if not ready:
                return redirect(url_for("password_recovery",result="unavailable"),303)
            if action == "request":
                # Responses do not reveal whether a login or verified email exists.
                if not reserve(db,"recovery-request",name,limit=3,window=3600,overall=60):
                    return redirect(url_for("password_recovery",result="sent"),303)
                conn = db()
                event = address = code = None
                now=int(time.time())
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    row = conn.execute("SELECT id FROM account WHERE login=?", (name,)).fetchone()
                    if row:
                        address = _address(db,row["id"])
                        if address:
                            event = _reserve(conn,row["id"],address,"recovery",now)
                            if event:
                                code=f"{secrets.randbelow(100_000_000):08d}"
                                nonce=secrets.token_urlsafe(16)
                                conn.execute(
                                    "INSERT INTO num_password_reset VALUES(?,?,?,?,?,5) ON CONFLICT(user_id) DO UPDATE SET "
                                    "address=excluded.address,nonce=excluded.nonce,digest=excluded.digest,expires=excluded.expires,remaining=5",
                                    (row["id"],address,nonce,key("reset",row["id"],address,nonce,code),now+600))
                if event:
                    result=_transport(address,"Numerology · Восстановление доступа",
                                      f"Код восстановления: {code}. Действует 10 минут. Не передавайте его другим.")
                    _finish(conn,event,result)
                return redirect(url_for("password_recovery",result="sent"),303)
            if action != "reset":
                abort(400)
            if not reserve(db,"recovery-reset",name,limit=8,window=600,overall=90):
                return redirect(url_for("password_recovery",result="wrong"),303)
            password=request.form.get("password","")
            code=request.form.get("code","")
            if not 12<=len(password)<=128 or password!=request.form.get("repeat","") or not re.fullmatch(r"[0-9]{8}",code):
                return redirect(url_for("password_recovery",result="wrong"),303)
            conn=db()
            changed=False
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row=conn.execute(
                    "SELECT r.*,a.id FROM num_password_reset r JOIN account a ON a.id=r.user_id "
                    "JOIN num_email_address e ON e.user_id=a.id AND e.address=r.address WHERE a.login=?", (name,)).fetchone()
                if row and row["expires"]>int(time.time()) and row["remaining"]>0:
                    if hmac.compare_digest(row["digest"],key("reset",row["id"],row["address"],row["nonce"],code)):
                        conn.execute("UPDATE account SET password_hash=? WHERE id=?", (generate_password_hash(password),row["id"]))
                        conn.execute("DELETE FROM num_password_reset WHERE user_id=?", (row["id"],))
                        rotate(conn,row["id"])
                        changed=True
                    else:
                        conn.execute("UPDATE num_password_reset SET remaining=remaining-1 WHERE user_id=?", (row["id"],))
            if changed:
                session.clear()
                return redirect(url_for("password_recovery",result="changed"),303)
            return redirect(url_for("password_recovery",result="wrong"),303)
        return render_template("account_security.html", recovery=True, message=message, ready=ready)

    @app.route("/cabinet/security",methods=["GET","POST"])
    def account_security():
        from numerology_admin import _owner_uid

        if not g.user:
            return redirect(url_for("login"),303)
        uid=g.user["id"]
        if request.method=="POST":
            action=request.form.get("action")
            if not reserve(db,"security",str(uid),limit=8,overall=120):
                return redirect(url_for("account_security",result="limited"),303)
            current=request.form.get("current","")
            conn=db()
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row=conn.execute("SELECT password_hash FROM account WHERE id=?", (uid,)).fetchone()
                if not 12<=len(current)<=128 or not check_password_hash(row[0],current):
                    abort(403)
                if action=="password":
                    password=request.form.get("password","")
                    if not 12<=len(password)<=128 or password!=request.form.get("repeat","") or password==current:
                        abort(400)
                    conn.execute("UPDATE account SET password_hash=? WHERE id=?", (generate_password_hash(password),uid))
                    conn.execute("DELETE FROM num_password_reset WHERE user_id=?",(uid,))
                    epoch=rotate(conn,uid)
                elif action=="sessions":
                    epoch=rotate(conn,uid)
                    conn.execute("DELETE FROM num_password_reset WHERE user_id=?",(uid,))
                elif action=="export":
                    if request.form.get("confirm")!="1":
                        abort(400)
                    data=export_account(conn,uid)
                elif action=="delete-request":
                    if _owner_uid(db)==uid or request.form.get("confirm")!="1":
                        abort(400)
                    now=int(time.time())
                    conn.execute("INSERT OR IGNORE INTO num_data_request(user_id,status,created,updated) VALUES(?,'pending',?,?)",(uid,now,now))
                elif action=="cancel-delete":
                    conn.execute("UPDATE num_data_request SET status='cancelled',updated=? WHERE user_id=? AND status IN ('pending','reviewed')",(int(time.time()),uid))
                else:
                    abort(400)
            if action in {"password","sessions"}:
                # Change the current session's epoch only after committing; copied old cookies expire.
                session["recovery_epoch"]=epoch
                return redirect(url_for("account_security",result=action),303)
            if action=="export":
                response=app.response_class(json.dumps(data,ensure_ascii=False,indent=2),mimetype="application/json")
                response.headers["Content-Disposition"]='attachment; filename="Numerology-my-data.json"'
                return response
            return redirect(url_for("account_security",result="requested" if action=="delete-request" else "cancelled"),303)
        pending=db().execute("SELECT status FROM num_data_request WHERE user_id=? AND status IN ('pending','reviewed')",(uid,)).fetchone()
        return render_template("account_security.html",recovery=False,message=NOTICE.get(request.args.get("result")),
                               pending=pending,owner=_owner_uid(db)==uid)

    @app.post("/admin/data-requests")
    def admin_data_request():
        from numerology_admin import _audit, _write, admin_role

        if admin_role(db)!="owner":
            abort(404)
        rid=request.form.get("id",type=int)
        if not rid or request.form.get("confirm")!="1":
            abort(400)
        with _write(db,{"owner"}) as conn:
            if not conn.execute("UPDATE num_data_request SET status='reviewed',updated=? WHERE id=? AND status='pending'",
                                (int(time.time()),rid)).rowcount:
                abort(409)
            _audit(conn,g.user["id"],"data-request.review",rid)
        return redirect(url_for("numerology_admin",_anchor="security"),303)
