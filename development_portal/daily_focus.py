"""Owner-only daily reflection; no prediction, provider call or background job."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta

from flask import abort, g, redirect, render_template, request, url_for
from personality_lab import BY_KEY, DOMAINS, safe_note, today

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_focus_entry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    domain TEXT NOT NULL CHECK(domain IN ('clarity','rest','relationships','work',
        'resources','learning','organization','meaning')),
    basis TEXT NOT NULL CHECK(basis IN ('manual','lab')),
    rating_day TEXT, rating_value INTEGER,
    symbol INTEGER CHECK(symbol IS NULL OR (typeof(symbol)='integer' AND symbol BETWEEN 1 AND 9)),
    question TEXT NOT NULL CHECK(length(question) BETWEEN 1 AND 180),
    step TEXT NOT NULL CHECK(length(step) BETWEEN 1 AND 300),
    status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','tried','skipped')),
    useful INTEGER CHECK(useful IS NULL OR useful IN (0,1)),
    CHECK((basis='manual' AND rating_day IS NULL AND rating_value IS NULL) OR
          (basis='lab' AND rating_day IS NOT NULL AND typeof(rating_value)='integer'
              AND rating_value BETWEEN 0 AND 10)),
    CHECK(status='tried' OR useful IS NULL),
    UNIQUE(user_id, day)
);
CREATE INDEX IF NOT EXISTS daily_focus_owner_day ON daily_focus_entry(user_id,day);
"""
MAX_ENTRIES = 366
HISTORY_PAGE = 30
STATUSES = {"planned": "Без отметки", "tried": "Попробовано", "skipped": "Пропущено"}
QUESTIONS = {
    "clarity": "Что мне важно понять, прежде чем принять решение?",
    "rest": "Какой небольшой перерыв я могу позволить себе сегодня?",
    "relationships": "Что в общении я хочу услышать или уточнить?",
    "work": "Какой небольшой результат сегодня был бы для меня полезен?",
    "resources": "Что я хочу понять о своих ресурсах, прежде чем решать?",
    "learning": "Какую одну идею могу проверить на практике?",
    "organization": "Какое повторяющееся дело можно сделать чуть проще?",
    "meaning": "Какой маленький поступок отражает важную для меня ценность?",
}
# Original symbolic prompts, independent of the chosen real-life recommendation.
# Not predictions, personality assessments or instructions to make decisions.
SYMBOLS = {
    1: "Начало",
    2: "Взаимодействие",
    3: "Выражение мысли",
    4: "Порядок",
    5: "Перемены",
    6: "Забота",
    7: "Размышление",
    8: "Ответственность",
    9: "Завершение",
}


@dataclass(frozen=True, slots=True)
class LabSelection:
    domain: str
    day: str
    value: int


def lab_selection(connection, owner, now):
    """Only the latest real dated snapshot. Never fill missing dimensions."""
    rows = connection.execute(
        """SELECT day,domain,value FROM personality_checkin
           WHERE user_id=? AND day=(
             SELECT max(day) FROM personality_checkin WHERE user_id=? AND day<=?
           )""",
        (owner, owner, now.isoformat()),
    ).fetchall()
    available = {row["domain"]: row for row in rows}
    if not available:
        return None
    # Stable domain order breaks ties, not an invented priority or diagnosis.
    candidates = [domain.key for domain in DOMAINS if domain.key in available]
    if not candidates:
        return None
    domain = min(candidates, key=lambda key: available[key]["value"])
    row = available[domain]
    return LabSelection(domain, row["day"], row["value"])


def weekly_summary(rows, now):
    """Seven calendar dates, including dates with no record; no imputation."""
    by_day = {row["day"]: row for row in rows}
    weeks = []
    for offset in (0, 7):
        days = []
        for delta in range(offset + 6, offset - 1, -1):
            day = (now - timedelta(days=delta)).isoformat()
            row = by_day.get(day)
            status = row["status"] if row else "empty"
            days.append({"day": day, "status": status, "useful": row["useful"] if row else None})
        counts = {key: sum(item["status"] == key for item in days) for key in STATUSES}
        weeks.append({
            "days": days,
            "saved": 7 - sum(item["status"] == "empty" for item in days),
            **counts,
            "useful": sum(item["status"] == "tried" and item["useful"] == 1 for item in days),
            "not_useful": sum(item["status"] == "tried" and item["useful"] == 0 for item in days),
            "unrated": sum(item["status"] == "tried" and item["useful"] is None for item in days),
        })
    return weeks[0], weeks[1]


def _single(form, field, default=""):
    items = form.getlist(field)
    if len(items) > 1:
        abort(400)
    return items[0] if items else default


def _confirm(form, field):
    if _single(form, field) != "1":
        abort(400)


def _record_id(form):
    raw = _single(form, "entry")
    if not re.fullmatch(r"[1-9][0-9]{0,17}", raw):
        abort(400)
    return int(raw)


def _symbol(raw):
    if not raw:
        return None
    if raw not in {str(n) for n in SYMBOLS}:
        raise ValueError
    return int(raw)


def _feedback(form):
    status = _single(form, "status")
    useful = _single(form, "useful")
    if status not in STATUSES or useful not in {"", "0", "1"}:
        raise ValueError
    if status != "tried" and useful:
        raise ValueError
    return status, int(useful) if useful else None


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/cabinet/focus", methods=["GET", "POST"])
    def daily_focus():
        if not g.user:
            return redirect(url_for("login"))
        uid, now = g.user["id"], today()
        day = now.isoformat()
        connection = db()
        error = None
        raw_page = _single(request.args, "page", "1")
        if not re.fullmatch(r"[1-9][0-9]?", raw_page):
            abort(400)
        page = int(raw_page)
        if page > (MAX_ENTRIES + HISTORY_PAGE - 1) // HISTORY_PAGE:
            abort(400)
        if request.method == "POST":
            form = request.form
            action = _single(form, "action")
            if action == "create":
                _confirm(form, "consent")
                basis = _single(form, "basis")
                if basis not in {*BY_KEY, "lab"}:
                    abort(400)
                try:
                    symbol = _symbol(_single(form, "symbol"))
                except ValueError:
                    abort(400)
                with connection:
                    connection.execute("BEGIN IMMEDIATE")
                    count = connection.execute(
                        "SELECT count(*) FROM daily_focus_entry WHERE user_id=?", (uid,),
                    ).fetchone()[0]
                    if count >= MAX_ENTRIES:
                        error = "В архиве 366 записей. Можно удалить ненужную запись и добавить новый фокус."
                    elif connection.execute(
                        "SELECT 1 FROM daily_focus_entry WHERE user_id=? AND day=?", (uid, day),
                    ).fetchone():
                        error = "Фокус на сегодня уже есть. Можно изменить его ниже."
                    else:
                        selection = lab_selection(connection, uid, now) if basis == "lab" else None
                        if basis == "lab" and selection is None:
                            error = "В личной лаборатории пока нет оценок. Выбери сферу самостоятельно."
                        else:
                            domain = selection.domain if selection else basis
                            connection.execute(
                                """INSERT INTO daily_focus_entry(
                                       user_id,day,domain,basis,rating_day,rating_value,symbol,question,step
                                   ) VALUES(?,?,?,?,?,?,?,?,?)""",
                                (uid, day, domain, "lab" if selection else "manual",
                                 selection.day if selection else None,
                                 selection.value if selection else None, symbol,
                                 QUESTIONS[domain], BY_KEY[domain].step),
                            )
                if error is None:
                    return redirect(url_for("daily_focus", _anchor="today"), code=303)
            elif action in {"edit", "feedback", "delete"}:
                record_id = _record_id(form)
                with connection:
                    connection.execute("BEGIN IMMEDIATE")
                    record = connection.execute(
                        "SELECT * FROM daily_focus_entry WHERE user_id=? AND id=?",
                        (uid, record_id),
                    ).fetchone()
                    if record is None:
                        abort(404)
                    if action == "delete":
                        _confirm(form, "confirm")
                        connection.execute(
                            "DELETE FROM daily_focus_entry WHERE user_id=? AND id=?", (uid, record_id),
                        )
                    elif action == "feedback":
                        try:
                            status, useful = _feedback(form)
                        except ValueError:
                            abort(400)
                        connection.execute(
                            "UPDATE daily_focus_entry SET status=?,useful=? WHERE user_id=? AND id=?",
                            (status, useful, uid, record_id),
                        )
                    else:
                        _confirm(form, "confirm")
                        try:
                            question = safe_note(_single(form, "question"), 180, required=True)
                            step = safe_note(_single(form, "step"), 300, required=True)
                            symbol = _symbol(_single(form, "symbol"))
                        except ValueError:
                            abort(400)
                        # Any change to the question or step clears the old outcome;
                        # a symbolic theme edit alone never changes practical feedback.
                        changed = question != record["question"] or step != record["step"]
                        status = "planned" if changed else record["status"]
                        useful = None if changed else record["useful"]
                        connection.execute(
                            """UPDATE daily_focus_entry SET question=?,step=?,symbol=?,status=?,useful=?
                               WHERE user_id=? AND id=?""",
                            (question, step, symbol, status, useful, uid, record_id),
                        )
                return redirect(url_for(
                    "daily_focus", page=page,
                    _anchor="today" if record["day"] == day else "history",
                ), code=303)
            else:
                abort(400)

        rows = connection.execute(
            "SELECT * FROM daily_focus_entry WHERE user_id=? AND day<=? ORDER BY day DESC",
            (uid, day),
        ).fetchall()
        current, previous = weekly_summary(rows, now)
        history = [row for row in rows if row["day"] != day]
        pages = max(1, (len(history) + HISTORY_PAGE - 1) // HISTORY_PAGE)
        page = min(page, pages)
        return render_template(
            "daily_focus.html",
            day=day, entry=next((row for row in rows if row["day"] == day), None),
            history=history[(page-1)*HISTORY_PAGE:page*HISTORY_PAGE], page=page, pages=pages,
            domains=DOMAINS, by_key=BY_KEY, symbols=SYMBOLS, statuses=STATUSES,
            lab=lab_selection(connection, uid, now), current=current, previous=previous,
            error=error, max_entries=MAX_ENTRIES,
        ), 400 if error else 200
