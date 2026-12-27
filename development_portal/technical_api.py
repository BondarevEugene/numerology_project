"""Versioned, independent read-only technical identities for Numerology."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

from commerce import public_summary
from flask import abort, g, jsonify, redirect, render_template, request, url_for
from numerology_admin import _audit, _counts, _write, admin_role, published_articles

SCOPES = {"status:read":"Состояние и общие показатели", "content:read":"Опубликованные материалы", "commerce:read":"Сводные продажи и тариф"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS num_tech_account (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, digest TEXT NOT NULL,
  scopes TEXT NOT NULL, expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0,
  created INTEGER NOT NULL, last_used INTEGER
);
CREATE TABLE IF NOT EXISTS num_tech_rate (id TEXT PRIMARY KEY REFERENCES num_tech_account(id), minute INTEGER NOT NULL, hits INTEGER NOT NULL);
"""
BASE="/api/tech/v1"


def token_for(identifier):
    secret="numtech_"+identifier+"."+secrets.token_urlsafe(32)
    return secret,hashlib.sha256(secret.encode()).hexdigest()


def require_scope(db, scope):
    supplied=request.headers.get("Authorization","")
    if not re.fullmatch(r"Bearer numtech_[a-f0-9]{16}\.[A-Za-z0-9_-]{43}",supplied):
        abort(401)
    token=supplied[7:]
    identifier=token[8:].split(".",1)[0]
    conn=db()
    now=int(time.time())
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row=conn.execute("SELECT * FROM num_tech_account WHERE id=?",(identifier,)).fetchone()
        if not row or row["revoked"] or row["expires"]<=now or not hmac.compare_digest(row["digest"],hashlib.sha256(token.encode()).hexdigest()):
            abort(401)
        if scope not in row["scopes"].split(","):
            abort(403)
        minute=now//60
        changed=conn.execute("INSERT INTO num_tech_rate VALUES(?,?,1) ON CONFLICT(id) DO UPDATE SET "
                             "minute=excluded.minute,hits=CASE WHEN num_tech_rate.minute<>excluded.minute THEN 1 ELSE num_tech_rate.hits+1 END "
                             "WHERE num_tech_rate.minute<>excluded.minute OR num_tech_rate.hits<120",(identifier,minute)).rowcount
        if not changed:
            abort(429)
        conn.execute("UPDATE num_tech_account SET last_used=? WHERE id=? AND (last_used IS NULL OR last_used<?)",(now,identifier,now-60))



def specification():
    schemas = {
        "status": {"type":"object","required":["version","product","status","counts"],"properties":{
            "version":{"type":"string"},"product":{"type":"string"},"status":{"type":"string"},
            "counts":{"type":"object","additionalProperties":{"type":"integer"}}}},
        "content":{"type":"object","required":["version","articles"],"properties":{
            "version":{"type":"string"},"articles":{"type":"array","items":{"type":"object","properties":{
                "id":{"type":"integer"},"slug":{"type":"string"},"title":{"type":"string"},
                "summary":{"type":"string"},"body":{"type":"string"},"published_at":{"type":"string"}}}}}},
        "commerce":{"type":"object","properties":{
            "version":{"type":"string"},"product":{"type":"string"},"currency":{"type":"string"},
            "mode":{"type":"string","enum":["pilot","sandbox","paid","paused"]},"price_minor":{"type":"integer"},
            "revision":{"type":"integer"},"ready":{"type":"boolean"},"counts":{"type":"object","additionalProperties":{"type":"integer"}},
            "collected_minor":{"type":"integer"}}},
    }
    return {"openapi":"3.0.3","info":{"title":"Numerology Technical API","version":"1.0",
          "description":"Индивидуальный ключ технического аккаунта. Только чтение, агрегаты и опубликованные материалы. Нет личных дат, пользователей или платёжных реквизитов."},
          "servers":[{"url":BASE}],"components":{"securitySchemes":{"TechnicalBearer":{"type":"http","scheme":"bearer","bearerFormat":"numtech"}}},
          "paths":{"/"+route:{"get":{"summary":title,"description":"Требуется право "+scope,
              "security":[{"TechnicalBearer":[]}],"responses":{"200":{"description":"JSON","content":{"application/json":{"schema":schemas[route]}}},"401":{"description":"Нет действующего ключа"},"403":{"description":"Нет права"},"429":{"description":"Лимит 120 запросов в минуту"}}}}
              for route,title,scope in (("status","Состояние и агрегаты","status:read"),("content","Публичные статьи","content:read"),("commerce","Сводные продажи","commerce:read"))}}


def register(app,db):
    with app.app_context():
        db().executescript(SCHEMA)
        g.pop("db").close()

    @app.route("/admin/technical-api",methods=["GET","POST"])
    def technical_admin():
        if admin_role(db)!="owner":
            abort(404)
        created=None
        error=None
        if request.method=="POST":
            action=request.form.get("action")
            if request.form.get("confirm")!="1":
                abort(400)
            with _write(db,{"owner"}) as conn:
                if action=="create":
                    name=request.form.get("name","").strip()
                    scopes=sorted(set(request.form.getlist("scopes")))
                    days=request.form.get("days",type=int)
                    if not 3<=len(name)<=64 or not scopes or not set(scopes)<=set(SCOPES) or not days or not 1<=days<=90:
                        abort(400)
                    if conn.execute("SELECT COUNT(*) FROM num_tech_account WHERE revoked=0 AND expires>?",(int(time.time()),)).fetchone()[0]>=50:
                        abort(409)
                    identifier=secrets.token_hex(8)
                    created,digest=token_for(identifier)
                    conn.execute("INSERT INTO num_tech_account VALUES(?,?,?,?,?,0,?,NULL)",(identifier,name,digest,",".join(scopes),int(time.time())+days*86400,int(time.time())))
                    _audit(conn,g.user["id"],"technical.create",identifier)
                elif action in {"rotate","revoke"}:
                    identifier=request.form.get("id","")
                    row=conn.execute("SELECT id,revoked,expires FROM num_tech_account WHERE id=?", (identifier,)).fetchone()
                    if not row or row["revoked"]:
                        abort(404)
                    if action=="revoke":
                        conn.execute("UPDATE num_tech_account SET revoked=1 WHERE id=?",(identifier,))
                    else:
                        if row["expires"]<=int(time.time()):
                            error="Срок истёк. Создайте новую техническую учётную запись."
                        else:
                            created,digest=token_for(identifier)
                            conn.execute("UPDATE num_tech_account SET digest=? WHERE id=?",(digest,identifier))
                    if not error:
                        _audit(conn,g.user["id"],"technical."+action,identifier)
                else:
                    abort(400)
            if not created and not error:
                return redirect(url_for("technical_admin"),303)
        rows=db().execute("SELECT id,name,scopes,expires,revoked,created,last_used FROM num_tech_account ORDER BY created DESC LIMIT 200").fetchall()
        return render_template("technical_admin.html",accounts=rows,scopes=SCOPES,created=created,error=error,now=int(time.time()),
                               date=lambda stamp:time.strftime("%Y-%m-%d %H:%M UTC",time.gmtime(stamp)) if stamp else "—")

    @app.get(BASE+"/openapi.json")
    def tech_openapi():
        return jsonify(specification())

    @app.get(BASE+"/status")
    def tech_status():
        require_scope(db,"status:read")
        return jsonify({"version":"1","product":"numerology","status":"ok","counts":_counts(db)})

    @app.get(BASE+"/content")
    def tech_content():
        require_scope(db,"content:read")
        return jsonify({"version":"1","articles":[dict(row) for row in published_articles(db)][:100]})

    @app.get(BASE+"/commerce")
    def tech_commerce():
        require_scope(db,"commerce:read")
        return jsonify(public_summary(db))
