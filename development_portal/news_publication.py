"""Independent Telegram news publication snapshots of the existing editorial CMS."""
from __future__ import annotations

import hashlib
import json

from editorial_media import asset_row
from flask import abort, jsonify, request
from numerology_admin import feature_enabled

LOCALES={"ru","uk","en"}
SCHEMA="""
CREATE TABLE IF NOT EXISTS num_editorial_bot_publication (
 slug TEXT PRIMARY KEY REFERENCES num_admin_article(slug) ON DELETE CASCADE,
 title TEXT NOT NULL, summary TEXT NOT NULL, body TEXT NOT NULL, metadata TEXT NOT NULL,
 locale TEXT NOT NULL CHECK(locale IN ('ru','uk','en')), published_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS num_editorial_bot_media (
 slug TEXT NOT NULL REFERENCES num_editorial_bot_publication(slug) ON DELETE CASCADE,
 media_id INTEGER NOT NULL REFERENCES num_editorial_media(id) ON DELETE RESTRICT,
 PRIMARY KEY(slug,media_id)
);
CREATE INDEX IF NOT EXISTS num_editorial_bot_locale ON num_editorial_bot_publication(locale,published_at);
"""


def bot_snapshot(conn, slug):
    row=conn.execute("SELECT title,summary,body,metadata,locale,published_at FROM num_editorial_bot_publication WHERE slug=?",(slug,)).fetchone()
    return dict(row) if row else None


def publication_token(row):
    return hashlib.sha256((row["slug"]+"\n"+row["published_at"]).encode()).hexdigest()[:16]


def publish_bot(conn, slug, actor):
    from editorial_cms import now, save_version, snapshot, validate_media

    value=snapshot(conn,slug)
    if not value or value["archived"]:
        abort(404)
    ids=validate_media(conn,value["body"],value["meta"])
    metadata=dict(value["meta"])
    locale=metadata.get("locale","ru")
    if locale not in LOCALES:
        abort(400)
    metadata["locale"]=locale
    conn.execute("""INSERT INTO num_editorial_bot_publication(slug,title,summary,body,metadata,locale,published_at)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(slug) DO UPDATE SET title=excluded.title,
                    summary=excluded.summary,body=excluded.body,metadata=excluded.metadata,
                    locale=excluded.locale,published_at=excluded.published_at""",
                 (slug,value["title"],value["summary"],value["body"],json.dumps(metadata,ensure_ascii=False),locale,now()))
    conn.execute("DELETE FROM num_editorial_bot_media WHERE slug=?",(slug,))
    conn.executemany("INSERT INTO num_editorial_bot_media VALUES(?,?)",[(slug,mid) for mid in sorted(ids)])
    save_version(conn,slug,actor,"publish-bot")


def unpublish_bot(conn,slug,actor):
    from editorial_cms import save_version

    if conn.execute("DELETE FROM num_editorial_bot_publication WHERE slug=?",(slug,)).rowcount:
        save_version(conn,slug,actor,"unpublish-bot")


def detail(conn, aid):
    from editorial_cms import article_blocks

    row=conn.execute("""SELECT a.id,a.published_at AS website_published,b.*
                        FROM num_editorial_bot_publication b JOIN num_admin_article a ON a.slug=b.slug
                        WHERE a.id=?""",(aid,)).fetchone()
    if not row:
        abort(404)
    metadata=json.loads(row["metadata"])
    media=[]
    albums=[]
    text=[]

    def add(mid):
        if any(value["id"]==mid for value in media):
            return
        item=asset_row(conn,mid)
        if item and conn.execute("SELECT 1 FROM num_editorial_bot_media WHERE slug=? AND media_id=?",(row["slug"],mid)).fetchone():
            media.append({key:item[key] for key in ("id","title","alt","kind","mime","bytes")})

    if metadata.get("cover"):
        add(metadata["cover"])
    for kind,value in article_blocks(conn,row["body"]):
        if kind in ("image","video","attachment"):
            add(value["id"])
        elif kind=="album":
            ids=[item["id"] for item in value]
            for mid in ids:
                add(mid)
            if 2<=len(ids)<=10 and ids not in albums:
                albums.append(ids)
        elif kind=="bullet":
            text.append("• "+value)
        elif kind=="quote":
            text.append("› "+value)
        else:
            text.append(value)
    allowed={item["id"] for item in media}
    return {
        "id":row["id"],"slug":row["slug"],"title":row["title"],"summary":row["summary"],
        "locale":row["locale"],"published_at":row["published_at"],"revision":publication_token(row),
        "text":"\n\n".join(text)[:40_000],"media":media,
        "albums":[ids for ids in albums if set(ids)<=allowed],
        "website":bool(row["website_published"]),
    }


def register(app,db):
    with app.app_context(),db() as conn:
        conn.executescript(SCHEMA)

    def require_public():
        if not feature_enabled(db,"public_library"):
            abort(404)

    @app.get("/api/news/v1")
    def editorial_bot_feed():
        require_public()
        locale=request.args.get("lang","ru")
        if locale not in LOCALES:
            abort(400)
        rows=db().execute("""SELECT a.id,b.locale,b.title,b.summary,b.published_at
                             FROM num_editorial_bot_publication b JOIN num_admin_article a ON a.slug=b.slug
                             WHERE b.locale=? ORDER BY b.published_at DESC,a.id DESC LIMIT 12""",(locale,)).fetchall()
        return jsonify({"version":1,"items":[dict(row) for row in rows]})

    @app.get("/api/news/v1/<int:aid>")
    def editorial_bot_detail(aid):
        require_public()
        if not 0<aid<2**63:
            abort(404)
        return jsonify({"version":1,"item":detail(db(),aid)})

    @app.get("/api/news/v1/<int:aid>/media/<int:mid>")
    def editorial_bot_media(aid,mid):
        from editorial_cms import asset_response

        require_public()
        if not 0<aid<2**63 or not 0<mid<2**63:
            abort(404)
        conn=db()
        if not conn.execute("""SELECT 1 FROM num_editorial_bot_media m
                              JOIN num_admin_article a ON a.slug=m.slug
                              JOIN num_editorial_bot_publication p ON p.slug=m.slug
                              WHERE a.id=? AND m.media_id=?""",(aid,mid)).fetchone():
            abort(404)
        return asset_response(conn,mid)
