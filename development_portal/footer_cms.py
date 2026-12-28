"""Editorial footer links; fixed brand, credits and safety notes are not editable."""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from urllib.parse import urlsplit

from flask import abort, g, redirect, render_template, request, url_for
from numerology_admin import _audit, _write, admin_role

GROUPS = {
    "explore":"Исследуй","contact":"Обратная связь","social":"Социальные сети",
    "information":"Информация","account":"Личный кабинет","support":"Служба поддержки","legal":"Правовая информация",
}
LEGACY_LEGAL = [
    ("legal","Политика конфиденциальности","",10,0),("legal","Условия использования","",20,0),
    ("legal","Оплата и возврат","",30,0),
]
LEGAL_LINKS = [
    ("legal","Политика конфиденциальности","/legal/privacy?lang=ru",10,1),
    ("legal","Условия использования","/legal/terms?lang=ru",20,1),
    ("legal","Оплата и возврат","/legal/payments?lang=ru",30,1),
    ("legal","Cookies и приватность","/legal/cookies?lang=ru",40,1),
    ("legal","Контакты и реквизиты","/legal/contact?lang=ru",50,1),
    ("legal","Границы метода","/legal/method?lang=ru",60,1),
    ("legal","Новости и уведомления","/legal/communications?lang=ru",70,1),
]
DEFAULTS = [
    ("explore","Энциклопедия","/learn",10,1),("explore","Журнал","/articles",20,1),
    ("explore","Методы и источники","/learn/evidence",30,1),("explore","Музей чисел","/atlas",40,1),
    ("explore","Расчёт по дате","/numerology/",50,1),("explore","Личный кабинет","/cabinet",60,1),
    ("information","Карта сайта","/sitemap.xml",10,1),("information","Психоматрица","/learn/matrix",20,1),
    ("information","Жизненные ситуации","/learn/situations",30,1),("information","Практики","/learn/practice",40,1),
    ("account","Мой кабинет","/cabinet",10,1),("account","Мои заказы","/cabinet/orders",20,1),
    ("account","Закладки","/cabinet/library",30,1),("account","Безопасность и данные","/cabinet/security",40,1),
    ("support","Восстановление доступа","/password-recovery",10,1),("support","Почта и отчёты","/cabinet/email",20,1),
    ("social","Telegram · NumerologicsBot","https://t.me/NumerologicsBot",10,1),
    ("contact","Связь с OmniFactory","https://omnifactory.up.railway.app/studio#contact",5,1),
    ("contact","Телефон","",10,0),("contact","Электронная почта","",20,0),
    ("social","Facebook","",20,0),("social","Instagram","",30,0),("social","YouTube","",40,0),
    *LEGAL_LINKS,
]
SCHEMA="""
CREATE TABLE IF NOT EXISTS num_footer_link (
 id INTEGER PRIMARY KEY, section TEXT NOT NULL, label TEXT NOT NULL,
 href TEXT NOT NULL, position INTEGER NOT NULL, visible INTEGER NOT NULL CHECK(visible IN (0,1))
);
CREATE TABLE IF NOT EXISTS num_footer_init (id INTEGER PRIMARY KEY CHECK(id=1));
CREATE TABLE IF NOT EXISTS num_legal_footer_init (id INTEGER PRIMARY KEY CHECK(id=1));
"""


def valid_href(raw):
    if not isinstance(raw,str) or not raw or len(raw)>350 or re.search(r"[\s\\\x00-\x1f\x7f]",raw):
        return False
    if raw.startswith("/") and not raw.startswith("//"):
        # No scheme-relative, escaped-leading separator or path traversal.
        return not re.match(r"/(?:%2[fF]|%5[cC])",raw) and not any(piece==".." for piece in urlsplit(raw).path.split("/"))
    if raw.startswith("mailto:"):
        return bool(re.fullmatch(r"mailto:[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",raw))
    if raw.startswith("tel:"):
        return bool(re.fullmatch(r"tel:\+[0-9]{7,15}",raw))
    try:
        p=urlsplit(raw)
        return p.scheme=="https" and bool(p.hostname) and not p.username and not p.password
    except ValueError:
        return False


def public_menu(conn):
    rows=conn.execute("SELECT section,label,href FROM num_footer_link WHERE visible=1 ORDER BY position,id").fetchall()
    flags=dict(conn.execute("SELECT key,enabled FROM num_admin_feature"))
    result={key:[] for key in GROUPS}
    for section,label,href in rows:
        if section not in GROUPS or not valid_href(href):
            continue
        if (href.startswith(("/learn","/articles")) and not flags.get("public_library",1)) or (href.startswith("/atlas") and not flags.get("atlas",1)):
            continue
        result[section].append({"label":label,"href":href})
    return result


def menu_for_path(path):
    """The mounted legacy calculator gets the same published menu, read-only."""
    try:
        # Read-only connection; no writes to the legacy or active database.
        from pathlib import Path

        uri=Path(path).resolve().as_uri()+"?mode=ro"
        with closing(sqlite3.connect(uri,uri=True,timeout=0.3)) as conn:
            return public_menu(conn)
    except (sqlite3.Error,ValueError):
        return None


def register(app,db):
    with app.app_context():
        conn=db()
        conn.executescript(SCHEMA)
        with conn:
            if conn.execute("INSERT OR IGNORE INTO num_footer_init VALUES(1)").rowcount:
                conn.executemany("INSERT INTO num_footer_link(section,label,href,position,visible) VALUES(?,?,?,?,?)",DEFAULTS)
            # One additive revision. Only replace the exact, untouched placeholder
            # set from the original release; never overwrite a customized group.
            if conn.execute("INSERT OR IGNORE INTO num_legal_footer_init VALUES(1)").rowcount:
                existing=[tuple(row) for row in conn.execute(
                    "SELECT section,label,href,position,visible FROM num_footer_link WHERE section='legal' ORDER BY position,id"
                )]
                if existing==LEGACY_LEGAL:
                    for section,label,href,position,visible in LEGAL_LINKS[:3]:
                        conn.execute("UPDATE num_footer_link SET href=?,visible=? WHERE section=? AND label=? AND position=?",
                                     (href,visible,section,label,position))
                    conn.executemany("INSERT INTO num_footer_link(section,label,href,position,visible) VALUES(?,?,?,?,?)",
                                     LEGAL_LINKS[3:])
        g.pop("db").close()

    @app.context_processor
    def footer_context():
        return {"footer_menu":public_menu(db()),"footer_groups":GROUPS}

    @app.route("/admin/footer",methods=["GET","POST"])
    def footer_admin():
        if admin_role(db)!="owner":
            abort(404)
        error=None
        if request.method=="POST":
            action=request.form.get("action")
            rid=request.form.get("id",type=int)
            if request.form.get("confirm")!="1":
                abort(400)
            if action=="save":
                section=request.form.get("section")
                label=request.form.get("label","").strip()
                href=request.form.get("href","").strip()
                position=request.form.get("position",type=int)
                visible=int(request.form.get("visible")=="1")
                if section not in GROUPS or not 2<=len(label)<=64 or position is None or not 0<=position<=999 or (not href and visible) or (href and not valid_href(href)):
                    error="Укажи корректное название, группу и безопасный адрес. Пустая ссылка может быть только скрытой."
                else:
                    with _write(db,{"owner"}) as conn:
                        if rid:
                            if not conn.execute("UPDATE num_footer_link SET section=?,label=?,href=?,position=?,visible=? WHERE id=?",
                                                (section,label,href,position,visible,rid)).rowcount:
                                abort(404)
                        else:
                            if conn.execute("SELECT count(*) FROM num_footer_link").fetchone()[0]>=100:
                                abort(409)
                            rid=conn.execute("INSERT INTO num_footer_link(section,label,href,position,visible) VALUES(?,?,?,?,?)",
                                             (section,label,href,position,visible)).lastrowid
                        _audit(conn,g.user["id"],"footer.save",rid)
            elif action=="delete" and rid:
                with _write(db,{"owner"}) as conn:
                    if not conn.execute("DELETE FROM num_footer_link WHERE id=?",(rid,)).rowcount:
                        abort(404)
                    _audit(conn,g.user["id"],"footer.delete",rid)
            else:
                abort(400)
            if not error:
                return redirect(url_for("footer_admin"),303)
        links=db().execute("SELECT * FROM num_footer_link ORDER BY section,position,id").fetchall()
        return render_template("footer_admin.html",links=links,groups=GROUPS,error=error),400 if error else 200
