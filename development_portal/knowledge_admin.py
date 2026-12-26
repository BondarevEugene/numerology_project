"""Editorial drafts and explicit publication; the legacy Neon source remains read-only."""
from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from flask import abort, g, redirect, render_template, request, url_for
from numerology_bot.knowledge_store import (
    MATRIX_KEYS,
    TABLE,
    _valid_rows,
    open_knowledge,
)
from numerology_bot.personality_v2 import KEYS

SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge_draft (
 number INTEGER PRIMARY KEY CHECK(number BETWEEN 1 AND 9),
 content TEXT NOT NULL CHECK(json_valid(content)),
 source_hash TEXT NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1,
 updated TEXT NOT NULL,
 actor INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge_publication (
 id INTEGER PRIMARY KEY,
 number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 9),
 before_content TEXT NOT NULL CHECK(json_valid(before_content)),
 after_content TEXT NOT NULL CHECK(json_valid(after_content)),
 published_at TEXT NOT NULL,
 actor INTEGER NOT NULL
);
"""


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_dump(value).encode()).hexdigest()


def _read(conn, number):
    return json.loads(conn.execute(
        f"SELECT content FROM {TABLE} WHERE number=? AND locale='ru' AND revision=1",
        (number,),
    ).fetchone()[0])


def _draft(conn, number):
    return conn.execute("SELECT * FROM knowledge_draft WHERE number=?", (number,)).fetchone()


def _now():
    return datetime.now(UTC).isoformat()


def _form_content(form, original):
    result = json.loads(_dump(original))
    for key, length in (("depth", 8), ("practice", 8), ("cases", 3)):
        result[key] = [form.get(f"{key}_{index}", "").strip() for index in range(length)]
    result["matrix"] = {key: form.get("matrix_" + key, "").strip() for key in MATRIX_KEYS}
    return result


def register(app, db):
    from numerology_admin import can_edit_knowledge

    path = app.config["KNOWLEDGE_CATALOG"].path
    open_knowledge(path)
    with closing(sqlite3.connect(path, timeout=5)) as conn, conn:
        conn.executescript(SCHEMA)

    @app.route("/admin/knowledge", methods=["GET", "POST"])
    def admin_knowledge():
        if not can_edit_knowledge(db):
            abort(403)
        number = request.args.get("number", 1, type=int)
        if number not in range(1, 10):
            abort(404)
        rows, upstream = asyncio.run(app.config["KNOWLEDGE_CATALOG"].get())
        with closing(sqlite3.connect(path, timeout=5)) as conn:
            conn.row_factory = sqlite3.Row
            if request.method == "POST":
                action = request.form.get("action", "")
                revision = request.form.get("revision", type=int)
                conn.execute("BEGIN IMMEDIATE")
                current = _read(conn, number)
                draft = _draft(conn, number)
                if revision != (draft["revision"] if draft else 0) or request.form.get("source_hash") != _digest(current):
                    abort(409)
                if action == "save":
                    candidate = _form_content(request.form, current)
                    try:
                        _valid_rows({**rows, number: candidate})
                    except (ValueError, KeyError, TypeError):
                        abort(400, "Проверь заполнение и ограничения длины.")
                    conn.execute(
                        """INSERT INTO knowledge_draft VALUES (?,?,?,?,?,?)
                        ON CONFLICT(number) DO UPDATE SET content=excluded.content,
                        source_hash=excluded.source_hash,revision=excluded.revision,
                        updated=excluded.updated,actor=excluded.actor""",
                        (number, _dump(candidate), _digest(current), revision + 1, _now(), g.user["id"]),
                    )
                elif action == "publish":
                    if upstream == "neon" or not draft or request.form.get("confirm") != "1":
                        abort(409)
                    if draft["source_hash"] != _digest(current):
                        abort(409)
                    candidate = json.loads(draft["content"])
                    _valid_rows({**rows, number: candidate})
                    conn.execute(f"UPDATE {TABLE} SET content=? WHERE number=? AND locale='ru' AND revision=1",
                                 (_dump(candidate), number))
                    conn.execute("INSERT INTO knowledge_publication(number,before_content,after_content,published_at,actor) VALUES(?,?,?,?,?)",
                                 (number, _dump(current), _dump(candidate), _now(), g.user["id"]))
                    conn.execute("DELETE FROM knowledge_draft WHERE number=?", (number,))
                elif action == "restore":
                    ident = request.form.get("publication", type=int)
                    version = conn.execute(
                        "SELECT before_content FROM knowledge_publication WHERE id=? AND number=?",
                        (ident, number),
                    ).fetchone()
                    if not version or request.form.get("confirm") != "1":
                        abort(400)
                    conn.execute(
                        """INSERT INTO knowledge_draft VALUES (?,?,?,?,?,?)
                        ON CONFLICT(number) DO UPDATE SET content=excluded.content,
                        source_hash=excluded.source_hash,revision=excluded.revision,updated=excluded.updated,actor=excluded.actor""",
                        (number, version[0], _digest(current), revision + 1, _now(), g.user["id"]),
                    )
                else:
                    abort(400)
                conn.commit()
                return redirect(url_for("admin_knowledge", number=number), code=303)
            current = _read(conn, number)
            draft = _draft(conn, number)
            content = json.loads(draft["content"]) if draft else current
            history = conn.execute(
                "SELECT id, published_at, actor FROM knowledge_publication WHERE number=? ORDER BY id DESC LIMIT 30",
                (number,),
            ).fetchall()
        return render_template(
            "knowledge_admin.html", number=number, content=content, current=current, draft=draft,
            sections=KEYS, matrix_keys=MATRIX_KEYS, history=history, upstream=upstream, source_hash=_digest(current),
        )
