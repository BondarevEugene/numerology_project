"""Private, opt-in week of small actions; points measure participation only."""

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .i18n import current_locale
from .progress import AccountProfile
from .start_week_catalog import TASKS, WORDS

PATH = "/start/week"
VECTORS = ("mind", "body", "soul")
SOURCES = ("reviewed", "ai", "fallback")
WEEK_DAYS = 7
DAILY_POINTS = 1
MINIMUM_TASK_MINUTES = 5
ZONE_NAME = re.compile(r"(?:[A-Za-z0-9_+-]+/)+[A-Za-z0-9_+-]+|UTC")
SCHEMA = """
CREATE TABLE IF NOT EXISTS genos_week (
    id INTEGER PRIMARY KEY,
    profile TEXT NOT NULL,
    starts TEXT NOT NULL,
    ends TEXT NOT NULL,
    zone TEXT NOT NULL,
    priority TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    paused INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'reviewed',
    UNIQUE(profile, starts)
);
CREATE TABLE IF NOT EXISTS genos_week_task (
    week INTEGER NOT NULL REFERENCES genos_week(id),
    day TEXT NOT NULL,
    vector TEXT NOT NULL,
    task TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open',
    swapped INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(week, day, vector)
);
"""


def _today(zone):
    return datetime.now(ZoneInfo(zone)).date()


@contextmanager
def _db(store, *, write=False):
    db = sqlite3.connect(store.path)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        if write:
            db.execute("BEGIN IMMEDIATE")
        with db:
            yield db
    finally:
        db.close()


def _week(db, owner):
    return db.execute(
        "SELECT * FROM genos_week WHERE profile=? ORDER BY id DESC LIMIT 1", (owner.key,),
    ).fetchone()


def _single(form, key, default=""):
    values = form.get(key, [])
    return values[0] if len(values) == 1 else default


def _language():
    lang = current_locale()
    return lang if lang in ("ru", "uk", "en") else "ru"


def _l10n(labels, lang=None):
    return labels[("ru", "uk", "en").index(lang or _language())]


def _label(key):
    return escape(_l10n(WORDS[key]))


def _task_id(vector, index):
    return f"{vector}-{index + 1}"


def _catalog(vectors, lang):
    return [
        {"id": _task_id(vector, index), "vector": vector, "minutes": MINIMUM_TASK_MINUTES,
         "text": _l10n(labels, lang)}
        for vector in vectors
        for index, labels in enumerate(TASKS[vector])
    ]


def _reviewed(vectors, start):
    return [
        {vector: _task_id(vector, (start.toordinal() + day) % len(TASKS[vector])) for vector in vectors}
        for day in range(WEEK_DAYS)
    ]


def _validate(rows, vectors):
    if not isinstance(rows, list) or len(rows) != WEEK_DAYS:
        return False
    seen = {vector: set() for vector in vectors}
    allowed = {vector: {_task_id(vector, i) for i in range(len(TASKS[vector]))} for vector in vectors}
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(vectors):
            return False
        for vector, candidate in row.items():
            if not isinstance(candidate, str) or candidate not in allowed[vector] or candidate in seen[vector]:
                return False
            seen[vector].add(candidate)
    return True


def _start(store, owner, form, selector):
    priorities = (*VECTORS, "balanced")
    priority = _single(form, "priority", "balanced")
    vectors = tuple(vector for vector in VECTORS if vector in form.get("vectors", ()))
    minutes = _single(form, "minutes")
    zone = _single(form, "zone").strip()
    if (not vectors or priority not in priorities or (priority != "balanced" and priority not in vectors)
            or minutes not in ("5", "10", "15") or len(zone) > 100
            or not ZONE_NAME.fullmatch(zone) or zone.startswith(("posix/", "right/"))):
        raise ValueError("invalid plan options")
    try:
        start = _today(zone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("invalid time zone") from exc
    wants_ai = _single(form, "ai") == "yes" and selector is not None
    # Reserve the week with its usable fallback before any model call. Parallel
    # submissions cannot create a duplicate plan or redo an external request.
    with _db(store, write=True) as db:
        week = _week(db, owner)
        if week is not None:
            if _today(week["zone"]).isoformat() <= week["ends"]:
                return
            if start.isoformat() <= week["ends"]:
                return  # Local date changed with zone, but may not overlap a previous plan.
        end = start + timedelta(days=WEEK_DAYS - 1)
        plan_id = db.execute(
            "INSERT INTO genos_week(profile,starts,ends,zone,priority,minutes,source) VALUES(?,?,?,?,?,?,?)",
            (owner.key, start.isoformat(), end.isoformat(), zone, priority, int(minutes),
             "fallback" if wants_ai else "reviewed"),
        ).lastrowid
        db.executemany(
            "INSERT INTO genos_week_task(week,day,vector,task) VALUES(?,?,?,?)",
            ((plan_id, (start + timedelta(days=index)).isoformat(), vector, task)
             for index, row in enumerate(_reviewed(vectors, start)) for vector, task in row.items()),
        )
    if not wants_ai:
        return
    lang = _language()
    try:
        rows = selector({"language": lang, "priority": priority, "minutes": int(minutes),
                         "catalog": _catalog(vectors, lang)})
        if not _validate(rows, vectors):
            return
    except Exception:  # Provider failure must not lose the saved plan.
        return
    with _db(store, write=True) as db:
        if db.execute(
            "SELECT 1 FROM genos_week_task WHERE week=? AND (state!='open' OR swapped=1) LIMIT 1", (plan_id,),
        ).fetchone():
            return  # Don't overwrite anyone's edits while the provider is responding.
        db.executemany(
            "UPDATE genos_week_task SET task=? WHERE week=? AND day=? AND vector=?",
            ((task, plan_id, (start + timedelta(days=index)).isoformat(), vector)
             for index, row in enumerate(rows) for vector, task in row.items()),
        )
        db.execute("UPDATE genos_week SET source='ai' WHERE id=?", (plan_id,))


def _swap(db, row):
    if row["state"] != "open" or row["swapped"]:
        return
    vector = row["vector"]
    used = {item[0] for item in db.execute(
        "SELECT task FROM genos_week_task WHERE week=? AND vector=?", (row["week"], vector),
    )}
    alternate = next((_task_id(vector, i) for i in range(len(TASKS[vector])) if _task_id(vector, i) not in used), None)
    if alternate:
        db.execute(
            "UPDATE genos_week_task SET task=?,swapped=1 WHERE week=? AND day=? AND vector=?",
            (alternate, row["week"], row["day"], vector),
        )


def submit(store, owner, form, *, selector=None):
    """Save one authenticated operation. The calling app handles auth, CSRF and redirects."""
    if not isinstance(owner, AccountProfile):
        raise PermissionError("account required")
    action = _single(form, "action")
    if action == "start":
        return _start(store, owner, form, selector)
    if action not in ("complete", "skip", "swap", "undo", "pause", "resume"):
        return
    with _db(store, write=True) as db:
        week = _week(db, owner)
        if week is None:
            return
        today = _today(week["zone"]).isoformat()
        if not week["starts"] <= today <= week["ends"]:
            return
        if action in ("pause", "resume"):
            db.execute("UPDATE genos_week SET paused=? WHERE id=?", (int(action == "pause"), week["id"]))
            return
        day, vector = _single(form, "date"), _single(form, "vector")
        if day != today or vector not in VECTORS or week["paused"]:
            return
        row = db.execute(
            "SELECT * FROM genos_week_task WHERE week=? AND day=? AND vector=?", (week["id"], day, vector),
        ).fetchone()
        if row is None or (_single(form, "task") and _single(form, "task") != row["task"]):
            return
        if action == "swap":
            return _swap(db, row)
        state = {"complete": "done", "skip": "skipped", "undo": "open"}[action]
        prior = "open" if action != "undo" else row["state"]
        if prior == state or row["state"] != prior:
            return
        db.execute(
            "UPDATE genos_week_task SET state=? WHERE week=? AND day=? AND vector=?",
            (state, week["id"], day, vector),
        )


def _hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value)}">'


def _form(action, csrf, label, **args):
    fields = _hidden("csrf", csrf) + _hidden("action", action)
    fields += "".join(_hidden(key, value) for key, value in args.items())
    return f'<form method="post" action="{PATH}">{fields}<button type="submit">{label}</button></form>'


def _setup(ai_available, csrf, week, focus):
    default_zone = week["zone"] if week else "UTC"
    default_minutes = week["minutes"] if week else 5
    detect_zone = 0 if week else 1
    picks = "".join(
        f'<option value="{key}"{" selected" if key == focus else ""}>{_label(key)}</option>'
        for key in ("balanced", *VECTORS)
    )
    vectors = "".join(
        f'<label><input type="checkbox" name="vectors" value="{vector}"{" checked" if focus in ("balanced", vector) else ""}> {_label(vector)}</label>'
        for vector in VECTORS
    )
    budgets = "".join(
        f'<option value="{limit}"{" selected" if limit == default_minutes else ""}>{limit}</option>'
        for limit in (5, 10, 15)
    )
    ai = (
        f'<label><input type="checkbox" name="ai" value="yes"> {_label("ai")}</label><p>{_label("privacy")}</p>'
        if ai_available else ""
    )
    return (
        f'<form class="start-week-setup" method="post" action="{PATH}">'
        + _hidden("csrf", csrf) + _hidden("action", "start")
        + f'<label>{_label("priority")} <select name="priority">{picks}</select></label>'
        + f'<fieldset><legend>{_label("vectors")}</legend>{vectors}</fieldset>'
        + f'<label>{_label("budget")} <select name="minutes">{budgets}</select></label>'
        + f'<label>{_label("zone")} <input name="zone" type="text" value="{escape(default_zone)}" maxlength="100"'
          f' autocapitalize="off" data-start-zone="{detect_zone}" required></label>'
        + f'{ai}<button type="submit">{_label("start")}</button></form>'
        + '<script src="/assets/genos-week.js" defer></script>'
    )


def _activity(row, actionable, csrf, minutes):
    vector, task, day = row["vector"], row["task"], row["day"]
    index = int(task.split("-")[-1]) - 1
    state = row["state"]
    controls = ""
    if actionable:
        actions = ("undo",) if state != "open" else ("complete", "skip") + (() if row["swapped"] else ("swap",))
        controls = "".join(
            _form(action, csrf, _label(action), date=day, vector=vector, task=task) for action in actions
        )
    reflection = f'<p class="start-week-reflection">{_label("reflect_" + vector)}</p>' if minutes >= 10 else ""
    next_step = f'<small>{_label("next_step")}</small>' if minutes >= 15 else ""
    badge = f'<span class="start-week-state">{_label(state)}</span>' if state != "open" else ""
    return (
        f'<article class="start-week-task start-week-{vector}" data-state="{state}">'
        f'<h3>{_label(vector)} {badge}</h3><p>{escape(_l10n(TASKS[vector][index]))}</p>'
        f'{reflection}{next_step}<div class="start-week-actions">{controls}</div></article>'
    )


def render(store, owner, query="", *, ai_available=False, csrf=""):
    """Render an account-only fragment; a GET never calls an external selector."""
    if not isinstance(owner, AccountProfile):
        raise PermissionError("account required")
    with _db(store) as db:
        week = _week(db, owner)
        counts = dict(db.execute(
            "SELECT t.vector,COUNT(*) FROM genos_week_task t JOIN genos_week w ON t.week=w.id "
            "WHERE w.profile=? AND t.state='done' GROUP BY t.vector", (owner.key,),
        ))
        rows = db.execute(
            "SELECT * FROM genos_week_task WHERE week=? ORDER BY day,vector", (week["id"],),
        ).fetchall() if week else ()
        previous = db.execute(
            "SELECT w.starts,w.ends,t.vector,t.day,t.task,t.state "
            "FROM genos_week_task t JOIN genos_week w ON w.id=t.week "
            "WHERE w.profile=? AND w.id IN (SELECT id FROM genos_week WHERE profile=? "
            "ORDER BY id DESC LIMIT 4 OFFSET 1) AND t.state='done' "
            "ORDER BY w.starts DESC,t.day,t.vector", (owner.key, owner.key),
        ).fetchall()
    archive = {}
    for row in previous:
        archive.setdefault((row["starts"], row["ends"]), []).append(row)
    closed_week = bool(week and _today(week["zone"]).isoformat() > week["ends"])
    if closed_week:
        completed = [row for row in rows if row["state"] == "done"]
        if completed:
            archive = {(week["starts"], week["ends"]): completed, **archive}
    records = "".join(
        f'<details><summary>{first} → {last} · {len(items)}</summary><ul>'
        + "".join(
            f'<li><time datetime="{row["day"]}">{row["day"]}</time> · {_label(row["vector"])}: '
            f'{escape(_l10n(TASKS[row["vector"]][int(row["task"].split("-")[-1]) - 1]))}</li>'
            for row in items
        ) + "</ul></details>" for (first, last), items in archive.items()
    )
    history = f'<section class="start-week-days"><h2>{_label("past")}</h2>{records}</section>' if records else ""
    totals = "".join(
        f'<li data-vector="{vector}">{_label(vector)} <strong>{counts.get(vector, 0) * DAILY_POINTS} XP</strong></li>'
        for vector in VECTORS
    )
    header = (
        f'<section class="start-week"><a href="/start">{_label("back")}</a><h1>{_label("title")}</h1>'
        f'<p>{_label("intro")}</p><aside class="start-week-points"><h2>{_label("xp")}</h2><ul>{totals}</ul>'
        f'<p>{_label("xp_note")}</p></aside>'
    )
    status = f'<p role="alert">{_label("invalid")}</p>' if query == "error=1" else ""
    today = _today(week["zone"]).isoformat() if week else ""
    if not week or closed_week:
        ended = f'<p>{_label("closed")}</p>' if week else ""
        active_focus = next(
            (vector for vector in VECTORS if f"focus={vector}" in query[:1024].split("&")), "balanced"
        )
        return header + status + ended + _setup(ai_available, csrf, week, active_focus) + history + "</section>"
    priority = week["priority"]
    focus = f'<p>{_label("priority")} <strong>{_label(priority)}</strong></p>'
    paused = week["paused"]
    pause = _form("resume" if paused else "pause", csrf, _label("resume" if paused else "pause"))
    note = f'<p>{_label("paused")}</p>' if paused else ""
    source = f'<p>{_label("source_" + week["source"])}</p>'
    dates = sorted({row["day"] for row in rows})
    order = sorted(VECTORS, key=lambda vector: vector != priority)
    by_day = {day: {row["vector"]: row for row in rows if row["day"] == day} for day in dates}
    display_days = []
    for day in sorted(dates, key=lambda day: (day != today, day)):
        active_day = day == today
        cards = "".join(
            _activity(by_day[day][vector], active_day and not paused, csrf, week["minutes"])
            for vector in order if vector in by_day[day]
        )
        date = f'<time datetime="{day}">{day}</time>'
        heading = (f'{_label("today")} · ' if active_day else "") + date
        if active_day:
            display_days.append(f'<section class="start-week-today"><h2>{heading}</h2>{cards}</section>')
        else:
            display_days.append(f'<details><summary>{heading}</summary>{cards}</details>')
    return (
        header + status + f'<p>{escape(week["zone"])} · {week["starts"]} → {week["ends"]}</p>'
        + focus + note + source + pause + '<div class="start-week-days">' + "".join(display_days) + "</div>"
        + history + "</section>"
    )
