"""Opt-in movement plans. No health inference, external requests or AI."""
from contextlib import closing, contextmanager
from datetime import datetime, date, timedelta
from html import escape
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from .i18n import current_locale
from .progress import AccountProfile

PATH = "/start/body"
STYLE = Path(__file__).with_name("body_plan.css").read_text(encoding="utf-8")
TEXT = json.loads(Path(__file__).with_name("body_plan_copy.json").read_text(encoding="utf-8"))
RULE_VERSION = "movement-1"
WHO = "https://www.who.int/initiatives/behealthy/physical-activity"
CDC = "https://www.cdc.gov/physical-activity-basics/measuring/index.html"
NHS = "https://www.nhs.uk/live-well/exercise/strength-exercises/"
ZONES = (
    "Europe/Kyiv", "Europe/London", "Europe/Berlin", "America/New_York",
    "America/Chicago", "America/Denver", "America/Los_Angeles", "Asia/Dubai", "UTC",
)
# Order selects the initial suggestion; swaps stay inside the same goal.
EXERCISES = {
    "habit": ("walk", "indoor"),
    "endurance": ("walk", "indoor"),
    "strength": ("chair", "wall"),
}
EQUIPMENT = {"chair": "chair", "wall": "wall"}
SHIFTS = {"walk": "outdoors", "indoor": "indoors", "chair": "indoors", "wall": "indoors"}


def _t(key):
    return escape(TEXT[key].get(current_locale(), TEXT[key]["en"]))


def _today(zone):
    return datetime.now(ZoneInfo(zone)).date()


def _one(form, field, options):
    values = form.get(field, [])
    if len(values) != 1 or values[0] not in options:
        raise ValueError(f"invalid {field}")
    return values[0]


@contextmanager
def _db(store, owner):
    if not isinstance(owner, AccountProfile) or not owner.key:
        raise ValueError("authenticated profile required")
    with closing(sqlite3.connect(store.path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS body_plan_week (
            id INTEGER PRIMARY KEY, profile TEXT NOT NULL, started TEXT NOT NULL,
            zone TEXT NOT NULL, goal TEXT NOT NULL, minutes INTEGER NOT NULL,
            schedule TEXT NOT NULL, options TEXT NOT NULL, rule TEXT NOT NULL,
            finished TEXT, decision TEXT
        )""")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS body_plan_open
                     ON body_plan_week(profile) WHERE finished IS NULL""")
        db.execute("""CREATE INDEX IF NOT EXISTS body_plan_history
                     ON body_plan_week(profile, id DESC)""")
        yield db


def _open_week(db, owner):
    return db.execute(
        "SELECT * FROM body_plan_week WHERE profile=? AND finished IS NULL", (owner.key,),
    ).fetchone()


def _input_plan(form):
    goal = _one(form, "goal", EXERCISES)
    zone = _one(form, "zone", ZONES)
    routine = _one(form, "routine", ("new", "familiar"))
    days = int(_one(form, "days", ("2", "3")))
    time = int(_one(form, "time", ("5", "10", "15")))
    space = _one(form, "space", ("indoors", "outdoors", "both"))
    equipment = form.get("equipment", [])
    if len(equipment) != len(set(equipment)) or any(item not in {"wall", "chair"} for item in equipment):
        raise ValueError("invalid equipment")
    choices = [
        key for key in EXERCISES[goal]
        if (space == "both" or space == SHIFTS[key])
        and (key not in EQUIPMENT or EQUIPMENT[key] in equipment)
    ]
    if not choices:
        raise ValueError("no applicable movement")
    # Time windows, not physiological targets. Start short for people new to the routine.
    ceiling = 5 if routine == "new" or goal == "strength" else (10 if goal == "habit" else 15)
    minutes = min(time, ceiling)
    return goal, zone, days, minutes, choices


def _create(db, owner, start, zone, goal, minutes, offsets, choices, first):
    schedule = {str(offset): {"exercise": first} for offset in offsets}
    db.execute(
        """INSERT INTO body_plan_week(profile, started, zone, goal, minutes, schedule, options, rule)
           VALUES (?,?,?,?,?,?,?,?)""",
        (owner.key, start.isoformat(), zone, goal, minutes, json.dumps(schedule), json.dumps(choices), RULE_VERSION),
    )


def _counts(schedule):
    return (
        sum(slot.get("state") == "done" for slot in schedule.values()),
        sum(slot.get("state") == "skip" for slot in schedule.values()),
        sum(slot.get("actual", 0) for slot in schedule.values() if slot.get("state") == "done"),
    )


def submit(store, owner, form):
    action = _one(form, "action", ("start", "swap", "done", "skip", "clear", "review", "pause"))
    with _db(store, owner) as db:
        db.execute("BEGIN IMMEDIATE")
        week = _open_week(db, owner)
        if action == "start":
            if week:
                raise ValueError("week already active")
            _one(form, "eligible", ("yes",))
            goal, zone, days, minutes, choices = _input_plan(form)
            _create(db, owner, _today(zone), zone, goal, minutes, (0, 3) if days == 2 else (0, 2, 4),
                    choices, choices[0])
            return
        if not week:
            raise ValueError("no active week")
        _one(form, "week", (str(week["id"]),))
        now = _today(week["zone"])
        offset = (now - date.fromisoformat(week["started"])).days
        schedule = json.loads(week["schedule"])
        choices = json.loads(week["options"])
        if action in {"pause", "review"}:
            if action == "review":
                if offset < 7:
                    raise ValueError("week not finished")
                decision = _one(form, "decision", ("keep", "ease", "change"))
                _one(form, "eligible", ("yes",))
                if decision == "ease" and week["minutes"] <= 3 and len(schedule) <= 2:
                    raise ValueError("already at starter floor; pause instead")
                if decision == "change" and len(choices) < 2:
                    raise ValueError("no alternative")
            else:
                decision = "paused"
            db.execute(
                "UPDATE body_plan_week SET finished=?, decision=? WHERE profile=? AND id=?",
                (now.isoformat(), decision, owner.key, week["id"]),
            )
            if action == "review":
                first = next(iter(schedule.values()))["exercise"]
                if decision == "change":
                    first = next(value for value in choices if value != first)
                minutes = week["minutes"]
                offsets = tuple(schedule)
                if decision == "ease":
                    minutes = max(3, minutes - 2)
                    if len(offsets) == 3:
                        offsets = offsets[::2]
                _create(db, owner, now, week["zone"], week["goal"], minutes, offsets, choices, first)
            return
        day = _one(form, "day", schedule)
        slot = schedule[day]
        if action == "swap":
            if int(day) < offset or slot.get("state"):
                raise ValueError("only upcoming unlogged movement can be swapped")
            slot["exercise"] = _one(form, "exercise", [key for key in choices if key != slot["exercise"]])
        else:
            if int(day) > offset:
                raise ValueError("future check-in")
            slot.pop("actual", None)
            if action == "clear":
                slot.pop("state", None)
            else:
                slot["state"] = action
                if action == "done":
                    slot["actual"] = int(_one(form, "actual", {str(i) for i in range(1, 181)}))
        db.execute("UPDATE body_plan_week SET schedule=? WHERE profile=? AND id=?",
                   (json.dumps(schedule), owner.key, week["id"]))


def _opt(values):
    return "".join(f'<option value="{value}">{_t(label)}</option>' for value, label in values)


def _eligibility():
    return f'<label class="body-consent"><input type="checkbox" name="eligible" value="yes" required> {_t("eligible")}</label>'


def _setup(hidden):
    zones = "".join(f'<option value="{zone}">{zone}</option>' for zone in ZONES)
    def select(key, values):
        return f'<label>{_t(key)}<select name="{key}">{_opt(values)}</select></label>'

    return (
        f'<section class="panel body-card"><h2>{_t("setup")}</h2><p>{_t("limits")}</p>'
        f'<form action="{PATH}" method="post" class="account-form body-form">{hidden}'
        '<input type="hidden" name="action" value="start"><div class="body-fields">'
        + select("goal", [(g, g) for g in EXERCISES])
        + select("routine", [("new", "new"), ("familiar", "familiar")])
        + select("days", [("2", "two"), ("3", "three")])
        + select("time", [(str(i), f"min{i}") for i in (5, 10, 15)])
        + select("space", [(s, s) for s in ("both", "indoors", "outdoors")])
        + f'<label>{_t("zone")}<select name="zone">{zones}</select></label></div>'
        f'<fieldset class="body-equipment"><legend>{_t("equipment")}</legend>'
        f'<label><input type="checkbox" name="equipment" value="chair"> {_t("chair_ok")}</label>'
        f'<label><input type="checkbox" name="equipment" value="wall"> {_t("wall_ok")}</label></fieldset>'
        f'{_eligibility()}<button type="submit">{_t("start")}</button></form></section>'
    )


def _date(day):
    return f'<time datetime="{day.isoformat()}">{day.strftime("%d.%m.%Y")}</time>'


def _form(hidden, week, day=None):
    day_field = f'<input type="hidden" name="day" value="{day}">' if day is not None else ""
    return (f'<form class="body-action" method="post" action="{PATH}">{hidden}{day_field}'
            f'<input type="hidden" name="week" value="{week["id"]}">')


def _sessions(week, hidden, now, schedule):
    started = date.fromisoformat(week["started"])
    cards = []
    choices = json.loads(week["options"])
    for i in range(7):
        when = started + timedelta(days=i)
        day = str(i)
        slot = schedule.get(day)
        today = f' <span class="body-chip">{_t("today")}</span>' if when == now else ""
        head = f'<header>{_date(when)}{today}</header>'
        if slot is None:
            cards.append(f'<li class="body-rest">{head}<span>{_t("rest")}</span></li>')
            continue
        exercise = slot["exercise"]
        state = slot.get("state", "planned" if when >= now else "unlogged")
        actions = []
        if when >= now and "state" not in slot and len(choices) > 1:
            options = _opt([(e, e) for e in choices if e != exercise])
            actions.append(
                _form(hidden, week, day) + f'<label>{_t("alternative")}<select name="exercise">{options}</select></label>'
                f'<button name="action" value="swap">{_t("swap")}</button></form>'
            )
        if when <= now:
            actual = f' value="{slot["actual"]}"' if "actual" in slot else ""
            actions.append(
                _form(hidden, week, day)
                + f'<label>{_t("actual")}<input name="actual" type="number" min="1" max="180"{actual} required></label>'
                f'<button name="action" value="done">{_t("done_action")}</button></form>'
                + _form(hidden, week, day) + f'<button name="action" value="skip">{_t("skip")}</button>'
                + (f'<button name="action" value="clear">{_t("clear")}</button>' if "state" in slot else "")
                + '</form>'
            )
        actual = f' · {slot["actual"]} {_t("minutes")}' if "actual" in slot else ""
        details = f'<p>{_t(exercise + "_how")} {_t("pace") if exercise in ("walk", "indoor") else _t("strength_cue")}</p>'
        collapsible = ('<details' + (' open' if when == now else '') + f'><summary>{_t("details")}</summary>'
                       + details + "".join(actions) + '</details>')
        cards.append(
            f'<li class="body-session body-{state}" data-state="{state}">{head}'
            f'<h3>{_t(exercise)}</h3><p>{week["minutes"]} {_t("window")} · {_t("skipped" if state == "skip" else state)}{actual}</p>{collapsible}</li>'
        )
    return f'<ol class="body-days">{"".join(cards)}</ol>'


def _week(week, hidden):
    schedule = json.loads(week["schedule"])
    now = _today(week["zone"])
    start = date.fromisoformat(week["started"])
    done, skipped, minutes = _counts(schedule)
    result = (f'<progress class="body-meter" value="{done}" max="{len(schedule)}" aria-label="{_t("completed")}"></progress>'
              f'<div class="body-stats"><div><strong>{done}/{len(schedule)}</strong>{_t("completed")}</div>'
              f'<div><strong>{minutes}</strong>{_t("logged_minutes")}</div>'
              f'<div><strong>{skipped}</strong>{_t("skips")}</div></div>')
    review = ""
    if now >= start + timedelta(days=7):
        decisions = ["keep"]
        candidates = json.loads(week["options"])
        if week["minutes"] > 3 or len(schedule) > 2:
            decisions.append("ease")
        if len(candidates) > 1:
            decisions.append("change")
        hints = "".join(f'<li><strong>{_t(d)}</strong> · {_t(d + "_hint")}</li>' for d in decisions)
        review = (
            f'<h2>{_t("review")}</h2><p>{_t("review_hint")}</p><ul>{hints}</ul>' + _form(hidden, week)
            + f'<input type="hidden" name="action" value="review"><label>{_t("next")}'
            f'<select name="decision">{_opt([(v, v) for v in decisions])}</select></label>'
            f'{_eligibility()}<button>{_t("next")}</button></form>'
        )
    return (
        f'<section class="panel body-card"><h2>{_t("your_week")} · {_t(week["goal"])}</h2>'
        f'<p>{_date(start)} – {_date(start + timedelta(days=6))} · {escape(week["zone"])}</p>{result}'
        f'<details><summary>{_t("why")}</summary><p>{_t("rationale")}</p>'
        f'<p>{_t(week["goal"] + "_why")}</p><small>{escape(week["rule"])}</small></details>'
        f'{_sessions(week, hidden, now, schedule)}<div class="body-review">{review}'
        f'{_form(hidden, week)}<button name="action" value="pause">{_t("pause")}</button></form></div></section>'
    )


def render(store, owner, query="", *, csrf=""):
    hidden = f'<input type="hidden" name="csrf" value="{escape(csrf)}">'
    with _db(store, owner) as db:
        week = _open_week(db, owner)
        history = db.execute(
            "SELECT * FROM body_plan_week WHERE profile=? AND finished IS NOT NULL ORDER BY id DESC LIMIT 8",
            (owner.key,),
        ).fetchall()
    rows = []
    for old in history:
        schedule = json.loads(old["schedule"])
        done, skipped, minutes = _counts(schedule)
        started = date.fromisoformat(old["started"])
        slots = []
        for day, slot in schedule.items():
            state = {"done": "done", "skip": "skipped"}.get(slot.get("state"), "unlogged")
            actual = f' · {slot["actual"]} {_t("minutes")}' if "actual" in slot else ""
            slots.append(f'<li>{_date(started + timedelta(days=int(day)))} · {_t(slot["exercise"])} · '
                         f'{_t(state)}{actual}</li>')
        rows.append(
            f'<li><details><summary>{_date(started)} · {_t(old["goal"])}'
            f' <strong>{done}/{len(schedule)}</strong> · {minutes} {_t("minutes")} · {_t(old["decision"])}'
            f'</summary><ul>{"".join(slots)}</ul></details></li>'
        )
    archive = f'<section class="panel body-card"><h2>{_t("history")}</h2><ul>{"".join(rows)}</ul></section>' if rows else ""
    return (
        '<div class="body-workspace"><header class="body-hero"><p class="eyebrow">GEN–OS / BODY</p>'
        f'<h1>{_t("title")}</h1><p>{_t("intro")}</p><a href="/start/baseline">{_t("metrics")} →</a></header>'
        + (_week(week, hidden) if week else _setup(hidden)) + archive
        + f'<aside class="panel body-card body-sources"><h2>{_t("sources")}</h2><p>{_t("scope")}</p>'
        f'<a href="{WHO}">{_t("who")}</a> <a href="{CDC}">{_t("cdc")}</a> <a href="{NHS}">{_t("nhs")}</a></aside></div>'
    )
