"""Private GEN-OS measurements; independent of coaching, achievements and skill progress."""

import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from html import escape
from pathlib import Path
from urllib.parse import parse_qs

from .i18n import current_locale
from .progress import AccountProfile

PATH = "/start/baseline"
_PAGE_SIZE = 20
_MESSAGES = json.loads(Path(__file__).with_name("start_baseline_messages.json").read_text(encoding="utf-8"))
_SOURCES = {
    "oecd": "https://www.oecd.org/en/publications/oecd-guidelines-on-measuring-subjective-well-being-2025-update_9203632a-en/full-report/core-and-extended-survey-modules_37f842ef.html",
    "swls": "https://eddiener.com/satisfaction-with-life-scale-swls/",
    "onet": "https://www.mynextmove.org/explore/ip",
}
_GROUPS = {
    "life": ("satisfaction",),
    "body": ("sleep_minutes", "energy", "movement", "weight", "route_minutes", "effort"),
    "swls": ("swls_score", "test_language"),
    "iq": ("iq_score", "test_name", "test_language"),
}
_RANGES = {
    "satisfaction": (0, 10),
    "weight": (1, 700),
    "sleep_minutes": (0, 1_440),
    "energy": (0, 10),
    "movement": (0, 10_080),
    "route_minutes": (1, 240),
    "effort": (0, 10),
    "swls_score": (5, 35),
    "iq_score": (1, 250),
}


def _t(key):
    return escape(_MESSAGES[key].get(current_locale(), _MESSAGES[key]["ru"]))


def _source(key):
    return f'<a href="{_SOURCES[key]}" rel="noreferrer">{_t(key + "_source")}</a>'


@contextmanager
def _db(store, owner):
    if not isinstance(owner, AccountProfile) or not owner.key:
        raise ValueError("authenticated profile required")
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS start_baseline_entry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile TEXT NOT NULL,
                measured_on TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('life','body','swls','iq')),
                fields TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS start_baseline_profile_date
            ON start_baseline_entry(profile, measured_on DESC, id DESC)
        """)
        yield db


def _one(form, key):
    values = form.get(key, [])
    if not isinstance(values, list) or len(values) > 1 or any(not isinstance(v, str) for v in values):
        raise ValueError("invalid field")
    return values[0].strip() if values else ""


def _today():
    return datetime.now(UTC).date()


def _measurement_date(raw):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
        raise ValueError("invalid date")
    measured_on = date.fromisoformat(raw)
    # The form records a civil date without a timezone. Allow the next UTC day
    # for users east of UTC; do not accept dates further in the future.
    if not date(1900, 1, 1) <= measured_on <= _today() + timedelta(days=1):
        raise ValueError("invalid date")
    return measured_on.isoformat()


def _field_value(key, value):
    if key in ("test_name", "test_language"):
        if not value.isprintable() or len(value) > (100 if key == "test_name" else 32):
            raise ValueError("invalid test metadata")
        return value
    pattern = r"[0-9]{1,3}(?:[.,][0-9]{1,2})?" if key == "weight" else r"[0-9]{1,5}"
    if not re.fullmatch(pattern, value):
        raise ValueError("invalid amount")
    number = Decimal(value.replace(",", "."))
    lower, upper = _RANGES[key]
    if not lower <= number <= upper:
        raise ValueError("amount out of range")
    return format(number.normalize(), "f")


def submit(store, owner, form):
    """Apply an owner-scoped append/delete; caller owns authentication and CSRF."""
    action = _one(form, "action")
    if action == "delete":
        entry = _one(form, "entry")
        if not re.fullmatch(r"[1-9][0-9]{0,17}", entry):
            raise ValueError("invalid entry")
        with _db(store, owner) as db:
            db.execute("DELETE FROM start_baseline_entry WHERE profile=? AND id=?", (owner.key, int(entry)))
        return

    group = _one(form, "group")
    if action != "save" or group not in _GROUPS:
        raise ValueError("invalid action")
    measured_on = _measurement_date(_one(form, "measured_on"))
    values = {}
    for field in _GROUPS[group]:
        raw = _one(form, field)
        if raw:
            values[field] = _field_value(field, raw)
    if not values or (group != "body" and set(values) != set(_GROUPS[group])):
        raise ValueError("missing measurement fields")
    if ("route_minutes" in values) != ("effort" in values):
        raise ValueError("route requires duration and effort")
    with _db(store, owner) as db:
        db.execute(
            "INSERT INTO start_baseline_entry(profile, measured_on, kind, fields) VALUES (?,?,?,?)",
            (owner.key, measured_on, group, json.dumps(values, ensure_ascii=False)),
        )


def _input(key, *, required):
    flag = " required" if required else ""
    if key not in _RANGES:
        control = f'<input name="{key}" type="text" maxlength="{100 if key == "test_name" else 32}"{flag}>'
    elif key == "weight":
        control = f'<input name="{key}" type="text" inputmode="decimal" maxlength="6"{flag}>'
    else:
        low, high = _RANGES[key]
        control = f'<input name="{key}" type="number" min="{low}" max="{high}" step="1"{flag}>'
    return f'<label>{_t(key)}{control}</label>'


def _form(group, hidden):
    maximum = (_today() + timedelta(days=1)).isoformat()
    fields = "".join(_input(key, required=group != "body") for key in _GROUPS[group])
    return (
        f'<form class="start-form account-form" method="post" action="{PATH}">{hidden}'
        f'<input type="hidden" name="action" value="save"><input type="hidden" name="group" value="{group}">'
        f'<label>{_t("date")}<input type="date" name="measured_on" min="1900-01-01" max="{maximum}" '
        f'value="{_today().isoformat()}" required></label>{fields}'
        f'<button type="submit">{_t("save")}</button></form>'
    )


def _entry(row, hidden):
    number, measured_on, group, raw = row
    fields = json.loads(raw)
    values = "".join(
        f'<div><dt>{_t(field)}</dt><dd>{escape(fields[field])}</dd></div>'
        for field in _GROUPS[group] if field in fields
    )
    day = escape(measured_on)
    return (
        f'<li class="start-entry"><strong>{_t(group)}</strong> • <time datetime="{day}">{day}</time>'
        f'<dl>{values}</dl><form method="post" action="{PATH}">{hidden}'
        f'<input type="hidden" name="action" value="delete"><input type="hidden" name="entry" value="{number}">'
        f'<button type="submit">{_t("delete")}</button></form></li>'
    )


def _page(query, total):
    try:
        raw = parse_qs(query[:512], max_num_fields=10).get("page", ["1"])[0]
    except ValueError:
        raw = "1"
    requested = int(raw) if re.fullmatch(r"[1-9][0-9]{0,8}", raw) else 1
    pages = max(1, (total + _PAGE_SIZE - 1) // _PAGE_SIZE)
    return min(requested, pages), pages


def _comparison(db, owner):
    items = []
    # Route efforts lack a comparable route ID. IQ/SWLS are external instruments.
    # Only contrast repeated self-reports with the same meaning and units.
    for group, metric in (("life", "satisfaction"), ("body", "weight"), ("body", "movement")):
        rows = db.execute(
            """SELECT measured_on, json_extract(fields, ?) FROM start_baseline_entry
               WHERE profile=? AND kind=? AND json_extract(fields, ?) IS NOT NULL
               ORDER BY measured_on DESC, id DESC LIMIT 1""",
            ("$." + metric, owner.key, group, "$." + metric),
        )
        latest = rows.fetchone()
        if latest is None:
            continue
        previous = db.execute(
            """SELECT measured_on, json_extract(fields, ?) FROM start_baseline_entry
               WHERE profile=? AND kind=? AND measured_on<? AND json_extract(fields, ?) IS NOT NULL
               ORDER BY measured_on DESC, id DESC LIMIT 1""",
            ("$." + metric, owner.key, group, latest[0], "$." + metric),
        ).fetchone()
        if previous is None:
            continue
        pair = " · ".join(
            f'<time datetime="{escape(day)}">{escape(day)}</time>: <strong>{escape(value)}</strong>'
            for day, value in (previous, latest)
        )
        items.append(f'<li>{_t(metric)}<br>{pair}</li>')
    if not items:
        return ""
    return (
        f'<section class="panel start-panel"><h2>{_t("comparison")}</h2>'
        f'<p>{_t("comparison_hint")}</p><ul>{"".join(items)}</ul></section>'
    )


_TIMELINE_FIELDS = ("sleep_minutes", "energy", "movement", "satisfaction")


def _timeline(db, owner):
    # Each saved field stays independent: a newer partial entry won't erase
    # a different observation from the same date. Draw no line across gaps.
    observations = {}
    for metric in _TIMELINE_FIELDS:
        group = "life" if metric == "satisfaction" else "body"
        key = "$." + metric
        rows = db.execute(
            """SELECT measured_on, value FROM (
                   SELECT measured_on, json_extract(fields, ?) AS value,
                          row_number() OVER (PARTITION BY measured_on ORDER BY id DESC) AS rank
                   FROM start_baseline_entry
                   WHERE profile=? AND kind=? AND json_extract(fields, ?) IS NOT NULL
               ) WHERE rank=1 ORDER BY measured_on DESC LIMIT 14""",
            (key, owner.key, group, key),
        )
        for day, value in rows:
            observations.setdefault(day, {})[metric] = value
    if not observations:
        content = f'<p>{_t("timeline_empty")}</p>'
    else:
        columns = "".join(f'<th scope="col">{_t(metric)}</th>' for metric in _TIMELINE_FIELDS)
        body = []
        for day in sorted(observations, reverse=True)[:14]:
            values = observations[day]
            cells = "".join(
                f'<td><span aria-label="{_t("timeline_missing")}">—</span></td>'
                if metric not in values else f'<td>{escape(values[metric])}</td>'
                for metric in _TIMELINE_FIELDS
            )
            body.append(f'<tr><th scope="row"><time datetime="{escape(day)}">{escape(day)}</time></th>{cells}</tr>')
        content = (
            '<div class="metrics-table-wrap" tabindex="0" role="region" aria-labelledby="metrics-timeline-title">'
            f'<table><thead><tr><th scope="col">{_t("timeline_date")}</th>{columns}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>'
        )
    return (
        '<section class="panel start-panel metrics-timeline">'
        f'<h2 id="metrics-timeline-title">{_t("timeline")}</h2><p>{_t("timeline_hint")}</p>{content}</section>'
    )


def render(store, owner, query="", *, csrf=""):
    """Render the authenticated private dashboard fragment."""
    hidden = f'<input type="hidden" name="csrf" value="{escape(csrf)}">'
    with _db(store, owner) as db:
        total = db.execute("SELECT COUNT(*) FROM start_baseline_entry WHERE profile=?", (owner.key,)).fetchone()[0]
        page, pages = _page(query, total)
        rows = db.execute(
            """SELECT id, measured_on, kind, fields FROM start_baseline_entry
               WHERE profile=? ORDER BY measured_on DESC, id DESC LIMIT ? OFFSET ?""",
            (owner.key, _PAGE_SIZE, (page - 1) * _PAGE_SIZE),
        ).fetchall()
        comparison = _comparison(db, owner)
        timeline = _timeline(db, owner)
    panels = []
    for group, source in (("life", "oecd"), ("body", None), ("swls", "swls"), ("iq", None)):
        foot = _source(source) if source else ""
        panels.append(
            f'<section class="panel start-panel"><h2>{_t(group)}</h2>'
            f'<p>{_t(group + "_hint")}</p>{foot}{_form(group, hidden)}</section>'
        )
    history = f'<ul class="start-history">{"".join(_entry(row, hidden) for row in rows)}</ul>' if rows else f'<p>{_t("empty")}</p>'
    previous_page = f'<a href="{PATH}?page={page - 1}">{_t("newer")}</a>' if page > 1 else ""
    next_page = f'<a href="{PATH}?page={page + 1}">{_t("older")}</a>' if page < pages else ""
    pagination = f'<nav class="start-pagination">{previous_page} {page}/{pages} {next_page}</nav>' if pages > 1 else ""
    return (
        '<div class="start-baseline">'
        f'<section class="panel start-panel"><h1>{_t("title")}</h1><p>{_t("intro")}</p></section>'
        f'{timeline}<div class="start-grid">{"".join(panels)}</div>'
        f'<section class="panel start-panel"><h2>{_t("interests")}</h2><p>{_t("interests_hint")}</p>{_source("onet")}</section>'
        f'{comparison}<section class="panel start-panel"><h2>{_t("history")}</h2>{history}{pagination}</section></div>'
    )
