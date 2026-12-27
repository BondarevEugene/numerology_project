"""One-time web PDF sales. Separate from Telegram Stars; no card data at rest."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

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
from numerology_admin import (
    _audit,
    _owner_uid,
    _separate,
    _write,
    admin_role,
    feature_enabled,
    role_for,
)
from werkzeug.exceptions import BadRequest, Conflict

PRODUCT = "portrait_pdf"
TITLE = "Numerology — полный портрет PDF"
ORIGIN = "https://numerologyportal-production.up.railway.app"
CHECKOUT = "https://secure.wayforpay.com/pay"
STATUS_API = "https://api.wayforpay.com/api"
MODES = {"pilot": "Бесплатно для всех", "sandbox": "Проверка оплаты (без списаний)", "paid": "Оплата за полный PDF", "paused": "Приостановить продажи"}
STATES = {"pending":"Ожидает оплаты","approved":"Оплачен","sandbox_approved":"Тестовая оплата","declined":"Не оплачен","refunded":"Возвращён","duplicate":"Повторная оплата · проверить возврат"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS num_commerce_policy (
 id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL CHECK(mode IN ('pilot','sandbox','paid','paused')),
 price_minor INTEGER NOT NULL CHECK(price_minor BETWEEN 0 AND 10000000),
 revision INTEGER NOT NULL, updated INTEGER NOT NULL
);
INSERT OR IGNORE INTO num_commerce_policy VALUES(1,'pilot',0,0,0);
CREATE TABLE IF NOT EXISTS num_commerce_order (
 reference TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES account(id),
 product TEXT NOT NULL CHECK(product='portrait_pdf'), amount_minor INTEGER NOT NULL CHECK(amount_minor>0),
 currency TEXT NOT NULL CHECK(currency='UAH'), merchant TEXT NOT NULL, sandbox INTEGER NOT NULL CHECK(sandbox IN (0,1)),
 state TEXT NOT NULL CHECK(state IN ('pending','approved','sandbox_approved','declined','refunded','duplicate')),
 created INTEGER NOT NULL, updated INTEGER NOT NULL, paid_at INTEGER, checked INTEGER,
 provider_status TEXT, reason_code TEXT, terms TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS num_commerce_owner ON num_commerce_order(user_id,created);
CREATE TABLE IF NOT EXISTS num_commerce_subject (
 reference TEXT PRIMARY KEY REFERENCES num_commerce_order(reference), user_id INTEGER NOT NULL REFERENCES account(id),
 birth TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS num_commerce_subject_owner ON num_commerce_subject(user_id,birth);
CREATE TABLE IF NOT EXISTS num_commerce_vip (
 user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE, granted INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS num_commerce_entitlement (
 user_id INTEGER NOT NULL REFERENCES account(id), birth TEXT NOT NULL,
 reference TEXT NOT NULL UNIQUE REFERENCES num_commerce_order(reference),
 PRIMARY KEY(user_id,birth)
);
"""


def money(minor):
    return f"{Decimal(minor) / 100:.2f}"


def price_minor(raw):
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,6}(?:[.,][0-9]{1,2})?", raw):
        raise ValueError
    value = int(Decimal(raw.replace(",", ".")) * 100)
    if value != 0 and not 100 <= value <= 10000000:
        raise ValueError
    return value


def signature(secret, values):
    return hmac.new(secret.encode(), ";".join(str(v) if v is not None else "" for v in values).encode(), hashlib.md5).hexdigest()


def https_link(raw):
    try:
        parsed = urlsplit(raw)
        return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password and not parsed.fragment
    except ValueError:
        return False


def config():
    cfg = current_app.config
    merchant = cfg["NUMEROLOGY_WFP_ACCOUNT"].strip()
    secret = cfg["NUMEROLOGY_WFP_SECRET"].strip()
    domain = cfg["NUMEROLOGY_WFP_DOMAIN"].strip()
    mode = cfg["NUMEROLOGY_WFP_MODE"]
    terms, support = cfg["NUMEROLOGY_WFP_TERMS"], cfg["NUMEROLOGY_WFP_SUPPORT"]
    valid = bool(merchant and re.fullmatch(r"[A-Za-z0-9_.-]{3,100}",merchant) and secret and
                 len(secret)>=16 and ";" not in secret and
                 re.fullmatch(r"[A-Za-z0-9.-]+",domain) and "." in domain and
                 mode in {"sandbox","live"})
    # Sandbox credentials can never be treated as production credentials.
    if mode == "live" and merchant.lower().startswith("test"):
        valid = False
    if mode == "sandbox" and merchant != "test_merch_n1" and not current_app.testing:
        valid = False
    return {"merchant":merchant,"secret":secret,"domain":domain,"sandbox":mode=="sandbox",
            "configured":valid,"live":valid and mode=="live" and cfg["NUMEROLOGY_WFP_LIVE_ENABLED"] and
            https_link(terms) and https_link(support), "terms":terms,"support":support}


def policy(db):
    row = dict(db().execute("SELECT mode,price_minor,revision FROM num_commerce_policy WHERE id=1").fetchone())
    cfg=config()
    row["ready"] = bool(row["price_minor"] and ((row["mode"]=="sandbox" and cfg["configured"] and cfg["sandbox"]) or
                                                   (row["mode"]=="paid" and cfg["live"])))
    row["configured"] = cfg["configured"]
    row["sandbox_ready"] = cfg["configured"] and cfg["sandbox"]
    row["live_ready"] = cfg["live"]
    row["price"] = money(row["price_minor"])
    row["terms"] = cfg["terms"] if https_link(cfg["terms"]) else None
    row["support"] = cfg["support"] if https_link(cfg["support"]) else None
    return row


def access(db, uid, birth):
    current = policy(db)
    acquired = bool(db().execute(
        "SELECT 1 FROM num_commerce_entitlement e JOIN num_commerce_order o ON o.reference=e.reference "
        "WHERE e.user_id=? AND e.birth=? AND o.user_id=? AND o.state='approved' AND o.sandbox=0",
        (uid,birth,uid)).fetchone()) if birth else False
    vip=bool(db().execute("SELECT 1 FROM num_commerce_vip WHERE user_id=?",(uid,)).fetchone())
    staff = role_for(db,uid) in {"owner", "admin", "editor", "support"}
    return {**current,"allowed":current["mode"]=="pilot" or acquired or vip or staff,"acquired":acquired,"vip":vip,"staff":staff}


def aggregate(db):
    conn=db()
    counts={k:0 for k in STATES}
    for r in conn.execute("SELECT state,COUNT(*) n,SUM(amount_minor) amount FROM num_commerce_order GROUP BY state"):
        counts[r["state"]]=r["n"]
    real=conn.execute("SELECT COUNT(*) n,COALESCE(SUM(amount_minor),0) total FROM num_commerce_order WHERE sandbox=0 AND state IN ('approved','duplicate')").fetchone()
    return {"policy":policy(db),"counts":counts,"collected_minor":real["total"],"collected":money(real["total"])}


def admin_summary(db):
    data=aggregate(db)
    data["orders"]=db().execute("SELECT reference,user_id,amount_minor,state,sandbox,created,paid_at,provider_status,reason_code FROM num_commerce_order ORDER BY created DESC,reference DESC LIMIT 100").fetchall()
    data["vip"]=db().execute("SELECT v.user_id,a.login FROM num_commerce_vip v JOIN account a ON a.id=v.user_id ORDER BY v.user_id LIMIT 200").fetchall()
    return data


def public_summary(db):
    data=aggregate(db)
    p=data["policy"]
    return {"version":"1","product":PRODUCT,"currency":"UAH","mode":p["mode"],"price_minor":p["price_minor"],
            "revision":p["revision"],"ready":p["ready"],"counts":data["counts"],"collected_minor":data["collected_minor"]}


def set_policy(db, mode, amount, revision, actor):
    if mode not in MODES or type(amount) is not int or not 0 <= amount <= 10000000 or (amount and amount<100):
        abort(400, description="Проверьте цену: от 1 до 100 000 грн либо 0 для бесплатного режима.")
    if mode in {"sandbox","paid"} and amount<100:
        abort(400, description="Для тестовой или платной выдачи укажите цену не менее 1 грн.")
    cfg=config()
    if mode=="sandbox" and not (cfg["configured"] and cfg["sandbox"]):
        abort(409, description="Тестовый режим недоступен: сначала подключите тестовый аккаунт WayForPay.")
    if mode=="paid" and not cfg["live"]:
        abort(409, description="Продажи пока недоступны: необходимо настроить рабочий WayForPay, условия продажи и контакты поддержки. Настройки не изменены.")
    conn=db()
    if not conn.execute("UPDATE num_commerce_policy SET mode=?,price_minor=?,revision=revision+1,updated=? WHERE id=1 AND revision=?",
                        (mode,amount,int(time.time()),revision)).rowcount:
        abort(409, description="Настройки уже изменились в другой вкладке. Проверьте актуальные значения и сохраните ещё раз.")
    _audit(conn,actor,"commerce.policy",f"{mode}:{amount}:UAH")


def owned_order(conn, uid, ref):
    row=conn.execute("SELECT o.*,s.birth FROM num_commerce_order o JOIN num_commerce_subject s ON s.reference=o.reference AND s.user_id=o.user_id WHERE o.reference=? AND o.user_id=?", (ref,uid)).fetchone()
    if not row:
        abort(404)
    return row


def order_for(db, uid, birth, quoted_revision):
    conn=db()
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        p=access(db,uid,birth)
        if p["allowed"]:
            return None
        if p["revision"]!=quoted_revision or not p["ready"]:
            abort(409, description="Цена или доступность оплаты изменились. Вернитесь к расчёту и проверьте актуальные условия.")
        cfg=config()
        existing=conn.execute(
            "SELECT o.reference FROM num_commerce_order o JOIN num_commerce_subject s ON s.reference=o.reference "
            "WHERE o.user_id=? AND s.user_id=? AND s.birth=? AND o.state='pending' AND o.sandbox=? AND o.merchant=? ORDER BY o.created DESC LIMIT 1",
            (uid,uid,birth,int(cfg["sandbox"]),cfg["merchant"])).fetchone()
        if existing:
            return existing["reference"]
        # Do not permit a new live charge while a previous merchant's order is unresolved.
        if not cfg["sandbox"] and conn.execute(
            "SELECT 1 FROM num_commerce_order o JOIN num_commerce_subject s ON s.reference=o.reference "
            "WHERE o.user_id=? AND s.user_id=? AND s.birth=? AND o.state='pending' AND o.sandbox=0",
            (uid,uid,birth)).fetchone():
            abort(409, description="Есть незавершённый счёт. Проверьте его состояние в разделе «Мои заказы».")
        if conn.execute("SELECT COUNT(*) FROM num_commerce_order WHERE user_id=? AND created>=?",(uid,int(time.time())-86400)).fetchone()[0]>=20:
            abort(429)
        ref="num_pdf_"+secrets.token_hex(16)
        stamp=int(time.time())
        conn.execute("INSERT INTO num_commerce_order(reference,user_id,product,amount_minor,currency,merchant,sandbox,state,created,updated,terms) VALUES(?,?,?,?,?,?,?,'pending',?,?,?)",
                     (ref,uid,PRODUCT,p["price_minor"],"UAH",cfg["merchant"],int(cfg["sandbox"]),stamp,stamp,cfg["terms"] if https_link(cfg["terms"]) else ""))
        conn.execute("INSERT INTO num_commerce_subject VALUES(?,?,?)",(ref,uid,birth))
        return ref


def matching_config(row,cfg):
    return cfg["configured"] and row["merchant"]==cfg["merchant"] and bool(row["sandbox"])==cfg["sandbox"]


def checkout_fields(row,cfg):
    amount=money(row["amount_minor"])
    fields={"merchantAccount":cfg["merchant"],"merchantAuthType":"SimpleSignature",
            "merchantDomainName":cfg["domain"],"orderReference":row["reference"],"orderDate":str(row["created"]),
            "amount":amount,"currency":"UAH","productName[]":TITLE,"productCount[]":"1","productPrice[]":amount,
            "returnUrl":ORIGIN+"/payments/wayforpay/return","serviceUrl":ORIGIN+"/payments/wayforpay/webhook","orderLifetime":"3600"}
    fields["merchantSignature"]=signature(cfg["secret"],[cfg["merchant"],cfg["domain"],row["reference"],row["created"],amount,"UAH",TITLE,"1",amount])
    return fields


SIGNED=("merchantAccount","orderReference","amount","currency","authCode","cardPan","transactionStatus","reasonCode")


def verified(row,payload,cfg):
    if not matching_config(row,cfg) or not isinstance(payload,dict):
        return False
    if not all(key in payload and (payload[key] is None or type(payload[key]) in (str,int,Decimal)) for key in SIGNED):
        return False
    try:
        amount=Decimal(str(payload["amount"]))
        if not amount.is_finite() or amount*100 != row["amount_minor"]:
            return False
    except (InvalidOperation,ValueError):
        return False
    sig=payload.get("merchantSignature")
    return (payload["merchantAccount"]==row["merchant"] and payload["orderReference"]==row["reference"] and
            payload["currency"]=="UAH" and isinstance(sig,str) and re.fullmatch(r"[a-fA-F0-9]{32}",sig) is not None and
            hmac.compare_digest(signature(cfg["secret"],[payload[k] for k in SIGNED]),sig.lower()))


def apply_verified(conn,ref,payload,cfg):
    """One transaction for signed status plus entitlement; refund is terminal."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row=conn.execute("SELECT * FROM num_commerce_order WHERE reference=?",(ref,)).fetchone()
        if not row or not verified(row,payload,cfg):
            abort(400)
        status=str(payload["transactionStatus"])
        reason=str(payload["reasonCode"])
        if not re.fullmatch(r"[A-Za-z]{1,40}",status) or not re.fullmatch(r"[0-9]{1,12}",reason):
            abort(400)
        old=row["state"]
        new=old
        now=int(time.time())
        if status.lower() in {"refunded","voided"}:
            new="refunded"
            conn.execute("DELETE FROM num_commerce_entitlement WHERE reference=?",(ref,))
        elif status=="Approved" and reason=="1100" and old not in {"refunded","approved","duplicate","sandbox_approved"}:
            if row["sandbox"]:
                new="sandbox_approved"
            else:
                subject=conn.execute("SELECT user_id,birth FROM num_commerce_subject WHERE reference=?",(ref,)).fetchone()
                if not subject or subject["user_id"]!=row["user_id"]:
                    abort(409)
                previous=conn.execute("SELECT reference FROM num_commerce_entitlement WHERE user_id=? AND birth=?",
                                      (row["user_id"],subject["birth"])).fetchone()
                if previous and previous["reference"]!=ref:
                    new="duplicate"
                else:
                    conn.execute("INSERT OR IGNORE INTO num_commerce_entitlement VALUES(?,?,?)",(row["user_id"],subject["birth"],ref))
                    new="approved"
        elif status.lower() in {"declined","expired"} and old=="pending":
            new="declined"
        # Late pending/declined notifications cannot undo approved or refunded state.
        if old == new and old in {"approved","refunded","duplicate","sandbox_approved"}:
            return new
        conn.execute("UPDATE num_commerce_order SET state=?,updated=?,provider_status=?,reason_code=?,paid_at=CASE WHEN ? IN ('approved','sandbox_approved','duplicate') THEN COALESCE(paid_at,?) ELSE paid_at END WHERE reference=?",
                     (new,now,status,reason,new,now,ref))
    return new


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def check_status(row,cfg):
    body={"transactionType":"CHECK_STATUS","merchantAccount":cfg["merchant"],"orderReference":row["reference"],
          "merchantSignature":signature(cfg["secret"],[cfg["merchant"],row["reference"]]),"apiVersion":1}
    fixture=current_app.config.get("NUMEROLOGY_WFP_STATUS_TRANSPORT")
    if fixture and current_app.testing:
        return fixture(body)
    query=urllib.request.Request(STATUS_API, data=json.dumps(body).encode(),headers={"Content-Type":"application/json"},method="POST")
    with urllib.request.build_opener(NoRedirect).open(query,timeout=10) as response:
        raw=response.read(32769)
        if len(raw)>32768:
            raise ValueError
    return json.loads(raw,parse_float=Decimal)


def bearer(db,write=False):
    key="NUMEROLOGY_ADMIN_WRITE_TOKEN" if write else "NUMEROLOGY_ADMIN_API_TOKEN"
    other="NUMEROLOGY_ADMIN_API_TOKEN" if write else "NUMEROLOGY_ADMIN_WRITE_TOKEN"
    token=current_app.config.get(key,"")
    if not _owner_uid(db) or not _separate(token,"NUMEROLOGY_ADMIN_OWNER_SECRET",other):
        abort(404)
    if not hmac.compare_digest(request.headers.get("Authorization","").encode(),("Bearer "+token).encode()):
        abort(401)


def register(app,db):
    for key,suffix in {"NUMEROLOGY_WFP_ACCOUNT":"ACCOUNT","NUMEROLOGY_WFP_SECRET":"SECRET","NUMEROLOGY_WFP_DOMAIN":"DOMAIN","NUMEROLOGY_WFP_MODE":"MODE","NUMEROLOGY_WFP_TERMS":"TERMS","NUMEROLOGY_WFP_SUPPORT":"SUPPORT"}.items():
        app.config.setdefault(key,os.getenv("NUMEROLOGY_WFP_"+suffix,""))
    app.config.setdefault("NUMEROLOGY_WFP_LIVE_ENABLED",os.getenv("NUMEROLOGY_WFP_LIVE_ENABLED")=="1")
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/admin/commerce",methods=["GET","POST"])
    def admin_commerce():
        if admin_role(db)!="owner":
            abort(404)
        error = None
        status = 200
        if request.method=="POST":
            try:
                if request.form.get("confirm")!="1":
                    abort(400, description="Подтвердите изменение настроек.")
                mode=request.form.get("mode")
                try:
                    amount=price_minor(request.form.get("price","")) if request.form.get("price") else 0
                    revision=int(request.form.get("revision",""))
                except ValueError:
                    abort(400, description="Введите корректную цену, например 199 или 199,50. Для бесплатного режима укажите 0 или оставьте поле пустым.")
                with _write(db,{"owner"}):
                    set_policy(db,mode,amount,revision,g.user["id"])
                return redirect(url_for("admin_commerce", saved="1"),303)
            except (BadRequest, Conflict) as exc:
                error, status = exc.description, exc.code
        return render_template("numerology_commerce_admin.html",data=admin_summary(db),modes=MODES,states=STATES,money=money,
                               error=error,saved=request.args.get("saved")=="1"), status

    @app.errorhandler(409)
    def commerce_conflict(exc):
        if request.endpoint == "cabinet_reading":
            return render_template("numerology_commerce_conflict.html",message=exc.description),409
        if request.endpoint == "commerce_api_update":
            return jsonify({"status":"conflict","message":exc.description}),409
        return exc

    @app.post("/admin/commerce/vip")
    def commerce_vip():
        if admin_role(db)!="owner":
            abort(404)
        uid=request.form.get("user_id",type=int)
        enabled=request.form.get("enabled")
        if not uid or enabled not in {"0","1"} or request.form.get("confirm")!="1":
            abort(400)
        with _write(db,{"owner"}) as conn:
            if not conn.execute("SELECT 1 FROM account WHERE id=?",(uid,)).fetchone():
                abort(404)
            if enabled=="1":
                conn.execute("INSERT OR IGNORE INTO num_commerce_vip VALUES(?,?)",(uid,int(time.time())))
            else:
                conn.execute("DELETE FROM num_commerce_vip WHERE user_id=?",(uid,))
            _audit(conn,g.user["id"],"commerce.vip."+("grant" if enabled=="1" else "revoke"),uid)
        return redirect(url_for("admin_commerce"),303)

    @app.get("/api/ops/v1/commerce")
    def commerce_api_status():
        bearer(db)
        return jsonify(public_summary(db))

    @app.post("/api/ops/v1/commerce")
    def commerce_api_update():
        bearer(db,write=True)
        data=request.get_json()
        if not isinstance(data,dict) or set(data)!={"mode","price_minor","revision","confirm"} or data["confirm"] is not True or type(data["revision"]) is not int or not isinstance(data["mode"],str):
            abort(400)
        conn=db()
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            set_policy(db,data["mode"],data["price_minor"],data["revision"],0)
        return jsonify(public_summary(db))

    @app.get("/cabinet/orders")
    def commerce_orders():
        if not g.user:
            return redirect(url_for("login"))
        rows=db().execute("SELECT o.*,s.birth FROM num_commerce_order o JOIN num_commerce_subject s ON s.reference=o.reference AND s.user_id=o.user_id WHERE o.user_id=? ORDER BY o.created DESC LIMIT 100",(g.user["id"],)).fetchall()
        return render_template("numerology_commerce_orders.html",orders=rows,states=STATES,money=money)

    @app.route("/cabinet/orders/<reference>",methods=["GET","POST"])
    def commerce_order(reference):
        if not g.user:
            return redirect(url_for("login"))
        conn=db()
        row=owned_order(conn,g.user["id"],reference)
        cfg=config()
        p=access(db,g.user["id"],row["birth"])
        if request.method=="POST":
            if request.form.get("action")!="check" or not matching_config(row,cfg):
                abort(400)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                stamp=int(time.time())
                if not conn.execute("UPDATE num_commerce_order SET checked=? WHERE reference=? AND user_id=? AND (checked IS NULL OR checked<=?)",(stamp,reference,g.user["id"],stamp-15)).rowcount:
                    abort(429)
            try:
                payload=check_status(row,cfg)
            except (OSError,ValueError,urllib.error.URLError):
                return redirect(url_for("commerce_order",reference=reference,result="unavailable"),303)
            if not verified(row,payload,cfg):
                return redirect(url_for("commerce_order",reference=reference,result="unavailable"),303)
            apply_verified(conn,reference,payload,cfg)
            return redirect(url_for("commerce_order",reference=reference),303)
        fields=checkout_fields(row,cfg) if row["state"]=="pending" and matching_config(row,cfg) and p["ready"] and not p["allowed"] and feature_enabled(db,"portrait") else None
        return render_template("numerology_commerce_order.html",order=row,states=STATES,money=money,fields=fields,
                               terms=row["terms"] if https_link(row["terms"]) else None,
                               support=cfg["support"] if https_link(cfg["support"]) else None,
                               can_check=matching_config(row,cfg),result=request.args.get("result"),
                               already_free=p["allowed"] and row["state"]!="approved")

    @app.post("/payments/wayforpay/webhook")
    def commerce_webhook():
        # WayForPay sends JSON bytes even if content-type is form-like. No card values persisted.
        try:
            payload=json.loads(request.get_data(cache=False),parse_float=Decimal)
        except (ValueError,UnicodeError,RecursionError):
            abort(400)
        ref=payload.get("orderReference") if isinstance(payload,dict) else None
        if not isinstance(ref,str) or not re.fullmatch(r"num_pdf_[a-f0-9]{32}",ref):
            abort(400)
        cfg=config()
        apply_verified(db(),ref,payload,cfg)
        now=int(time.time())
        return jsonify({"orderReference":ref,"status":"accept","time":now,"signature":signature(cfg["secret"],[ref,"accept",now])})

    @app.route("/payments/wayforpay/return",methods=["GET","POST"])
    def commerce_return():
        # Browser redirect never proves a payment.
        return redirect(url_for("commerce_orders"),303)
