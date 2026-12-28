"""Opt-in Telegram campaigns over the canonical editorial publication. Default off.

Email prepares an audience only; marketing dispatch requires a separate Brevo
Marketing setup, never the transactional report transport.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import UTC, datetime

from cryptography.fernet import Fernet, InvalidToken
from flask import (
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from news_publication import LOCALES, publication_token
from notification_preferences import TOPICS, VERSION, locale, store
from numerology_admin import _audit, _write, admin_role, feature_enabled, is_suspended
from telegram_bridge import identity

TOKEN=re.compile(r"[A-Za-z0-9_-]{32,128}")
TICKET=re.compile(r"[A-Za-z0-9_-]{32}")
CAP=500
DAILY_CAP=30
PORTAL_ORIGIN="https://numerologyportal-production.up.railway.app"
STATES=("sent","blocked","failed","unknown","skipped")
COPY={
 "ru":{"news":"📰 Новости Numerology","reminders":"🔔 Напоминание Numerology","open":"Открыть материал","off":"Отписка: /notifications","unsubscribe":"Отписаться от этих писем","done":"Подписка отключена. Служебные письма не затронуты."},
 "uk":{"news":"📰 Новини Numerology","reminders":"🔔 Нагадування Numerology","open":"Відкрити матеріал","off":"Відписка: /notifications","unsubscribe":"Відписатися від цих листів","done":"Підписку вимкнено. Службові листи не змінено."},
 "en":{"news":"📰 Numerology news","reminders":"🔔 Numerology reminder","open":"Open material","off":"Unsubscribe: /notifications","unsubscribe":"Unsubscribe from these emails","done":"Subscription is off. Transactional email is unchanged."},
}
SCHEMA="""
CREATE TABLE IF NOT EXISTS num_news_campaign_control (
 id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), heartbeat INTEGER
);
INSERT OR IGNORE INTO num_news_campaign_control VALUES(1,0,NULL);
CREATE TABLE IF NOT EXISTS num_news_delivery_endpoint (
 user_id INTEGER PRIMARY KEY REFERENCES telegram_link(user_id) ON DELETE CASCADE,
 identity TEXT NOT NULL UNIQUE, encrypted_chat BLOB NOT NULL, connected_at INTEGER NOT NULL, generation TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS num_news_delivery_consent_off
AFTER UPDATE OF state ON num_notification_consent WHEN NEW.channel='telegram' AND NEW.state!='active' BEGIN
 DELETE FROM num_news_delivery_endpoint WHERE user_id=NEW.user_id
 AND NOT EXISTS(SELECT 1 FROM num_notification_consent WHERE user_id=NEW.user_id AND channel='telegram' AND state='active');
END;
CREATE TRIGGER IF NOT EXISTS num_news_delivery_consent_deleted
AFTER DELETE ON num_notification_consent WHEN OLD.channel='telegram' BEGIN
 DELETE FROM num_news_delivery_endpoint WHERE user_id=OLD.user_id
 AND NOT EXISTS(SELECT 1 FROM num_notification_consent WHERE user_id=OLD.user_id AND channel='telegram' AND state='active');
END;
CREATE TABLE IF NOT EXISTS num_news_campaign (
 id INTEGER PRIMARY KEY, channel TEXT NOT NULL CHECK(channel IN ('telegram','email')),
 topic TEXT NOT NULL CHECK(topic IN ('news','reminders')), locale TEXT NOT NULL,
 slug TEXT NOT NULL, publication TEXT NOT NULL, article_id INTEGER NOT NULL,
 title TEXT NOT NULL, summary TEXT NOT NULL, audience_count INTEGER NOT NULL, audience_hash TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('draft','queued','paused','cancelled','complete')),
 created INTEGER NOT NULL, updated INTEGER NOT NULL, actor INTEGER NOT NULL,
 UNIQUE(channel,topic,slug,publication)
);
CREATE TABLE IF NOT EXISTS num_news_outbox (
 campaign_id INTEGER NOT NULL REFERENCES num_news_campaign(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 consent_at TEXT NOT NULL, endpoint_hash TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('pending','claimed','sending','sent','failed','blocked','unknown','skipped')),
 ticket TEXT UNIQUE, claimed_at INTEGER, updated INTEGER NOT NULL,
 PRIMARY KEY(campaign_id,user_id)
);
CREATE INDEX IF NOT EXISTS num_news_outbox_dispatch ON num_news_outbox(state,campaign_id,user_id);
CREATE INDEX IF NOT EXISTS num_news_outbox_rate ON num_news_outbox(claimed_at);
CREATE TABLE IF NOT EXISTS num_news_unsubscribe (
 digest TEXT PRIMARY KEY,
 topic TEXT NOT NULL CHECK(topic IN ('news','reminders')), locale TEXT NOT NULL, created INTEGER NOT NULL,
 address_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS num_news_email_suppression (
 address_hash TEXT NOT NULL, topic TEXT NOT NULL CHECK(topic IN ('news','reminders')), created INTEGER NOT NULL,
 PRIMARY KEY(address_hash,topic)
);
"""


def epoch():
    return int(time.time())


def hash_private(value):
    return hmac.new(current_app.config["SECRET_KEY"].encode(),json.dumps(value,ensure_ascii=True,separators=(",",":")).encode(),hashlib.sha256).hexdigest()


def publications(conn,channel):
    if channel=="telegram":
        rows=conn.execute("""SELECT a.id,b.slug,b.locale,b.title,b.summary,b.published_at
              FROM num_editorial_bot_publication b JOIN num_admin_article a ON a.slug=b.slug
              ORDER BY b.published_at DESC,a.id DESC LIMIT 500""").fetchall()
        return [dict(row)|{"publication":publication_token(row)} for row in rows]
    rows=conn.execute("""SELECT a.id,a.slug,a.live_title AS title,a.live_summary AS summary,a.published_at,e.live
              FROM num_admin_article a LEFT JOIN num_editorial_article e ON e.slug=a.slug
              WHERE a.published_at IS NOT NULL ORDER BY a.published_at DESC,a.id DESC LIMIT 500""").fetchall()
    return [{"id":row["id"],"slug":row["slug"],"title":row["title"],"summary":row["summary"],
             "locale":json.loads(row["live"] or "{}").get("locale","ru"),"publication":publication_token(row)}
            for row in rows]


def publication(conn,channel,slug,revision=None):
    return next((row for row in publications(conn,channel) if row["slug"]==slug and (revision is None or row["publication"]==revision)),None)


def unpack_endpoint(cipher,pepper,row):
    if cipher is None or not row["encrypted_chat"] or not row["bound_identity"] or row["bound_identity"]!=row["linked_identity"]:
        return None
    try:
        value=cipher.decrypt(row["encrypted_chat"]).decode("ascii")
        if not re.fullmatch(r"[1-9][0-9]{0,18}",value):
            return None
        chat=int(value)
        return chat if identity(pepper,chat)==row["linked_identity"] else None
    except (InvalidToken,ValueError,UnicodeError):
        return None


def audience(conn,channel,topic,lang,cipher,pepper):
    # Never export identity/contact lists to browser administrators.
    join=("LEFT JOIN telegram_link t ON t.user_id=a.id LEFT JOIN num_news_delivery_endpoint p ON p.user_id=a.id"
          if channel=="telegram" else "LEFT JOIN num_email_address e ON e.user_id=a.id")
    fields=("p.encrypted_chat,p.identity AS bound_identity,p.generation,t.identity AS linked_identity"
            if channel=="telegram" else "e.address,e.verified_at")
    rows=conn.execute(f"""SELECT c.user_id,c.granted_at,{fields}
             FROM num_notification_consent c JOIN account a ON a.id=c.user_id
             LEFT JOIN num_admin_access access ON access.user_id=a.id {join}
             WHERE c.channel=? AND c.topic=? AND c.locale=? AND c.state='active' AND c.version=?
             AND COALESCE(access.suspended,0)=0 ORDER BY a.id LIMIT ?""",
             (channel,topic,lang,VERSION,10_001)).fetchall()
    result=[]
    seen=set()
    for row in rows:
        destination=unpack_endpoint(cipher,pepper,row) if channel=="telegram" else (row["address"] or "").casefold()
        if not destination:
            continue
        dedup=hash_private([channel,destination])
        if channel=="email" and conn.execute("SELECT 1 FROM num_news_email_suppression WHERE address_hash=? AND topic=?",(dedup,topic)).fetchone():
            continue
        if dedup in seen:
            continue
        seen.add(dedup)
        endpoint=hash_private([channel,destination,row["verified_at"] if channel=="email" else [row["linked_identity"],row["generation"]]])
        result.append((row["user_id"],row["granted_at"],endpoint))
    return result,len(rows)


def delivery_text(campaign):
    words=COPY[campaign["locale"]]
    # No HTML markup or link previews. Summary is the immutable public revision,
    # not any draft or operator-supplied message.
    base=f"{words[campaign['topic']]}\n\n{campaign['title']}\n\n{campaign['summary']}"
    if campaign["channel"]=="email":
        return base+f"\n\n{PORTAL_ORIGIN}/articles/{campaign['slug']}\n\n{words['unsubscribe']}: [marketing unsubscribe URL]"
    return base+"\n\n"+words["off"]


def done(conn,cid):
    conn.execute("""UPDATE num_news_campaign SET state='complete',updated=? WHERE id=? AND state='queued'
        AND NOT EXISTS(SELECT 1 FROM num_news_outbox WHERE campaign_id=? AND state IN ('pending','claimed','sending'))""",
        (epoch(),cid,cid))


def create_unsubscribe(conn,uid,topic,lang):
    """For a future authorized marketing adapter; no token is sent or exposed now."""
    if topic not in TOPICS or lang not in LOCALES:
        raise ValueError("Invalid topic")
    contact=conn.execute("""SELECT e.address FROM num_email_address e JOIN num_notification_consent c ON c.user_id=e.user_id
                           WHERE e.user_id=? AND c.channel='email' AND c.topic=? AND c.locale=? AND c.version=? AND c.state='active'""",
                         (uid,topic,lang,VERSION)).fetchone()
    if not contact:
        raise ValueError("No active verified email consent")
    target=hash_private(["email",contact["address"].casefold()])
    if conn.execute("SELECT 1 FROM num_news_email_suppression WHERE address_hash=? AND topic=?",(target,topic)).fetchone():
        raise ValueError("Mailbox is suppressed")
    token=secrets.token_urlsafe(24)
    conn.execute("INSERT INTO num_news_unsubscribe VALUES(?,?,?,?,?)",(hashlib.sha256(token.encode()).hexdigest(),topic,lang,epoch(),target))
    return token


def register(app,db,*,bridge_enabled,pepper,api_bridge):
    worker_token=app.config.get("NEWS_CAMPAIGN_TOKEN",os.getenv("NUMEROLOGY_NEWS_CAMPAIGN_TOKEN",""))
    key=app.config.get("NEWS_CAMPAIGN_CHAT_KEY",os.getenv("NUMEROLOGY_NEWS_CAMPAIGN_CHAT_KEY",""))
    env_on=str(app.config.get("NEWS_CAMPAIGN_ENABLED",os.getenv("NUMEROLOGY_NEWS_CAMPAIGN_ENABLED","0"))).lower() in ("1","true")
    configured=bool(bridge_enabled and TOKEN.fullmatch(worker_token) and len(set(worker_token))>=12
                    and worker_token not in (key,pepper,app.config["SECRET_KEY"],app.config["PILOT_CODE"],
                    app.config["TELEGRAM_BRIDGE_TOKEN"],app.config.get("DAILY_ADVICE_TOKEN",os.getenv("NUMEROLOGY_ADVICE_DELIVERY_TOKEN","")),
                    app.config.get("NUMEROLOGY_ADMIN_API_TOKEN"),app.config.get("NUMEROLOGY_ADMIN_WRITE_TOKEN"),app.config.get("EMAIL_API_KEY")))
    try:
        cipher=Fernet(key.encode()) if configured and key!=app.config.get("DAILY_ADVICE_KEY",os.getenv("NUMEROLOGY_ADVICE_ENCRYPTION_KEY","")) else None
    except (ValueError,TypeError):
        cipher=None
    with app.app_context():
        db().executescript(SCHEMA)

    def control():
        return db().execute("SELECT enabled,heartbeat FROM num_news_campaign_control WHERE id=1").fetchone()

    def running():
        return bool(cipher and env_on and control()["enabled"] and feature_enabled(db,"public_library"))

    def owner():
        if admin_role(db)!="owner":
            abort(404)

    def campaign_row(conn,cid):
        row=conn.execute("SELECT * FROM num_news_campaign WHERE id=?",(cid,)).fetchone()
        if not row:
            abort(404)
        return row

    @app.route("/admin/news-campaigns",methods=["GET","POST"])
    def news_campaigns_admin():
        owner()
        conn=db()
        if request.method=="POST":
            action=request.form.get("action")
            with _write(db,{"owner"}) as conn:
                if action=="control":
                    value=request.form.get("enabled")
                    if value not in ("0","1"):
                        abort(400)
                    if value=="1" and (request.form.get("confirm")!="ENABLE TELEGRAM" or not cipher or not env_on
                                        or not control()["heartbeat"] or epoch()-control()["heartbeat"]>300
                                        or not feature_enabled(db,"public_library")):
                        abort(409,"Сначала настройте worker и включите серверное разрешение.")
                    conn.execute("UPDATE num_news_campaign_control SET enabled=? WHERE id=1",(int(value),))
                    _audit(conn,g.user["id"],"news-campaign.control",value)
                elif action=="prepare":
                    channel=request.form.get("channel")
                    topic=request.form.get("topic")
                    parts=request.form.get("publication_ref","").split("|")
                    if len(parts)!=2:
                        abort(400)
                    slug,revision=parts
                    if channel not in ("telegram","email") or topic not in TOPICS or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*",slug) or len(slug)>80:
                        abort(400)
                    pub=publication(conn,channel,slug,revision)
                    if not pub or pub["locale"] not in LOCALES or not feature_enabled(db,"public_library"):
                        abort(409,"Нужна актуальная публичная версия выбранного канала.")
                    people,_=audience(conn,channel,topic,pub["locale"],cipher,pepper)
                    if len(people)>CAP:
                        abort(409,"Слишком большая аудитория для пилота.")
                    try:
                        cid=conn.execute("""INSERT INTO num_news_campaign(channel,topic,locale,slug,publication,article_id,title,summary,
                                audience_count,audience_hash,state,created,updated,actor) VALUES(?,?,?,?,?,?,?,?,?,?,'draft',?,?,?)""",
                                (channel,topic,pub["locale"],slug,pub["publication"],pub["id"],pub["title"],pub["summary"],
                                 len(people),hash_private(people),epoch(),epoch(),g.user["id"])).lastrowid
                    except sqlite3.IntegrityError:
                        abort(409,"Такая версия уже подготовлена.")
                    _audit(conn,g.user["id"],"news-campaign.prepare",cid)
                elif action in ("queue","refresh","pause","resume","cancel","simulate"):
                    cid=request.form.get("id",type=int)
                    row=campaign_row(conn,cid)
                    if action=="simulate":
                        # No outbox, endpoints, transport or production traffic.
                        if row["state"]!="draft":
                            abort(409)
                        preview=delivery_text(row)
                        if not preview or len(preview.encode("utf-16-le"))//2>4096:
                            abort(400)
                        session["news_campaign_simulated"]=cid
                    elif action=="refresh":
                        if row["state"]!="draft" or not publication(conn,row["channel"],row["slug"],row["publication"]):
                            abort(409)
                        people,_=audience(conn,row["channel"],row["topic"],row["locale"],cipher,pepper)
                        if len(people)>CAP:
                            abort(409)
                        conn.execute("UPDATE num_news_campaign SET audience_count=?,audience_hash=?,updated=? WHERE id=?",
                                     (len(people),hash_private(people),epoch(),cid))
                    elif action=="queue":
                        if row["channel"]!="telegram":
                            abort(409,"Email-рассылки пока только для подготовки: нужен Brevo Marketing.")
                        if not cipher or row["state"]!="draft":
                            abort(409,"Настройте канал Telegram или проверьте статус кампании.")
                        if request.form.get("confirm")!=f"QUEUE {row['audience_count']}":
                            abort(400)
                        if not feature_enabled(db,"public_library") or not publication(conn,row["channel"],row["slug"],row["publication"]):
                            abort(409)
                        people,_=audience(conn,row["channel"],row["topic"],row["locale"],cipher,pepper)
                        if not 0<len(people)<=CAP or len(people)!=row["audience_count"] or not hmac.compare_digest(row["audience_hash"],hash_private(people)):
                            abort(409,"Аудитория изменилась; обновите черновик.")
                        conn.executemany("""INSERT INTO num_news_outbox(campaign_id,user_id,consent_at,endpoint_hash,state,updated)
                                            VALUES(?,?,?,?,'pending',?)""",[(cid,*item,epoch()) for item in people])
                        conn.execute("UPDATE num_news_campaign SET state='queued',updated=? WHERE id=?",(epoch(),cid))
                    elif action=="pause":
                        if row["state"]!="queued":
                            abort(409)
                        conn.execute("UPDATE num_news_campaign SET state='paused',updated=? WHERE id=?",(epoch(),cid))
                    elif action=="resume":
                        if row["state"]!="paused" or request.form.get("confirm")!="RESUME" or not publication(conn,row["channel"],row["slug"],row["publication"]):
                            abort(409)
                        conn.execute("UPDATE num_news_campaign SET state='queued',updated=? WHERE id=?",(epoch(),cid))
                    elif action=="cancel":
                        if row["state"] not in ("draft","queued","paused") or request.form.get("confirm")!="CANCEL":
                            abort(409)
                        conn.execute("UPDATE num_news_campaign SET state='cancelled',updated=? WHERE id=?",(epoch(),cid))
                        conn.execute("UPDATE num_news_outbox SET state='skipped',updated=? WHERE campaign_id=? AND state IN ('pending','claimed')",(epoch(),cid))
                    _audit(conn,g.user["id"],"news-campaign."+action,cid)
                else:
                    abort(400)
            return redirect(url_for("news_campaigns_admin"),303)
        rows=[]
        for row in conn.execute("SELECT * FROM num_news_campaign ORDER BY id DESC LIMIT 100"):
            item=dict(row)
            counts=conn.execute("SELECT state,COUNT(*) AS total FROM num_news_outbox WHERE campaign_id=? GROUP BY state",(row["id"],)).fetchall()
            item["counts"]={x["state"]:x["total"] for x in counts}
            if row["state"]=="draft":
                people,total=audience(conn,row["channel"],row["topic"],row["locale"],cipher,pepper)
                item["current_count"]=len(people)
                item["active_count"]=total
            item["preview"]=delivery_text(row)
            item["preview_label"]=COPY[row["locale"]]["open"]
            item["publication_current"]=bool(publication(conn,row["channel"],row["slug"],row["publication"]))
            rows.append(item)
        heartbeat=control()["heartbeat"]
        heartbeat_display=datetime.fromtimestamp(heartbeat,UTC).isoformat(timespec="seconds") if heartbeat else None
        worker_recent=bool(heartbeat and 0<=epoch()-heartbeat<=300)
        return render_template("news_campaigns_admin.html",campaigns=rows,telegram_publications=publications(conn,"telegram"),
                               email_publications=publications(conn,"email"),configured=bool(cipher),env_on=env_on,
                               current_control=control(),heartbeat_display=heartbeat_display,worker_recent=worker_recent,running=running(),cap=DAILY_CAP,simulated=session.pop("news_campaign_simulated",None))

    @app.post("/api/telegram/v1/news-delivery")
    def news_delivery_endpoint():
        payload=api_bridge()
        if set(payload)!={"telegram_id","action"} or payload["action"] not in ("status","connect","disconnect"):
            abort(400)
        if not cipher:
            return jsonify(status="unavailable")
        try:
            ident=identity(pepper,payload["telegram_id"])
        except ValueError:
            abort(400)
        conn=db()
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            link=conn.execute("SELECT user_id FROM telegram_link WHERE identity=?",(ident,)).fetchone()
            if not link or is_suspended(db,link["user_id"]):
                return jsonify(status="not_linked")
            uid=link["user_id"]
            active=conn.execute("SELECT 1 FROM num_notification_consent WHERE user_id=? AND channel='telegram' AND version=? AND state='active'",(uid,VERSION)).fetchone()
            if payload["action"]=="disconnect":
                conn.execute("DELETE FROM num_news_delivery_endpoint WHERE user_id=?",(uid,))
                return jsonify(status="disconnected")
            if not active:
                conn.execute("DELETE FROM num_news_delivery_endpoint WHERE user_id=?",(uid,))
                return jsonify(status="consent_required")
            endpoint=conn.execute("""SELECT encrypted_chat,identity AS bound_identity,identity AS linked_identity
                                      FROM num_news_delivery_endpoint WHERE user_id=? AND identity=?""",(uid,ident)).fetchone()
            connected=bool(endpoint and unpack_endpoint(cipher,pepper,endpoint)==payload["telegram_id"])
            if payload["action"]=="connect" and not connected:
                conn.execute("""INSERT INTO num_news_delivery_endpoint VALUES(?,?,?,?,?)
                                ON CONFLICT(user_id) DO UPDATE SET identity=excluded.identity,
                                encrypted_chat=excluded.encrypted_chat,connected_at=excluded.connected_at,generation=excluded.generation""",
                             (uid,ident,cipher.encrypt(str(payload["telegram_id"]).encode()),epoch(),secrets.token_urlsafe(18)))
                connected=True
            return jsonify(status="connected" if connected else "disconnected")

    def authorize_worker():
        if not cipher or not hmac.compare_digest(request.headers.get("Authorization","").encode(),("Bearer "+worker_token).encode()):
            abort(404 if not cipher else 403)
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict):
            abort(400)
        return payload

    def recipient(conn,row,campaign):
        endpoint=conn.execute("""SELECT e.encrypted_chat,e.generation,e.identity AS bound_identity,t.identity AS linked_identity,c.granted_at
                   FROM num_news_delivery_endpoint e JOIN telegram_link t ON t.user_id=e.user_id
                   JOIN num_notification_consent c ON c.user_id=e.user_id AND c.channel='telegram'
                   LEFT JOIN num_admin_access access ON access.user_id=e.user_id
                   WHERE e.user_id=? AND c.topic=? AND c.locale=? AND c.version=? AND c.state='active'
                   AND COALESCE(access.suspended,0)=0""",
                   (row["user_id"],campaign["topic"],campaign["locale"],VERSION)).fetchone()
        if not endpoint or endpoint["granted_at"]!=row["consent_at"]:
            return None
        chat=unpack_endpoint(cipher,pepper,endpoint)
        if not chat:
            return None
        fingerprint=hash_private(["telegram",chat,[endpoint["linked_identity"],endpoint["generation"]]])
        return chat if hmac.compare_digest(fingerprint,row["endpoint_hash"]) else None


    @app.post("/api/news-campaign/v1/<action>")
    def news_campaign_worker(action):
        payload=authorize_worker()
        conn=db()
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            if action=="claim" and not payload:
                stamp=epoch()
                conn.execute("UPDATE num_news_campaign_control SET heartbeat=? WHERE id=1",(stamp,))
                expired=conn.execute("SELECT DISTINCT campaign_id FROM num_news_outbox WHERE state IN ('claimed','sending') AND updated<?",(stamp-120,)).fetchall()
                conn.execute("UPDATE num_news_outbox SET state=CASE WHEN state='sending' THEN 'unknown' ELSE 'skipped' END,updated=? WHERE state IN ('claimed','sending') AND updated<?",(stamp,stamp-120))
                for entry in expired:
                    done(conn,entry[0])
                if not running():
                    return jsonify(status="paused")
                if conn.execute("SELECT COUNT(*) FROM num_news_outbox WHERE claimed_at>?",(stamp-86400,)).fetchone()[0]>=DAILY_CAP:
                    return jsonify(status="limited")
                if conn.execute("SELECT 1 FROM num_news_outbox WHERE claimed_at>?",(stamp-8,)).fetchone():
                    return jsonify(status="limited")
                rows=conn.execute("""SELECT o.* FROM num_news_outbox o JOIN num_news_campaign c ON c.id=o.campaign_id
                      WHERE c.state='queued' AND o.state='pending' ORDER BY c.id,o.user_id LIMIT 30""").fetchall()
                for row in rows:
                    campaign=campaign_row(conn,row["campaign_id"])
                    if not publication(conn,"telegram",campaign["slug"],campaign["publication"]):
                        conn.execute("UPDATE num_news_campaign SET state='paused',updated=? WHERE id=?",(stamp,campaign["id"]))
                        continue
                    if not recipient(conn,row,campaign):
                        conn.execute("UPDATE num_news_outbox SET state='skipped',updated=? WHERE campaign_id=? AND user_id=?",(stamp,row["campaign_id"],row["user_id"]))
                        done(conn,row["campaign_id"])
                        continue
                    ticket=secrets.token_urlsafe(24)
                    conn.execute("UPDATE num_news_outbox SET state='claimed',ticket=?,claimed_at=?,updated=? WHERE campaign_id=? AND user_id=?",
                                 (ticket,stamp,stamp,row["campaign_id"],row["user_id"]))
                    return jsonify(status="claimed",ticket=ticket)
                return jsonify(status="idle")
            ticket=payload.get("ticket")
            if not isinstance(ticket,str) or not TICKET.fullmatch(ticket):
                abort(400)
            row=conn.execute("SELECT * FROM num_news_outbox WHERE ticket=?",(ticket,)).fetchone()
            if not row:
                abort(404)
            campaign=campaign_row(conn,row["campaign_id"])
            if action=="authorize" and set(payload)=={"ticket"}:
                if row["state"]!="claimed":
                    return jsonify(status="not_ready")
                chat=recipient(conn,row,campaign) if running() and campaign["state"]=="queued" and epoch()-row["claimed_at"]<=120 and publication(conn,"telegram",campaign["slug"],campaign["publication"]) else None
                if not chat:
                    conn.execute("UPDATE num_news_outbox SET state='skipped',updated=? WHERE ticket=?",(epoch(),ticket))
                    done(conn,campaign["id"])
                    return jsonify(status="not_ready")
                conn.execute("UPDATE num_news_outbox SET state='sending',updated=? WHERE ticket=?",(epoch(),ticket))
                return jsonify(status="ready",chat=chat,text=delivery_text(campaign),article_id=campaign["article_id"],
                               label=COPY[campaign["locale"]]["open"],locale=campaign["locale"])
            if action=="receipt" and set(payload)=={"ticket","state"} and payload["state"] in STATES:
                if row["state"]==payload["state"]:
                    return jsonify(status="ok")
                if row["state"]!="sending":
                    abort(409)
                conn.execute("UPDATE num_news_outbox SET state=?,updated=? WHERE ticket=?",(payload["state"],epoch(),ticket))
                if payload["state"]=="blocked":
                    conn.execute("DELETE FROM num_news_delivery_endpoint WHERE user_id=?",(row["user_id"],))
                done(conn,campaign["id"])
                return jsonify(status="ok")
            abort(400)

    @app.route("/notifications/unsubscribe/<token>",methods=["GET","POST"])
    def news_email_unsubscribe(token):
        if not TICKET.fullmatch(token):
            abort(404)
        conn=db()
        value=hashlib.sha256(token.encode()).hexdigest()
        row=conn.execute("SELECT * FROM num_news_unsubscribe WHERE digest=?",(value,)).fetchone()
        if not row:
            abort(404)
        language=locale(row["locale"])
        if request.method=="GET":
            return render_template("news_email_unsubscribe.html",copy=COPY[language],lang=language,topic=row["topic"],done=False)
        if request.form.to_dict()!= {"confirm":"1"} and request.form.to_dict()!={"List-Unsubscribe":"One-Click"}:
            abort(400)
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            # Multiple verified accounts may share an inbox. Suppress the precise
            # recipient/topic, not unrelated new addresses or any transactional mail.
            conn.execute("INSERT OR IGNORE INTO num_news_email_suppression VALUES(?,?,?)",
                         (row["address_hash"],row["topic"],epoch()))
            for contact in conn.execute("SELECT user_id,address FROM num_email_address"):
                target=hash_private(["email",contact["address"].casefold()])
                if hmac.compare_digest(target,row["address_hash"]):
                    store(conn,contact["user_id"],"email",row["topic"],"off","email-unsubscribe")
        return render_template("news_email_unsubscribe.html",copy=COPY[language],lang=language,topic=row["topic"],done=True)
