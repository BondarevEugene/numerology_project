"""Read-only synthesis of independent personal records, plus optional portrait selection."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import abort, g, redirect, request, url_for
from numerology_bot.engine import digit_root
from personality_lab import DOMAINS, chart, today, wheel
from scientific_profile import INTERESTS, TRAITS, VALUES

SCHEMA = """
CREATE TABLE IF NOT EXISTS personality_map_selection (
    user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
    reading_id INTEGER NOT NULL REFERENCES numerology_reading(id) ON DELETE CASCADE
);
"""
TITLES = (
    "Лидер / Первопроходец",
    "Дипломат / Миротворец",
    "Творец / Организатор",
    "Системщик / Император",
    "Учитель / Традиционалист",
    "Партнер / Эстет",
    "Движенец / Колесничий",
    "Справедливый / Эксперт",
    "Мудрец / Исследователь",
)


def local_day(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(ZoneInfo("Europe/Kyiv")).date().isoformat()


def build_map(conn, uid, now):
    """Never read raw questionnaire answers or private situation text."""
    profiles = conn.execute(
        "SELECT completed,locale,version,scores FROM profile_ipip "
        "WHERE user_id=? ORDER BY id DESC LIMIT 20",
        (uid,),
    ).fetchall()
    traits = []
    profile = profiles[0] if profiles else None
    if profile:
        scores = json.loads(profile["scores"])
        previous = next(
            (
                r
                for r in profiles[1:]
                if (r["locale"], r["version"])
                == (profile["locale"], profile["version"])
            ),
            None,
        )
        prior_scores = json.loads(previous["scores"]) if previous else None
        for i, (label, description, _) in enumerate(TRAITS):
            traits.append(
                {
                    "label": label,
                    "description": description,
                    "score": scores[i],
                    "x": (scores[i] - 10) * 4,
                    "delta": scores[i] - prior_scores[i] if previous else None,
                }
            )
    pref = conn.execute(
        "SELECT interests,values_json,updated FROM profile_preferences WHERE user_id=?",
        (uid,),
    ).fetchone()
    preferences = {
        "interests": [
            INTERESTS[v] for v in json.loads(pref["interests"]) if v in INTERESTS
        ]
        if pref
        else [],
        "values": [VALUES[v] for v in json.loads(pref["values_json"]) if v in VALUES]
        if pref
        else [],
        "date": local_day(pref["updated"]) if pref else None,
    }
    dates = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT day FROM personality_checkin WHERE user_id=? AND day<=? "
            "ORDER BY day DESC LIMIT 2",
            (uid, now.isoformat()),
        )
    ]
    latest = {}
    prior = {}
    if dates:
        for row in conn.execute(
            "SELECT day,domain,value FROM personality_checkin WHERE user_id=? AND day IN (?,?)",
            (uid, dates[0], dates[-1]),
        ):
            if row["day"] == dates[0]:
                latest[row["domain"]] = row["value"]
            elif len(dates) == 2:
                prior[row["domain"]] = row["value"]
    axes, rings, full = wheel(latest)
    prior_axes, _, prior_full = wheel(prior)
    start = now - timedelta(days=29)
    history = conn.execute(
        "SELECT day,domain,value FROM personality_checkin WHERE user_id=? AND day BETWEEN ? AND ? "
        "ORDER BY day",
        (uid, start.isoformat(), now.isoformat()),
    ).fetchall()
    domains = []
    for domain in DOMAINS:
        series = [row for row in history if row["domain"] == domain.key]
        domains.append(
            {
                "domain": domain,
                "value": latest.get(domain.key),
                "prior": prior.get(domain.key),
                "delta": latest[domain.key] - prior[domain.key]
                if domain.key in latest and domain.key in prior
                else None,
                "points": chart(series, start, now, 180, 70),
                "count": len(series),
            }
        )
    exp = dict.fromkeys(("planned", "tried", "skipped"), 0)
    for row in conn.execute(
        "SELECT status,COUNT(*) AS total FROM personality_experiment WHERE user_id=? "
        "GROUP BY status",
        (uid,),
    ):
        exp[row["status"]] = row["total"]
    reflection = dict.fromkeys(
        ("draft", "queued", "processing", "ready", "failed", "closed"), 0
    )
    for row in conn.execute(
        "SELECT status,COUNT(*) AS total FROM reflection_entry WHERE user_id=? GROUP BY status",
        (uid,),
    ):
        reflection[row["status"]] = row["total"]
    selection = conn.execute(
        "SELECT r.id,r.birth FROM personality_map_selection s JOIN numerology_reading r "
        "ON r.id=s.reading_id AND r.user_id=s.user_id WHERE s.user_id=?",
        (uid,),
    ).fetchone()
    symbol = None
    if selection:
        birth = date.fromisoformat(selection["birth"])
        day = digit_root(birth.day)
        full_date = digit_root(birth.day + birth.month + birth.year)
        symbol = {
            "id": selection["id"],
            "day": day,
            "day_title": TITLES[day - 1],
            "full": full_date,
            "full_title": TITLES[full_date - 1],
        }
    active_goals = conn.execute(
        "SELECT COUNT(*) FROM change_goal WHERE user_id=? AND status='active'", (uid,)
    ).fetchone()[0]
    agenda = conn.execute(
        "SELECT COUNT(*) AS planned,MIN(e.planned_day) AS next_day FROM personality_experiment e "
        "JOIN change_goal_experiment l ON l.experiment_id=e.id JOIN change_goal c ON c.id=l.goal_id "
        "WHERE c.user_id=? AND e.user_id=? AND c.status='active' AND e.status='planned'",
        (uid, uid),
    ).fetchone()
    return {
        "active_goals": active_goals,
        "planned_actions": agenda["planned"],
        "next_action_day": agenda["next_day"],
        "traits": traits,
        "profile_date": local_day(profile["completed"]) if profile else None,
        "profile_locale": profile["locale"] if profile else None,
        "preferences": preferences,
        "dates": dates,
        "axes": axes,
        "rings": rings,
        "full": full,
        "prior_axes": prior_axes,
        "prior_full": prior_full,
        "domains": domains,
        "observation_days": len({r["day"] for r in history}),
        "measurement_count": len(history),
        "experiments": exp,
        "reflection": reflection,
        "symbol": symbol,
    }


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.post("/cabinet/personality-map/portrait")
    def personality_map_portrait():
        if not g.user:
            return redirect(url_for("login"))
        uid = g.user["id"]
        action = request.form.get("action")
        if action == "clear":
            with db():
                db().execute(
                    "DELETE FROM personality_map_selection WHERE user_id=?", (uid,)
                )
        elif action == "select":
            readings = request.form.getlist("reading")
            reading_id = request.form.get("reading", type=int)
            if (
                len(readings) != 1
                or not reading_id
                or request.form.get("confirm") != "1"
            ):
                abort(400)
            with db():
                # One statement checks ownership and avoids attaching a foreign reading.
                result = db().execute(
                    "INSERT INTO personality_map_selection(user_id,reading_id) "
                    "SELECT user_id,id FROM numerology_reading WHERE user_id=? AND id=? "
                    "ON CONFLICT(user_id) DO UPDATE SET reading_id=excluded.reading_id",
                    (uid, reading_id),
                )
                if result.rowcount != 1:
                    abort(404)
        else:
            abort(400)
        return redirect(url_for("cabinet", _anchor="pm-symbol"), code=303)


def current_map(conn, uid):
    return build_map(conn, uid, today())
