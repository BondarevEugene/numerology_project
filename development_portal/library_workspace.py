"""First-party editorial search and explicitly saved reading/practice list.

Only stable public catalog identifiers and user-selected states are stored.
No reading surveillance, birth dates, queries, scores, or private notes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from flask import abort, g, redirect, render_template, request, url_for
from learning_collections import FIELDS, effective_catalog
from numerology_admin import feature_enabled, published_articles
from public_encyclopedia import _cards, _get_rows
from situation_cases import CASES
from situation_library import BY_TOPIC

KINDS = {
    "number": "Образы чисел",
    "case": "Жизненные ситуации",
    "practice": "Практики",
    "article": "Журнал",
    "study": "Учебные статьи",
}
LIMIT = 400
PAGE_SIZE = 16
SCHEMA = """
CREATE TABLE IF NOT EXISTS num_library_save (
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    item TEXT NOT NULL CHECK(length(item) BETWEEN 3 AND 112),
    state TEXT NOT NULL CHECK(state IN ('saved','done')),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id,item)
);
"""


@dataclass(frozen=True)
class Entry:
    key: str
    kind: str
    title: str
    summary: str
    body: str
    url: str


def normalize(value):
    return " ".join(re.findall(r"\w+", value.casefold().replace("ё", "е")))


def catalog(app, db):
    """Current, published content only; no stored copies of editorial material."""
    entries = {}
    if not feature_enabled(db, "public_library"):
        return entries
    rows, _ = _get_rows(app)
    for card in _cards(rows):
        number = card["number"]
        key = f"number:{number}"
        body = " ".join(s["body"] + " " + s["depth"] for s in card["sections"])
        entries[key] = Entry(key, "number", f"Число {number} · {card['title']}",
                             card["theme"], body,
                             url_for("public_encyclopedia_number", number=number))
        for i, section in enumerate(card["sections"], 1):
            key = f"practice:{number}-{i}"
            entries[key] = Entry(key, "practice", f"{section['title']} · число {number}",
                                 section["practice"], card["theme"],
                                 url_for("public_encyclopedia_practice", number=number,
                                         _anchor=f"practice-{i}"))
    for case in CASES:
        key = f"case:{case.id}"
        entries[key] = Entry(key, "case", case.title, case.situation,
                             " ".join((BY_TOPIC[case.topic][2], case.tension, case.question, case.step)),
                             url_for("public_encyclopedia_case", case_id=case.id))
    for article in published_articles(db):
        key = f"article:{article['slug']}"
        entries[key] = Entry(key, "article", article["title"], article["summary"],
                             article["body"], url_for("public_article", slug=article["slug"]))
    for domain in effective_catalog(db):
        for article in domain["articles"]:
            key = f"study:{domain['id']}.{article['id']}"
            body = " ".join(article[field][locale] for field in FIELDS for locale in ("ru", "uk", "en"))
            entries[key] = Entry(key, "study", article["title"]["ru"],
                                 domain["title"]["ru"] + " · " + article["explanation"]["ru"], body,
                                 url_for("learning_article", domain_id=domain["id"],
                                         article_id=article["id"]))
    return entries


def search_entries(entries, query, kind=""):
    terms = normalize(query).split()
    results = []
    for item in entries.values():
        if kind and kind != item.kind:
            continue
        title, summary, body = map(normalize, (item.title, item.summary, item.body))
        if not all(term in title or term in summary or term in body for term in terms):
            continue
        rank = sum(8 * (term in title) + 3 * (term in summary) + (term in body) for term in terms)
        results.append((-rank, item.title.casefold(), item.key, item))
    return [row[-1] for row in sorted(results)]


def _single(query, key, default=""):
    values = query.getlist(key)
    if len(values) > 1:
        abort(400)
    return values[0] if values else default


def _saved_rows(db, uid):
    return db().execute(
        "SELECT item,state,created_at,updated_at FROM num_library_save "
        "WHERE user_id=? ORDER BY updated_at DESC,item", (uid,)
    ).fetchall()


def register(app, db):
    with app.app_context(), db() as connection:
        connection.executescript(SCHEMA)

    @app.context_processor
    def library_context():
        if not g.user or request.endpoint not in {
            "public_encyclopedia_number", "public_encyclopedia_case",
            "public_encyclopedia_practice", "public_article", "library_search", "my_library",
            "learning_article",
        }:
            return {"library_states": {}}
        return {"library_states": {row["item"]: row["state"]
                                   for row in _saved_rows(db, g.user["id"])}}

    @app.get("/learn/search")
    def library_search():
        query = _single(request.args, "q").strip()
        kind = _single(request.args, "kind")
        raw_page = _single(request.args, "page", "1")
        if len(query) > 120 or any(not c.isprintable() for c in query):
            abort(400)
        if kind and kind not in KINDS:
            abort(400)
        if not re.fullmatch(r"[1-9][0-9]{0,4}", raw_page):
            abort(400)
        entries = catalog(app, db)
        results = search_entries(entries, query, kind)
        pages = max(1, (len(results) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = int(raw_page)
        if page > pages:
            abort(404)
        counts = {k: sum(e.kind == k for e in entries.values()) for k in KINDS}
        return render_template(
            "library_workspace.html", view="search", query=query, kind=kind, kinds=KINDS,
            entries=results[(page-1)*PAGE_SIZE:page*PAGE_SIZE], total=len(results),
            pages=pages, page=page, counts=counts,
        )

    @app.get("/cabinet/library")
    def my_library():
        if not g.user:
            return redirect(url_for("login"))
        selected = _single(request.args, "state")
        kind = _single(request.args, "kind")
        if selected not in {"", "saved", "done"} or (kind and kind not in KINDS):
            abort(400)
        rows = _saved_rows(db, g.user["id"])
        entries = catalog(app, db) if rows else {}
        items = []
        for row in rows:
            entry = entries.get(row["item"])
            if selected and row["state"] != selected:
                continue
            if kind and row["item"].split(":", 1)[0] != kind:
                continue
            items.append((row, entry))
        return render_template(
            "library_workspace.html", view="shelf", items=items, kinds=KINDS,
            selected=selected, kind=kind, total=len(rows),
            done=sum(row["state"] == "done" for row in rows),
            limit=LIMIT, enabled=feature_enabled(db, "public_library"),
        )

    @app.post("/cabinet/library/item")
    def library_item():
        if not g.user:
            abort(403)
        key = _single(request.form, "item")
        action = _single(request.form, "action")
        destination = _single(request.form, "destination", "shelf")
        locale = _single(request.form, "lang", "ru")
        if (action not in {"save", "done", "reopen", "remove"} or
                destination not in {"shelf", "source"} or len(key) > 112 or
                ":" not in key or key.split(":", 1)[0] not in KINDS or
                (key.startswith("study:") and locale not in {"ru", "uk", "en"})):
            abort(400)
        uid = g.user["id"]
        # One transaction for quota and owner-scoped write, preventing races.
        # The public catalog is resolved before taking the write lock.
        entry = None
        if action != "remove" or destination == "source":
            entry = catalog(app, db).get(key)
        if action != "remove" and entry is None:
            abort(404)
        connection = db()
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            old = connection.execute(
                "SELECT state FROM num_library_save WHERE user_id=? AND item=?", (uid, key)
            ).fetchone()
            if action == "remove":
                connection.execute("DELETE FROM num_library_save WHERE user_id=? AND item=?", (uid, key))
            elif action == "reopen" and old is None:
                abort(404)
            else:
                state = "done" if action == "done" else "saved"
                if action == "save" and old:
                    state = old["state"]  # repeated save never resets a completed item
                if old is None:
                    count = connection.execute(
                        "SELECT COUNT(*) FROM num_library_save WHERE user_id=?", (uid,)
                    ).fetchone()[0]
                    if count >= LIMIT:
                        abort(409, "Личная библиотека заполнена. Удали ненужные материалы.")
                stamp = datetime.now(UTC).isoformat(timespec="seconds")
                connection.execute(
                    "INSERT INTO num_library_save(user_id,item,state,created_at,updated_at) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(user_id,item) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at",
                    (uid, key, state, stamp, stamp),
                )
        # Never redirect to a user-supplied URL.
        target = entry.url if destination == "source" and entry else url_for("my_library")
        # The localized study detail is the only extra redirect suffix allowed.
        if entry and entry.kind == "study" and destination == "source":
            if locale in {"uk", "en"}:
                target += "?lang=" + locale
        return redirect(target, code=303)
