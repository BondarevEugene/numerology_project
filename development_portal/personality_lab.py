"""Private self-observation, separate from all numeric/symbolic methods."""
from __future__ import annotations

import asyncio
import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Response, abort, g, redirect, render_template, request, url_for


@dataclass(frozen=True, slots=True)
class Domain:
    key: str
    label: str
    icon: str
    prompt: str
    step: str
    section: int


DOMAINS = (
    Domain("clarity", "Внутренняя ясность", "◇", "Насколько доволен пониманием своих целей и желаний?",
           "Выбери одно решение, выпиши два варианта и то, чего хочешь от результата.", 0),
    Domain("rest", "Отдых и восстановление", "◔", "Насколько доволен балансом нагрузки и отдыха?",
           "Отметь, какое реально доступное время для отдыха ты хочешь сохранить.", 5),
    Domain("relationships", "Отношения", "◎", "Насколько доволен своими отношениями и общением?",
           "Выбери один разговор, где полезно сначала уточнить ожидания обеих сторон.", 3),
    Domain("work", "Работа и реализация", "▣", "Насколько доволен продвижением в выбранном деле?",
           "Выбери один конкретный результат. Что будет означать, что следующий этап завершён?", 4),
    Domain("resources", "Материальные ресурсы", "▤", "Насколько доволен ясностью и порядком в собственных ресурсах?",
           "Опиши одну цель и какие фактические данные нужны для её проверки. Без денежных сумм на этой странице.", 4),
    Domain("learning", "Обучение", "✦", "Насколько доволен тем, как учишься и применяешь знания?",
           "Вспомни одну изученную идею и найди небольшой практический пример.", 7),
    Domain("organization", "Повседневный порядок", "⌘", "Насколько доволен своим повседневным ритмом?",
           "Выбери одну повторяющуюся задачу и простой способ уменьшить лишние действия.", 6),
    Domain("meaning", "Смысл и ценности", "◈", "Насколько доволен отношением своих поступков к важным принципам?",
           "Назови одну ценность и один недавний поступок, который ей соответствует.", 0),
)
BY_KEY = {domain.key: domain for domain in DOMAINS}
SCHEMA = """
CREATE TABLE IF NOT EXISTS personality_checkin (
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    domain TEXT NOT NULL CHECK(domain IN ('clarity','rest','relationships','work','resources',
                                          'learning','organization','meaning')),
    value INTEGER NOT NULL CHECK(typeof(value)='integer' AND value BETWEEN 0 AND 10),
    updated TEXT NOT NULL,
    PRIMARY KEY(user_id, day, domain)
);
"""
METHODS = (
    ("IPIP · Big Five", "Пять черт личности по ответам, а не по дате.",
     "https://ipip.ori.org/New_IPIP-50-item-scale.htm", "Оригинальный опросник и ключ"),
    ("O*NET · интересы", "Предпочтения в деятельности, не пригодность к профессии.",
     "https://www.onetcenter.org/IP.html", "Официальная методика"),
    ("WHO-5 · благополучие", "Самоотчёт о последних двух неделях. Не диагноз.",
     "https://www.who.int/publications/m/item/WHO-UCN-MSD-MHE-2024.01", "Официальный инструмент"),
)


def today():
    return datetime.now(ZoneInfo("Europe/Kyiv")).date()


def parse_day(raw, now):
    if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        raise ValueError
    day = date.fromisoformat(raw)
    if not now - timedelta(days=365) <= day <= now:
        raise ValueError
    return day


def parse_ratings(form):
    ratings = {}
    for key in BY_KEY:
        values = form.getlist("rating_" + key)
        if len(values) > 1:
            raise ValueError
        if not values or not values[0]:
            continue
        if values[0] not in {str(n) for n in range(11)}:
            raise ValueError
        ratings[key] = int(values[0])
    if not ratings:
        raise ValueError
    return ratings


def chart(rows, start, end, width=620, height=210):
    """Only sampled dates; no interpolation or imputed missing data."""
    span = max(1, (end-start).days)
    points = []
    for row in rows:
        day = date.fromisoformat(row["day"])
        value = row["value"]
        points.append({
            "x": round(37+(width-63)*(day-start).days/span, 1),
            "y": round(15+(height-45)*(10-value)/10, 1),
            "day": row["day"], "value": value,
        })
    return points


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/cabinet/personality-lab", methods=["GET", "POST"])
    def personality_lab():
        if not g.user:
            return redirect(url_for("login"))
        uid, now = g.user["id"], today()
        focus = request.args.get("focus", DOMAINS[0].key)
        if focus not in BY_KEY:
            abort(400)
        period = request.args.get("period", "30")
        if period not in {"30", "90"}:
            abort(400)
        error = None
        reflection = None
        if request.method == "POST":
            action = request.form.get("action")
            if action == "save":
                if request.form.get("consent") != "1":
                    error = "Подтверди, что хочешь сохранить эти личные самооценки."
                else:
                    try:
                        day = parse_day(request.form.get("day"), now)
                        ratings = parse_ratings(request.form)
                    except ValueError:
                        error = "Выбери хотя бы одну оценку от 0 до 10 и корректную дату."
                    else:
                        with db():
                            for key, value in ratings.items():
                                db().execute(
                                    """INSERT INTO personality_checkin(user_id,day,domain,value,updated)
                                    VALUES(?,?,?,?,?) ON CONFLICT(user_id,day,domain)
                                    DO UPDATE SET value=excluded.value,updated=excluded.updated""",
                                    (uid, day.isoformat(), key, value, datetime.now(ZoneInfo("Europe/Kyiv")).isoformat()),
                                )
                        return redirect(url_for("personality_lab", focus=focus, period=period), code=303)
            elif action == "delete":
                if request.form.get("confirm") != "1":
                    abort(400)
                try:
                    day = date.fromisoformat(request.form.get("day", ""))
                except ValueError:
                    abort(400)
                with db():
                    result = db().execute("DELETE FROM personality_checkin WHERE user_id=? AND day=?",
                                          (uid, day.isoformat()))
                    if not result.rowcount:
                        abort(404)
                return redirect(url_for("personality_lab", focus=focus, period=period), code=303)
            elif action == "export":
                out = io.StringIO()
                writer = csv.writer(out)
                writer.writerow(("date", "domain", "self_rating_0_10"))
                writer.writerows(db().execute("SELECT day,domain,value FROM personality_checkin "
                                               "WHERE user_id=? ORDER BY day,domain", (uid,)))
                return Response(out.getvalue(), mimetype="text/csv",
                                headers={"Content-Disposition": "attachment; filename=personality-checkins.csv"})
            elif action == "reflect":
                # Intentional non-persistent comparison. Read only the selected,
                # owner-scoped saved calculation. No actual ratings enter Neon.
                if request.form.get("consent") != "1":
                    error = "Сначала подтверди, что хочешь прочитать символический портрет рядом с наблюдениями."
                else:
                    method = request.form.get("method")
                    if method not in {"day", "full_date"}:
                        abort(400)
                    reading_id = request.form.get("reading", type=int)
                    if not reading_id:
                        error = "Сначала выбери сохранённый расчёт."
                    else:
                        row = db().execute("SELECT birth FROM numerology_reading WHERE id=? AND user_id=?",
                                           (reading_id, uid)).fetchone()
                        if not row:
                            abort(404)
                        from numerology_bot.engine import digit_root
                        from numerology_bot.personality_v2 import PersonalityCatalog

                        birth = date.fromisoformat(row["birth"])
                        number = digit_root(birth.day if method == "day" else birth.day+birth.month+birth.year)
                        catalog = app.config.get("PERSONALITY_V2_CATALOG") or PersonalityCatalog.from_env()
                        personality = asyncio.run(catalog.get(number, "ru"))
                        if personality is None:
                            error = "Расширенная редакция пока недоступна. Самооценки и графики работают независимо."
                        else:
                            heading, body = personality.sections[BY_KEY[focus].section]
                            reflection = {"number": number, "title": personality.title,
                                          "method": "День рождения" if method=="day" else "Полная дата",
                                          "heading": heading, "body": body}
            else:
                abort(400)
        start = now - timedelta(days=int(period)-1)
        rows = db().execute(
            "SELECT day,domain,value FROM personality_checkin WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day",
            (uid, start.isoformat(), now.isoformat()),
        ).fetchall()
        grouped = {key: [] for key in BY_KEY}
        for row in rows:
            grouped[row["domain"]].append(row)
        cards = []
        for key, domain in BY_KEY.items():
            series = grouped[key]
            last = series[-1] if series else None
            previous = series[-2] if len(series) > 1 else None
            cards.append({"domain": domain, "latest": last, "count": len(series),
                          "delta": last["value"]-previous["value"] if previous else None,
                          "points": chart(series, start, now, 180, 70)})
        all_rows = db().execute(
            """SELECT day,domain,value FROM personality_checkin c
            WHERE user_id=? AND day IN
            (SELECT DISTINCT day FROM personality_checkin WHERE user_id=? ORDER BY day DESC LIMIT 14)
            ORDER BY day DESC,domain""", (uid, uid),
        ).fetchall()
        history = {}
        for row in all_rows:
            history.setdefault(row["day"], []).append((BY_KEY[row["domain"]].label,row["value"]))
        readings = db().execute("SELECT id,birth FROM numerology_reading WHERE user_id=? ORDER BY saved DESC LIMIT 50",
                               (uid,)).fetchall()
        current = {row["domain"]: row["value"] for row in rows if row["day"] == now.isoformat()}
        series = grouped[focus]
        latest = series[-1] if series else None
        prior = series[-2] if len(series) > 1 else None
        if latest is None:
            trend_note = "Пока нет отметок. Начни с одной самооценки, если хочешь отслеживать изменения."
        elif prior is None:
            trend_note = "Есть первая отметка. При следующей записи можно будет сравнить два наблюдения."
        elif latest["value"] > prior["value"]:
            trend_note = "Последняя оценка выше предыдущей. Что изменилось и что из этого хочется повторить?"
        elif latest["value"] < prior["value"]:
            trend_note = "Последняя оценка ниже предыдущей. Что изменилось? Какой небольшой шаг теперь в твоих силах?"
        else:
            trend_note = "Последние две оценки одинаковы. Что хочется сохранить, а что изменить?"
        return render_template(
            "personality_lab.html", domains=DOMAINS, cards=cards, focus=BY_KEY[focus],
            points=chart(grouped[focus],start,now), history=history, readings=readings, methods=METHODS,
            today=now.isoformat(), start=start.isoformat(), minimum=(now-timedelta(days=365)).isoformat(),
            current=current, period=period, error=error, reflection=reflection,
            trend_note=trend_note, latest=latest,
        ), 400 if error else 200
