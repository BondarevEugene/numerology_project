"""Private opt-in delivery queue. Production sending is off until owner publishes."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import Fernet, InvalidToken
from flask import abort, jsonify, redirect, render_template, request, url_for
from numerology_admin import admin_role, is_suspended
from numerology_bot.daily_advice import DOMAINS, PATH, format_preview, preview_daily
from telegram_bridge import identity

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_advice_control (
 id INTEGER PRIMARY KEY CHECK(id=1), published_hash TEXT NOT NULL, enabled INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_advice_subscription (
 user_id INTEGER PRIMARY KEY REFERENCES telegram_link(user_id) ON DELETE CASCADE,
 encrypted_chat BLOB NOT NULL, number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 9),
 timezone TEXT NOT NULL, minute INTEGER NOT NULL, topics TEXT NOT NULL, first_day TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_advice_attempt (
 user_id INTEGER NOT NULL REFERENCES telegram_link(user_id) ON DELETE CASCADE,
 day TEXT NOT NULL, ticket TEXT NOT NULL UNIQUE, created INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('claimed','sent','failed','unknown','blocked','skipped')),
 PRIMARY KEY(user_id,day)
);
"""


def revision():
    return hashlib.sha256(PATH.read_bytes()).hexdigest()


def settings(number, zone, at, topics):
    if type(number) is not int or not 1 <= number <= 9:
        raise ValueError("number")
    if not isinstance(zone, str) or len(zone)>64 or not re.fullmatch(r"[A-Za-z0-9_+/-]+",zone):
        raise ValueError("timezone")
    if not isinstance(at,str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]",at):
        raise ValueError("time")
    if not isinstance(topics,list) or not topics or any(not isinstance(t,str) or t not in DOMAINS for t in topics):
        raise ValueError("topics")
    z=ZoneInfo(zone)
    return z, int(at[:2])*60+int(at[3:]), ",".join(d for d in DOMAINS if d in topics)


def register(app, db, *, bridge_enabled, pepper):
    token=app.config.get("DAILY_ADVICE_TOKEN",os.getenv("NUMEROLOGY_ADVICE_DELIVERY_TOKEN",""))
    key=app.config.get("DAILY_ADVICE_KEY",os.getenv("NUMEROLOGY_ADVICE_ENCRYPTION_KEY",""))
    configured=bool(bridge_enabled and re.fullmatch(r"[A-Za-z0-9_-]{32,128}",token)
                    and token not in (pepper,app.config["TELEGRAM_BRIDGE_TOKEN"],app.config["SECRET_KEY"],app.config["PILOT_CODE"],key))
    try:
        cipher=Fernet(key.encode()) if configured else None
    except (ValueError, TypeError):
        cipher=None
    with app.app_context():
        db().executescript(SCHEMA)

    def active():
        row=db().execute("SELECT published_hash,enabled FROM daily_advice_control WHERE id=1").fetchone()
        return bool(cipher and row and row[1] and hmac.compare_digest(row[0],revision()))

    def auth():
        if not cipher:
            abort(404)
        if not hmac.compare_digest(request.headers.get("Authorization","").encode(),("Bearer "+token).encode()):
            abort(403)
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict):
            abort(400)
        return payload

    def linked(chat):
        try:
            ident=identity(pepper,chat)
        except ValueError:
            abort(400)
        row=db().execute("SELECT user_id FROM telegram_link WHERE identity=?",(ident,)).fetchone()
        return row[0] if row else None

    @app.post("/api/advice/v1/<action>")
    def advice_service(action):
        payload=auth()
        conn=db()
        now=datetime.now(UTC)
        if action=="subscribe":
            if set(payload)!={"chat","number","timezone","time","topics","locale"} or payload["locale"]!="ru":
                abort(400)
            try:
                zone,minute,topics=settings(payload["number"],payload["timezone"],payload["time"],payload["topics"])
            except (ValueError,ZoneInfoNotFoundError):
                abort(400)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                uid=linked(payload["chat"])
                if uid is None or is_suspended(db,uid):
                    return jsonify(status="not_linked")
                if not active():
                    return jsonify(status="paused")
                first=(now.astimezone(zone).date()+timedelta(days=1)).isoformat()
                conn.execute("INSERT INTO daily_advice_subscription VALUES(?,?,?,?,?,?,?) "
                             "ON CONFLICT(user_id) DO UPDATE SET encrypted_chat=excluded.encrypted_chat,"
                             "number=excluded.number,timezone=excluded.timezone,minute=excluded.minute,"
                             "topics=excluded.topics,first_day=excluded.first_day",
                             (uid,cipher.encrypt(str(payload["chat"]).encode()),payload["number"],zone.key,minute,topics,first))
            return jsonify(status="subscribed",first_day=first)
        if action=="unsubscribe":
            if set(payload)!={"chat"}:
                abort(400)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                uid=linked(payload["chat"])
                if uid is not None:
                    conn.execute("DELETE FROM daily_advice_subscription WHERE user_id=?",(uid,))
                    conn.execute("DELETE FROM daily_advice_attempt WHERE user_id=?",(uid,))
            return jsonify(status="unsubscribed")
        if action=="claim":
            if payload:
                abort(400)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("DELETE FROM daily_advice_attempt WHERE created<?",(int(now.timestamp())-30*86400,))
                conn.execute("UPDATE daily_advice_attempt SET state='unknown' WHERE state='claimed' AND created<?",
                             (int(now.timestamp())-300,))
                if not active():
                    return jsonify(status="paused")
                rows=conn.execute("SELECT * FROM daily_advice_subscription ORDER BY user_id").fetchall()
                for sub in rows:
                    uid=sub["user_id"]
                    if is_suspended(db,uid):
                        continue
                    try:
                        local=now.astimezone(ZoneInfo(sub["timezone"]))
                        chat=int(cipher.decrypt(sub["encrypted_chat"]).decode())
                    except (InvalidToken,ValueError,ZoneInfoNotFoundError):
                        continue
                    day=local.date().isoformat()
                    elapsed=local.hour*60+local.minute-sub["minute"]
                    if day<sub["first_day"] or not 0<=elapsed<60:
                        continue
                    # Same local day AND minimum 20 hours between attempts (timezone changes).
                    if conn.execute("SELECT 1 FROM daily_advice_attempt WHERE user_id=? AND (day=? OR created>?)",
                                    (uid,day,int(now.timestamp())-72000)).fetchone():
                        continue
                    if linked(chat)!=uid:
                        continue
                    card=preview_daily(sub["number"],local.date(),topics=sub["topics"].split(","))
                    ticket=secrets.token_urlsafe(24)
                    conn.execute("INSERT INTO daily_advice_attempt VALUES(?,?,?,?,?)",
                                 (uid,day,ticket,int(now.timestamp()),"claimed"))
                    return jsonify(status="ready",chat=chat,ticket=ticket,text=format_preview(card))
            return jsonify(status="empty")
        if action=="ack":
            if set(payload)!={"ticket","state"} or not isinstance(payload["ticket"],str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",payload["ticket"]) or payload["state"] not in ("sent","failed","unknown","blocked","skipped"):
                abort(400)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row=conn.execute("SELECT user_id FROM daily_advice_attempt WHERE ticket=? AND state='claimed'",(payload["ticket"],)).fetchone()
                if row:
                    conn.execute("UPDATE daily_advice_attempt SET state=? WHERE ticket=?",(payload["state"],payload["ticket"]))
                    if payload["state"]=="blocked":
                        conn.execute("DELETE FROM daily_advice_subscription WHERE user_id=?",(row[0],))
            return jsonify(status="ok")
        abort(404)

    @app.route("/admin/advice-delivery",methods=["GET","POST"])
    def advice_delivery_admin():
        if admin_role(db)!="owner":
            abort(404)
        if request.method=="POST":
            action=request.form.get("action")
            if action=="pause":
                with db():
                    db().execute("UPDATE daily_advice_control SET enabled=0 WHERE id=1")
            elif action=="publish" and cipher and request.form.get("confirm")=="1" and request.form.get("revision")==revision():
                with db():
                    db().execute("INSERT INTO daily_advice_control VALUES(1,?,1) "
                                 "ON CONFLICT(id) DO UPDATE SET published_hash=excluded.published_hash,enabled=1",(revision(),))
            else:
                abort(400)
            return redirect(url_for("advice_delivery_admin"),code=303)
        return render_template("advice_delivery.html",configured=bool(cipher),active=active(),revision=revision(),
                               subscribers=db().execute("SELECT COUNT(*) FROM daily_advice_subscription").fetchone()[0],
                               counts=db().execute("SELECT state,COUNT(*) FROM daily_advice_attempt GROUP BY state").fetchall())
