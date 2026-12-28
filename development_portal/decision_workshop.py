"""Private, user-authored decision worksheets. No scoring, AI, or outside requests."""
from __future__ import annotations

import json
import secrets
from datetime import UTC, date, datetime, timedelta

from decision_lenses import decision_lenses
from flask import abort, g, redirect, render_template, request, url_for
from personality_lab import safe_note, today
from reflection_point import SAFETY, SOURCES
from situation_cases import BY_CASE, CASES
from situation_library import TOPICS

SCHEMA = """
CREATE TABLE IF NOT EXISTS decision_worksheet (
    entry_id INTEGER PRIMARY KEY REFERENCES reflection_entry(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    case_id TEXT NOT NULL DEFAULT '',
    facts TEXT NOT NULL DEFAULT '', assumptions TEXT NOT NULL DEFAULT '',
    values_text TEXT NOT NULL DEFAULT '', unknowns TEXT NOT NULL DEFAULT '',
    options TEXT NOT NULL DEFAULT '[]',
    chosen INTEGER, reason TEXT NOT NULL DEFAULT '',
    next_step TEXT NOT NULL DEFAULT '', review_day TEXT,
    outcome TEXT NOT NULL DEFAULT '', lesson TEXT NOT NULL DEFAULT '',
    reviewed_at TEXT, version INTEGER NOT NULL DEFAULT 1,
    updated TEXT NOT NULL,
    CHECK(chosen IS NULL OR chosen BETWEEN 0 AND 2),
    CHECK(version >= 1)
);
CREATE INDEX IF NOT EXISTS decision_worksheet_owner ON decision_worksheet(user_id);
CREATE TABLE IF NOT EXISTS decision_revision (
    entry_id INTEGER NOT NULL REFERENCES decision_worksheet(entry_id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    archived TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    PRIMARY KEY(entry_id,revision)
);
"""
STATES = {
    "new": "Не начато", "exploring": "Осмысление", "comparing": "Сравнение",
    "chosen": "Выбор сделан", "reviewed": "Результат осмыслен",
}
# These criteria are questions, not measurements of a person's worth.
CRITERIA = (
    ("facts", "Что известно точно?", "Что можно проверить, наблюдать или подтвердить?"),
    ("assumptions", "Что я предполагаю?", "Что я могу неверно интерпретировать?"),
    ("values_text", "Что действительно важно?", "Какие две ценности или потребности могут конфликтовать?"),
    ("unknowns", "Чего пока не знаю?", "Что нужно уточнить, прежде чем решать?"),
)
OPTION_FIELDS = (
    ("title", "Вариант", 100), ("benefit", "Что может дать", 400),
    ("cost", "Какая цена или риск", 400), ("evidence", "Что нужно узнать / проверить", 400),
    ("boundary", "Как остановиться или изменить решение", 400),
)


def phase(row):
    if row is None or row["version"] == 0:
        return "new"
    if row["reviewed_at"]:
        return "reviewed"
    if row["chosen"] is not None:
        return "chosen"
    if len(json.loads(row["options"])) >= 2:
        return "comparing"
    return "exploring"


def overview(conn, uid):
    rows = conn.execute(
        "SELECT r.id,r.title,r.status,w.version,w.options,w.chosen,w.review_day,w.reviewed_at "
        "FROM reflection_entry r LEFT JOIN decision_worksheet w ON w.entry_id=r.id AND w.user_id=r.user_id "
        "WHERE r.user_id=? ORDER BY r.updated DESC,r.id DESC",
        (uid,),
    ).fetchall()
    items = []
    now = today().isoformat()
    for row in rows:
        state = phase(row) if row["version"] is not None else "new"
        item = dict(row)
        item["phase"] = state
        item["due"] = bool(state == "chosen" and row["review_day"] and row["review_day"] <= now)
        items.append(item)
    return items


MILESTONES = (
    ("noted", "Ситуации", "Зафиксировать вопрос", "I"),
    ("examined", "Осмыслены", "Отделить факты от предположений", "II"),
    ("compared", "Сравнены", "Найти два собственных варианта", "III"),
    ("selected", "Выбраны", "Зафиксировать собственное решение", "IV"),
    ("reviewed", "Осмыслен итог", "Записать реальный опыт", "V"),
)


def milestone_summary(conn, uid):
    """Counts of actual completed actions; never a trait assessment or score."""
    row = conn.execute(
        "SELECT COUNT(r.id),"
        "COALESCE(SUM((w.facts<>'' AND w.assumptions<>'') OR EXISTS("
        "SELECT 1 FROM decision_revision h WHERE h.entry_id=r.id AND h.user_id=r.user_id "
        "AND json_extract(h.snapshot,'$.facts')<>'' AND json_extract(h.snapshot,'$.assumptions')<>'')),0),"
        "COALESCE(SUM(json_array_length(w.options)>=2 OR EXISTS("
        "SELECT 1 FROM decision_revision h WHERE h.entry_id=r.id AND h.user_id=r.user_id "
        "AND json_array_length(json_extract(h.snapshot,'$.options'))>=2)),0),"
        "COALESCE(SUM(w.chosen IS NOT NULL OR EXISTS("
        "SELECT 1 FROM decision_revision h WHERE h.entry_id=r.id AND h.user_id=r.user_id)),0),"
        "COALESCE(SUM(w.reviewed_at IS NOT NULL OR EXISTS("
        "SELECT 1 FROM decision_revision h WHERE h.entry_id=r.id AND h.user_id=r.user_id "
        "AND json_extract(h.snapshot,'$.reviewed_at') IS NOT NULL)),0) "
        "FROM reflection_entry r LEFT JOIN decision_worksheet w ON w.entry_id=r.id AND w.user_id=r.user_id "
        "WHERE r.user_id=?", (uid,),
    ).fetchone()
    return [{"key":key,"label":label,"hint":hint,"symbol":symbol,"count":row[i]}
            for i,(key,label,hint,symbol) in enumerate(MILESTONES)]


def sheet_milestones(row, options, history):
    flags = (
        True,
        bool(row and row["facts"] and row["assumptions"] or any(
            h["snapshot"].get("facts") and h["snapshot"].get("assumptions") for h in history)),
        len(options) >= 2 or any(len(h["snapshot"].get("options", [])) >= 2 for h in history),
        bool(row and row["chosen"] is not None or history),
        bool(row and row["reviewed_at"] or any(h["snapshot"].get("reviewed_at") for h in history)),
    )
    return [{"key":key,"label":label,"hint":hint,"symbol":symbol,"done":flags[i]}
            for i,(key,label,hint,symbol) in enumerate(MILESTONES)]


def due_summary(conn, uid):
    return conn.execute(
        "SELECT COUNT(*),COALESCE(SUM(chosen IS NOT NULL AND reviewed_at IS NULL "
        "AND review_day<=?),0) FROM decision_worksheet WHERE user_id=?",
        (today().isoformat(),uid),
    ).fetchone()


def options_from(form):
    options = []
    for i in range(3):
        fields = {key: safe_note(form.get(f"option_{i}_{key}", ""), limit)
                  for key, _label, limit in OPTION_FIELDS}
        if not any(fields.values()):
            continue
        if not fields["title"] or any(o["title"].casefold() == fields["title"].casefold() for o in options):
            raise ValueError("missing or duplicate title")
        options.append(fields)
    return options


def review_date(value, now):
    if not value:
        return None
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value or not now <= parsed <= now + timedelta(days=90):
        raise ValueError("review date")
    return value


def get_worksheet(conn, uid, entry_id):
    return conn.execute(
        "SELECT * FROM decision_worksheet WHERE entry_id=? AND user_id=?",
        (entry_id, uid),
    ).fetchone()


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.get("/cabinet/decisions")
    def decision_workshop():
        if not g.user:
            return redirect(url_for("login"))
        items = overview(db(), g.user["id"])
        return render_template("decision_workshop.html", items=items, states=STATES,
                               counts={state: sum(i["phase"] == state for i in items) for state in STATES},
                               due=sum(i["due"] for i in items), safety=SAFETY, entry=None,
                               milestones=milestone_summary(db(), g.user["id"]))

    @app.route("/cabinet/decisions/<int:entry_id>", methods=["GET", "POST"])
    def decision_sheet(entry_id):
        if not g.user:
            return redirect(url_for("login"))
        conn, uid, now = db(), g.user["id"], today()
        entry = conn.execute("SELECT id,title,situation,question,status FROM reflection_entry WHERE id=? AND user_id=?",
                             (entry_id, uid)).fetchone()
        if entry is None:
            abort(404)
        if request.method == "POST":
            if request.form.get("consent") != "1":
                abort(400)
            try:
                version = int(request.form.get("version", ""))
                action = request.form.get("action")
                stamp = datetime.now(UTC).isoformat()
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    # Repeat owner check after acquiring the write lock.
                    if not conn.execute("SELECT 1 FROM reflection_entry WHERE id=? AND user_id=?",
                                        (entry_id, uid)).fetchone():
                        abort(404)
                    row = get_worksheet(conn, uid, entry_id)
                    if version != (row["version"] if row else 0):
                        abort(409)
                    if action == "save":
                        case_id = request.form.get("case_id", "")
                        if case_id and case_id not in BY_CASE:
                            raise ValueError("case")
                        fields = [safe_note(request.form.get(key, ""), 1000) for key, _, _ in CRITERIA]
                        options = options_from(request.form)
                        encoded = json.dumps(options, ensure_ascii=False)
                        # Save reflection draft only. A recorded choice is immutable
                        # until the user explicitly reopens it.
                        if row and row["chosen"] is not None:
                            abort(409)
                        if row:
                            conn.execute(
                                "UPDATE decision_worksheet SET case_id=?,facts=?,assumptions=?,values_text=?,"
                                "unknowns=?,options=?,version=version+1,updated=? WHERE entry_id=? AND user_id=?",
                                (case_id, *fields, encoded, stamp, entry_id, uid))
                        else:
                            conn.execute(
                                "INSERT INTO decision_worksheet(entry_id,user_id,case_id,facts,assumptions,"
                                "values_text,unknowns,options,version,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                (entry_id, uid, case_id, *fields, encoded, secrets.randbelow(2**42)+1, stamp))
                    elif action == "choose" and row and row["chosen"] is None:
                        options = json.loads(row["options"])
                        chosen = int(request.form.get("chosen", ""))
                        if len(options) < 2 or not 0 <= chosen < len(options):
                            raise ValueError("choice")
                        reason = safe_note(request.form.get("reason", ""), 1000, required=True)
                        step = safe_note(request.form.get("next_step", ""), 500)
                        day = review_date(request.form.get("review_day", ""), now)
                        conn.execute("UPDATE decision_worksheet SET chosen=?,reason=?,next_step=?,review_day=?,"
                                     "version=version+1,updated=? WHERE entry_id=? AND user_id=?",
                                     (chosen, reason, step, day, stamp, entry_id, uid))
                    elif action == "review" and row and row["chosen"] is not None:
                        outcome = safe_note(request.form.get("outcome", ""), 1000, required=True)
                        lesson = safe_note(request.form.get("lesson", ""), 1000)
                        conn.execute("UPDATE decision_worksheet SET outcome=?,lesson=?,reviewed_at=?,"
                                     "version=version+1,updated=? WHERE entry_id=? AND user_id=?",
                                     (outcome, lesson, stamp, stamp, entry_id, uid))
                    elif action == "reopen" and row and row["chosen"] is not None:
                        # Record the previous choice before reopening. Preserve
                        # the user's actual history, not only the latest decision.
                        count = conn.execute(
                            "SELECT COUNT(*) FROM decision_revision WHERE entry_id=? AND user_id=?",
                            (entry_id,uid)).fetchone()[0]
                        if count >= 20:
                            abort(409)
                        snapshot = {key: row[key] for key in (
                            "case_id", "facts", "assumptions", "values_text", "unknowns",
                            "chosen", "reason", "next_step", "review_day", "outcome", "lesson", "reviewed_at",
                        )}
                        snapshot["options"] = json.loads(row["options"])
                        conn.execute(
                            "INSERT INTO decision_revision VALUES(?,?,?,?,?)",
                            (entry_id,uid,count+1,stamp,json.dumps(snapshot, ensure_ascii=False)))
                        conn.execute("UPDATE decision_worksheet SET chosen=NULL,reason='',next_step='',"
                                     "review_day=NULL,outcome='',lesson='',reviewed_at=NULL,"
                                     "version=version+1,updated=? WHERE entry_id=? AND user_id=?",
                                     (stamp, entry_id, uid))
                    elif action == "delete" and row:
                        conn.execute("DELETE FROM decision_worksheet WHERE entry_id=? AND user_id=?", (entry_id, uid))
                    else:
                        abort(409)
            except (ValueError, TypeError, OverflowError):
                abort(400)
            return redirect(url_for("decision_sheet", entry_id=entry_id), code=303)

        row = get_worksheet(conn, uid, entry_id)
        selected_id = request.args.get("case", row["case_id"] if row else "")
        if selected_id and selected_id not in BY_CASE:
            abort(404)
        selected = BY_CASE.get(selected_id)
        options = json.loads(row["options"]) if row else []
        history = [{"archived": r["archived"], "revision": r["revision"], "snapshot": json.loads(r["snapshot"])}
                   for r in conn.execute(
                       "SELECT revision,archived,snapshot FROM decision_revision "
                       "WHERE entry_id=? AND user_id=? ORDER BY revision DESC", (entry_id,uid))]
        groups = [(topic[2], [c for c in CASES if c.topic == topic[0]]) for topic in TOPICS]
        return render_template("decision_workshop.html", entry=entry, row=row, options=options,
                               phase=phase(row), states=STATES, groups=groups, case=selected, history=history,
                               lenses=decision_lenses(selected) if selected else None,
                               source=SOURCES[selected.source] if selected else None,
                               criteria=CRITERIA, option_fields=OPTION_FIELDS, now=now,
                               milestones=sheet_milestones(row, options, history),
                               max_day=now+timedelta(days=90), safety=SAFETY)
