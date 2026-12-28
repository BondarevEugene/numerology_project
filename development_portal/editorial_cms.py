"""Editorial CMS: bounded multimedia and independent immutable website/bot snapshots."""
import hashlib
import io
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

from editorial_media import (
    BY_MIME,
    KINDS,
    MEDIA_LIMIT,
    asset_row,
    expected,
    marker,
    sanitize,
)
from flask import (
    abort,
    current_app,
    g,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from news_publication import LOCALES, bot_snapshot, publish_bot, unpublish_bot
from numerology_admin import _audit, _write, admin_role, feature_enabled

ROLES = {"owner", "admin", "editor"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SCHEMA = """
CREATE TABLE IF NOT EXISTS num_editorial_category (
 slug TEXT PRIMARY KEY, title TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS num_editorial_media (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, alt TEXT NOT NULL,
 mime TEXT NOT NULL, data BLOB NOT NULL, bytes INTEGER NOT NULL,
 width INTEGER NOT NULL, height INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS num_editorial_article (
 slug TEXT PRIMARY KEY REFERENCES num_admin_article(slug) ON DELETE CASCADE,
 draft TEXT NOT NULL DEFAULT '{}', live TEXT, archived INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS num_editorial_revision (
 id INTEGER PRIMARY KEY, slug TEXT NOT NULL REFERENCES num_admin_article(slug) ON DELETE CASCADE,
 actor INTEGER NOT NULL, event TEXT NOT NULL, snapshot TEXT NOT NULL, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS num_editorial_revision_slug ON num_editorial_revision(slug,id);
CREATE TABLE IF NOT EXISTS num_editorial_live_media (
 slug TEXT NOT NULL REFERENCES num_admin_article(slug) ON DELETE CASCADE,
 media_id INTEGER NOT NULL REFERENCES num_editorial_media(id) ON DELETE RESTRICT,
 PRIMARY KEY(slug,media_id)
);
"""
CATEGORIES = (
    ("self-reflection", "Самопознание"), ("practice", "Практика"),
    ("psychology", "Психология"), ("methods", "Методы и источники"), ("news", "Новости"),
)


def now():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def data(value):
    return json.loads(value) if value else {}


def meta(conn, slug, live=False):
    row = conn.execute("SELECT draft,live,archived FROM num_editorial_article WHERE slug=?", (slug,)).fetchone()
    return data(row["live" if live else "draft"]) if row else {}


def archive_state(conn, slug):
    row = conn.execute("SELECT archived FROM num_editorial_article WHERE slug=?", (slug,)).fetchone()
    return bool(row and row[0])


def snapshot(conn, slug):
    row = conn.execute("SELECT title,summary,body FROM num_admin_article WHERE slug=?", (slug,)).fetchone()
    if not row:
        return None
    return {**dict(row), "meta": meta(conn, slug), "archived": archive_state(conn, slug)}


def revision(conn, slug):
    row = conn.execute("SELECT published_at FROM num_admin_article WHERE slug=?", (slug,)).fetchone()
    value = [snapshot(conn, slug), row[0] if row else None, meta(conn, slug, True), bot_snapshot(conn,slug)]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def save_version(conn, slug, actor, event):
    value = snapshot(conn, slug)
    if value is None:
        abort(404)
    conn.execute("INSERT INTO num_editorial_revision(slug,actor,event,snapshot,at) VALUES(?,?,?,?,?)",
                 (slug, actor, event, json.dumps(value, ensure_ascii=False), now()))


def ensure_baseline(conn, slug, actor):
    if snapshot(conn,slug) and not conn.execute("SELECT 1 FROM num_editorial_revision WHERE slug=? LIMIT 1", (slug,)).fetchone():
        save_version(conn,slug,actor,"baseline")


def media_ids(body, metadata, *, strict=False):
    result = set()
    for line in body.splitlines():
        if value:=marker(line,strict=strict):
            result.update(value[1])
    if metadata.get("cover"):
        result.add(metadata["cover"])
    if strict and len(result)>12:
        abort(400,"Не более 12 медиафайлов в публикации.")
    return result


def validate_media(conn, body, metadata):
    ids=media_ids(body,metadata,strict=True)
    for line in body.splitlines():
        if value:=marker(line):
            kind,mids=value
            for mid in mids:
                item=asset_row(conn,mid)
                if not item or not expected(kind,item["mime"]):
                    abort(400,"Медиафайл не найден или не соответствует маркеру.")
    if cover:=metadata.get("cover"):
        item=asset_row(conn,cover)
        if not item or not expected("cover",item["mime"]):
            abort(400,"Обложка должна быть изображением.")
    return ids


def publish(conn, slug, actor):
    value = snapshot(conn, slug)
    if not value or value["archived"]:
        abort(404)
    ids = validate_media(conn, value["body"], value["meta"])
    conn.execute("UPDATE num_admin_article SET live_title=title,live_summary=summary,live_body=body,published_at=? WHERE slug=?",
                 (now(), slug))
    # The category label is a snapshot too. Editing a category or a draft cannot change a live article.
    live = dict(value["meta"])
    category = conn.execute("SELECT title FROM num_editorial_category WHERE slug=?", (live.get("category"),)).fetchone()
    live["category_title"] = category[0] if category else ""
    # Old materials lacked locale; only explicit new drafts contain the field.
    if "locale" in live and live["locale"] not in LOCALES:
        abort(400)
    conn.execute("INSERT INTO num_editorial_article(slug,live) VALUES(?,?) ON CONFLICT(slug) DO UPDATE SET live=excluded.live",
                 (slug, json.dumps(live, ensure_ascii=False)))
    conn.execute("DELETE FROM num_editorial_live_media WHERE slug=?", (slug,))
    conn.executemany("INSERT INTO num_editorial_live_media VALUES(?,?)", [(slug, mid) for mid in sorted(ids)])
    save_version(conn, slug, actor, "publish")


def unpublish(conn, slug, actor):
    if not conn.execute("UPDATE num_admin_article SET live_title=NULL,live_summary=NULL,live_body=NULL,published_at=NULL WHERE slug=?", (slug,)).rowcount:
        abort(404)
    conn.execute("UPDATE num_editorial_article SET live=NULL WHERE slug=?", (slug,))
    conn.execute("DELETE FROM num_editorial_live_media WHERE slug=?", (slug,))
    save_version(conn, slug, actor, "unpublish")


def article_blocks(conn, body):
    """Format only an intentionally small markup vocabulary; templates escape every string."""
    blocks = []
    paragraph = []

    def flush():
        if paragraph:
            blocks.append(("paragraph", "\n".join(paragraph)))
            paragraph.clear()

    for line in body.splitlines():
        line = line.strip()
        value=marker(line,strict=False)
        if value:
            flush()
            kind,ids=value
            rows=[item for mid in ids if (item:=asset_row(conn,mid)) and expected(kind,item["mime"])]
            if kind=="album" and len(rows)==len(ids):
                blocks.append(("album",rows))
            elif kind!="album" and rows:
                blocks.append((kind,rows[0]))
        elif line.startswith(("## ", "### ", "> ", "- ")):
            flush()
            prefix = next(p for p in ("### ", "## ", "> ", "- ") if line.startswith(p))
            blocks.append(({"## ":"heading", "### ":"subheading", "> ":"quote", "- ":"bullet"}[prefix], line[len(prefix):]))
        elif line:
            paragraph.append(line)
        else:
            flush()
    flush()
    return blocks


def decorated(conn, article, *, live=True):
    result = dict(article)
    result["metadata"] = meta(conn, article["slug"], live)
    result["locale"] = result["metadata"].get("locale","ru")
    cover = result["metadata"].get("cover")
    result["cover"] = asset_row(conn,cover) if cover else None
    if result["cover"] and not expected("cover",result["cover"]["mime"]):
        result["cover"]=None
    return result


def field(name, maximum, required=False):
    value = request.form.get(name, "").strip()
    if len(value) > maximum or (required and not value):
        abort(400)
    return value


def slug_field(name="slug"):
    slug = field(name, 80, True)
    if not SLUG.fullmatch(slug):
        abort(400)
    return slug


def new_metadata(conn):
    category = field("category", 80)
    if category and not conn.execute("SELECT 1 FROM num_editorial_category WHERE slug=?", (category,)).fetchone():
        abort(400)
    cover = field("cover", 10)
    if cover and not re.fullmatch(r"[1-9][0-9]{0,9}",cover):
        abort(400)
    locale=field("locale",4) or "ru"
    if locale not in LOCALES:
        abort(400)
    return {"category":category, "seo_title":field("seo_title", 100), "seo_description":field("seo_description", 200),
            "cover":int(cover) if cover else None,"locale":locale}


def require_editor(db):
    if admin_role(db) not in ROLES:
        abort(404)


def asset_metadata(conn):
    return [dict(row)|{"kind":BY_MIME.get(row["mime"],"unknown")} for row in conn.execute("SELECT id,title,alt,mime,width,height,bytes FROM num_editorial_media ORDER BY id DESC LIMIT 200")]


def asset_response(conn,mid):
    row=conn.execute("SELECT data,mime FROM num_editorial_media WHERE id=?",(mid,)).fetchone()
    if not row or row["mime"] not in BY_MIME:
        abort(404)
    kind=BY_MIME[row["mime"]]
    return send_file(io.BytesIO(row["data"]),mimetype=row["mime"],
                     download_name=f"editorial-{mid}{KINDS[kind][1]}",
                     as_attachment=kind in ("pdf","text"),conditional=True,
                     etag=hashlib.sha256(row["data"]).hexdigest())


def register(app, db):
    from news_publication import register as register_news
    with app.app_context(), db() as conn:
        conn.executescript(SCHEMA)
        conn.executemany("INSERT OR IGNORE INTO num_editorial_category VALUES(?,?)", CATEGORIES)
    register_news(app,db)

    @app.get("/admin/editorial")
    def editorial_index():
        require_editor(db)
        conn = db()
        articles = conn.execute("SELECT * FROM num_admin_article ORDER BY updated_at DESC,id DESC LIMIT 500").fetchall()
        rows = [dict(row) | {"archived":archive_state(conn,row["slug"]), "metadata":meta(conn,row["slug"]), "bot":conn.execute("SELECT published_at FROM num_editorial_bot_publication WHERE slug=?",(row["slug"],)).fetchone(),
                             "changed":bool(row["published_at"] and (row["title"] != row["live_title"] or row["summary"] != row["live_summary"] or row["body"] != row["live_body"] or meta(conn,row["slug"]) != {k:v for k,v in meta(conn,row["slug"],True).items() if k!="category_title"}))}
                for row in articles]
        query = request.args.get("q","").strip()[:120]
        selected_status = request.args.get("status","all")
        if selected_status not in {"all","draft","published","changed","archived"}:
            abort(400)
        totals = {"articles":len(rows), "published":sum(bool(row["published_at"]) for row in rows),
                  "bot":sum(bool(row["bot"]) for row in rows)}
        for row in rows:
            row["state"] = "archived" if row["archived"] else "changed" if row["changed"] else "published" if row["published_at"] else "draft"
        rows = [row for row in rows if (selected_status=="all" or row["state"]==selected_status) and
                (not query or query.casefold() in (row["title"]+" "+row["slug"]+" "+row["summary"]).casefold())]
        return render_template("editorial_index.html", articles=rows, totals=totals, query=query, selected_status=selected_status,
                               categories=conn.execute("SELECT * FROM num_editorial_category ORDER BY title").fetchall(),
                               media=asset_metadata(conn))

    @app.post("/admin/editorial/categories")
    def editorial_category():
        require_editor(db)
        slug, title = slug_field(), field("title", 80, True)
        with _write(db, ROLES) as conn:
            if not conn.execute("SELECT 1 FROM num_editorial_category WHERE slug=?", (slug,)).fetchone() and conn.execute("SELECT COUNT(*) FROM num_editorial_category").fetchone()[0]>=100:
                abort(409)
            conn.execute("INSERT INTO num_editorial_category VALUES(?,?) ON CONFLICT(slug) DO UPDATE SET title=excluded.title", (slug,title))
            _audit(conn,g.user["id"],"editorial.category",slug)
        return redirect(url_for("editorial_index")+"#categories",303)

    @app.post("/admin/editorial/media")
    def editorial_upload():
        require_editor(db)
        title, alt = field("title",120,True), field("alt",200,True)
        kind = field("kind",12) or "image"
        uploads=request.files.getlist("image")
        if len(uploads)!=1:
            abort(400)
        mime,safe,width,height=sanitize(kind,uploads[0].stream)
        if shutil.disk_usage(Path(current_app.config["DATABASE"]).parent).free < 2*len(safe)+16*1024*1024:
            abort(409,"Недостаточно свободного места.")
        with _write(db, ROLES) as conn:
            count,total = conn.execute("SELECT COUNT(*),COALESCE(SUM(bytes),0) FROM num_editorial_media").fetchone()
            if count>=200 or total+len(safe)>MEDIA_LIMIT:
                abort(409,"Медиатека заполнена (200 файлов / 48 МБ).")
            mid=conn.execute("INSERT INTO num_editorial_media(title,alt,mime,data,bytes,width,height,created_at) VALUES(?,?,?,?,?,?,?,?)",
                             (title,alt,mime,safe,len(safe),width,height,now())).lastrowid
            _audit(conn,g.user["id"],"editorial.media",mid)
        return redirect(url_for("editorial_index")+"#media",303)

    @app.post("/admin/editorial/media/<int:mid>/remove")
    def editorial_remove_image(mid):
        require_editor(db)
        if request.form.get("confirm")!="1":
            abort(400)
        with _write(db, ROLES) as conn:
            if not conn.execute("SELECT 1 FROM num_editorial_media WHERE id=?", (mid,)).fetchone():
                abort(404)
            if (conn.execute("SELECT 1 FROM num_editorial_live_media WHERE media_id=?", (mid,)).fetchone()
                    or conn.execute("SELECT 1 FROM num_editorial_bot_media WHERE media_id=?", (mid,)).fetchone()):
                abort(409)
            for row in conn.execute("SELECT slug,body FROM num_admin_article"):
                if mid in media_ids(row["body"],meta(conn,row["slug"])):
                    abort(409)
            for row in conn.execute("SELECT snapshot FROM num_editorial_revision"):
                old=data(row[0])
                if mid in media_ids(old["body"],old["meta"]):
                    abort(409)
            conn.execute("DELETE FROM num_editorial_media WHERE id=?", (mid,))
            _audit(conn,g.user["id"],"editorial.media.remove",mid)
        return redirect(url_for("editorial_index")+"#media",303)

    @app.get("/admin/editorial/media/<int:mid>")
    def editorial_private_image(mid):
        require_editor(db)
        return asset_response(db(),mid)

    @app.get("/articles/media/<int:mid>")
    def editorial_public_image(mid):
        if not feature_enabled(db,"public_library") or not db().execute(
            "SELECT 1 FROM num_editorial_live_media m JOIN num_admin_article a ON a.slug=m.slug WHERE m.media_id=? AND a.published_at IS NOT NULL LIMIT 1", (mid,)
        ).fetchone():
            abort(404)
        return asset_response(db(),mid)

    @app.route("/admin/editorial/edit/<slug>",methods=["GET","POST"])
    @app.route("/admin/editorial/new",defaults={"slug":""},methods=["GET","POST"])
    def editorial_edit(slug):
        require_editor(db)
        conn=db()
        if request.method=="POST":
            action = request.form.get("action")
            key = slug or slug_field()
            with _write(db, ROLES) as connection:
                old = snapshot(connection,key)
                if slug and not old:
                    abort(404)
                if (not slug and old) or (slug and request.form.get("revision") != revision(connection,key)):
                    # Do not silently replace a colleague's newer draft. Preserve submitted
                    # text for manual recovery, but never issue a fresh revision for it.
                    recovered = {}
                    if action == "save":
                        recovered = {name: request.form.get(name,"")[:limit] for name,limit in (
                            ("title",160),("summary",500),("body",40_000),("category",80),
                            ("cover",10),("seo_title",100),("seo_description",200),("locale",4)
                        )}
                    return render_template("editorial_conflict.html", slug=key,
                                           recovered=recovered, is_new=not bool(slug)), 409
                if old:
                    ensure_baseline(connection,key,g.user["id"])
                if action=="save":
                    title,summary,body = field("title",160,True),field("summary",500,True),field("body",40_000,True)
                    metadata = new_metadata(connection)
                    validate_media(connection,body,metadata)
                    connection.execute("INSERT INTO num_admin_article(slug,title,summary,body,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(slug) DO UPDATE SET title=excluded.title,summary=excluded.summary,body=excluded.body,updated_at=excluded.updated_at",(key,title,summary,body,now()))
                    connection.execute("INSERT INTO num_editorial_article(slug,draft) VALUES(?,?) ON CONFLICT(slug) DO UPDATE SET draft=excluded.draft",(key,json.dumps(metadata,ensure_ascii=False)))
                    save_version(connection,key,g.user["id"],"save")
                elif not old:
                    abort(400)
                elif action=="publish":
                    publish(connection,key,g.user["id"])
                elif action=="unpublish":
                    unpublish(connection,key,g.user["id"])
                elif action=="publish-bot":
                    if request.form.get("confirm_bot")!="1":
                        abort(400)
                    publish_bot(connection,key,g.user["id"])
                elif action=="unpublish-bot":
                    if request.form.get("confirm_bot")!="1":
                        abort(400)
                    unpublish_bot(connection,key,g.user["id"])
                elif action in {"archive","unarchive"}:
                    if action=="archive":
                        unpublish(connection,key,g.user["id"])
                        unpublish_bot(connection,key,g.user["id"])
                    connection.execute("INSERT INTO num_editorial_article(slug,archived) VALUES(?,?) ON CONFLICT(slug) DO UPDATE SET archived=excluded.archived",(key,int(action=="archive")))
                    save_version(connection,key,g.user["id"],action)
                elif action=="restore":
                    rid=request.form.get("version",type=int)
                    row=connection.execute("SELECT snapshot FROM num_editorial_revision WHERE id=? AND slug=?",(rid,key)).fetchone()
                    if not row:
                        abort(404)
                    saved=data(row[0])
                    validate_media(connection,saved["body"],saved["meta"])
                    connection.execute("UPDATE num_admin_article SET title=?,summary=?,body=?,updated_at=? WHERE slug=?",(saved["title"],saved["summary"],saved["body"],now(),key))
                    connection.execute("INSERT INTO num_editorial_article(slug,draft) VALUES(?,?) ON CONFLICT(slug) DO UPDATE SET draft=excluded.draft",(key,json.dumps(saved["meta"],ensure_ascii=False)))
                    save_version(connection,key,g.user["id"],"restore")
                else:
                    abort(400)
                _audit(connection,g.user["id"],"editorial."+action,key)
            return redirect(url_for("editorial_edit",slug=key),303)
        row=conn.execute("SELECT * FROM num_admin_article WHERE slug=?",(slug,)).fetchone() if slug else None
        if slug and not row:
            abort(404)
        return render_template("editorial_edit.html", article=row, metadata=meta(conn,slug),
                               archived=archive_state(conn,slug), revision=revision(conn,slug), bot=bot_snapshot(conn,slug),
                               categories=conn.execute("SELECT * FROM num_editorial_category ORDER BY title").fetchall(),
                               media=asset_metadata(conn), versions=conn.execute("SELECT id,event,at FROM num_editorial_revision WHERE slug=? ORDER BY id DESC LIMIT 50",(slug,)).fetchall())

    @app.get("/admin/editorial/preview/<slug>")
    def editorial_preview(slug):
        require_editor(db)
        row=db().execute("SELECT * FROM num_admin_article WHERE slug=?",(slug,)).fetchone()
        if not row:
            abort(404)
        article=decorated(db(),row,live=False)
        return render_template("public_articles.html",articles=(),article=article,blocks=article_blocks(db(),row["body"]),preview=True)
