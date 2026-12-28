"""Private self-observation, separate from all numeric/symbolic methods."""
from __future__ import annotations

import asyncio
import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import cos, pi, sin
from unicodedata import category
from zoneinfo import ZoneInfo

from flask import Response, abort, flash, g, redirect, render_template, request, url_for


@dataclass(frozen=True, slots=True)
class Domain:
    key: str
    label: str
    icon: str
    prompt: str
    step: str
    section: int
    short_label: str
    example: str


DOMAINS = (
    Domain("clarity", "Внутренняя ясность", "◇", "Понимаю ли я, чего хочу и что делать дальше?",
           "Выбери одно решение и запиши два варианта. Что хочешь получить в итоге?", 0,
           "Цели и желания", "Хочу сменить работу и понимаю, с чего начать."),
    Domain("rest", "Отдых и восстановление", "◔", "Хватает ли сил и времени на отдых?",
           "Найди время, когда сможешь спокойно отдохнуть без новых обязанностей.", 5,
           "Отдых и силы", "После работы есть время выспаться и побыть наедине с собой."),
    Domain("relationships", "Отношения", "◎", "Устраивает ли меня общение с близкими и другими людьми?",
           "Выбери один разговор и сначала спроси другого человека, чего он ждёт.", 3,
           "Отношения", "Могу спокойно обсудить с близкими то, что меня беспокоит."),
    Domain("work", "Работа и реализация", "▣", "Устраивает ли меня то, чем я занимаюсь, и как у меня получается?",
           "Выбери одну рабочую задачу и определи, когда она будет закончена.", 4,
           "Работа и дела", "Мне нравится моя работа, и я вижу результат своих усилий."),
    Domain("resources", "Материальные ресурсы", "▤", "Устраивает ли меня положение с деньгами и необходимыми вещами?",
           "Назови одну бытовую цель и подумай, что для неё уже есть, а чего не хватает.", 4,
           "Деньги и быт", "Понимаю, на что хватает денег сейчас и что стоит отложить."),
    Domain("learning", "Обучение", "✦", "Доволен ли я тем, что узнаю новое и применяю это в жизни?",
           "Вспомни одну полезную идею и попробуй применить её в обычном деле.", 7,
           "Новые знания", "Научился готовить новое блюдо и сделал его сам."),
    Domain("organization", "Повседневный порядок", "⌘", "Успеваю ли я делать важные дела без постоянной спешки?",
           "Выбери одно повторяющееся дело и подумай, как делать его проще.", 6,
           "Порядок в делах", "Помню о нужных делах и остаётся время на себя."),
    Domain("meaning", "Смысл и ценности", "◈", "Делаю ли я то, что действительно важно лично для меня?",
           "Назови то, что тебе важно, и вспомни один поступок, который это подтверждает.", 0,
           "Что для меня важно", "Для меня важна семья, и я нахожу время для близких."),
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
CREATE TABLE IF NOT EXISTS personality_experiment (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    domain TEXT NOT NULL CHECK(domain IN ('clarity','rest','relationships','work','resources',
                                          'learning','organization','meaning')),
    planned_day TEXT NOT NULL,
    step TEXT NOT NULL CHECK(length(step) BETWEEN 1 AND 300),
    status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','tried','skipped')),
    observation TEXT NOT NULL DEFAULT '' CHECK(length(observation)<=400),
    created TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS personality_experiment_owner ON personality_experiment(user_id, planned_day);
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


def wheel(values):
    """One calendar-date snapshot; missing dimensions remain unmeasured."""
    axes = []
    for i, domain in enumerate(DOMAINS):
        angle = -pi/2 + 2*pi*i/len(DOMAINS)
        value = values.get(domain.key)
        axes.append({
            "domain": domain, "value": value,
            "axis_x": round(160+105*cos(angle), 2),
            "axis_y": round(160+105*sin(angle), 2),
            "label_x": round(160+125*cos(angle), 2),
            "label_y": round(160+125*sin(angle), 2),
            "x": round(160+105*cos(angle)*value/10, 2) if value is not None else None,
            "y": round(160+105*sin(angle)*value/10, 2) if value is not None else None,
        })
    rings = [" ".join(f"{160+105*cos(-pi/2+2*pi*i/8)*v/10:.2f},{160+105*sin(-pi/2+2*pi*i/8)*v/10:.2f}"
                      for i in range(8)) for v in (2, 4, 6, 8, 10)]
    return axes, rings, all(axis["value"] is not None for axis in axes)


def calendar_grid(rows, end):
    dates = [(end-timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    values = {(row["day"], row["domain"]): row["value"] for row in rows}
    return dates, [(domain, [values.get((day, domain.key)) for day in dates]) for domain in DOMAINS]


def comparison(left, right):
    return [{"domain": domain, "before": left.get(domain.key), "after": right.get(domain.key),
             "change": right[domain.key]-left[domain.key] if domain.key in left and domain.key in right else None}
            for domain in DOMAINS]


def safe_note(value, limit, *, required=False):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError
    value = value.strip()
    if required and not value:
        raise ValueError
    if any(category(ch).startswith("C") and ch not in "\n\t" for ch in value):
        raise ValueError
    return value


def experiment_day(raw, now):
    if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        raise ValueError
    value = date.fromisoformat(raw)
    if not now-timedelta(days=365) <= value <= now+timedelta(days=90):
        raise ValueError
    return value.isoformat()


def csv_cell(value):
    """Text from an experiment must not become a spreadsheet formula."""
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value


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
        edit_day = now.isoformat()
        submitted = {}
        edit_open = request.args.get("edit") == "1"
        if request.method == "POST":
            action = request.form.get("action")
            if action == "save":
                edit_open = True
                # Keep valid draft fields after an error; nothing is written until all
                # validation and explicit consent succeed.
                try:
                    edit_day = parse_day(request.form.get("day"), now).isoformat()
                except ValueError:
                    pass
                submitted = {
                    key: request.form.get("rating_" + key)
                    for key in BY_KEY
                    if request.form.get("rating_" + key) in {str(n) for n in range(11)}
                }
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
                        flash("Оценки сохранены.", "lab_saved")
                        return redirect(url_for("personality_lab", focus=focus, period=period) + "#lab-domains", code=303)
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
            elif action == "experiment_create":
                if request.form.get("consent") != "1":
                    error = "Подтверди сохранение собственного эксперимента."
                else:
                    domain = request.form.get("domain")
                    if domain not in BY_KEY:
                        abort(400)
                    try:
                        day = experiment_day(request.form.get("planned_day"), now)
                        step = safe_note(request.form.get("step"), 300, required=True)
                    except ValueError:
                        error = "Заполни действие до 300 символов и выбери допустимую дату."
                    else:
                        stamp = datetime.now(ZoneInfo("Europe/Kyiv")).isoformat()
                        with db():
                            db().execute("BEGIN IMMEDIATE")
                            count = db().execute("SELECT count(*) FROM personality_experiment WHERE user_id=?",
                                                 (uid,)).fetchone()[0]
                            if count >= 100:
                                error = "Уже 100 экспериментов. Удали ненужный, прежде чем добавлять новый."
                            else:
                                db().execute("""INSERT INTO personality_experiment(user_id,domain,planned_day,step,created,updated)
                                                VALUES(?,?,?,?,?,?)""", (uid,domain,day,step,stamp,stamp))
                        if error is None:
                            return redirect(url_for("personality_lab",focus=focus,period=period)+"#experiments",code=303)
            elif action in {"experiment_update","experiment_delete"}:
                eid = request.form.get("experiment", type=int)
                if eid is None:
                    abort(400)
                if action == "experiment_delete":
                    if request.form.get("confirm") != "1":
                        abort(400)
                    with db():
                        result = db().execute("DELETE FROM personality_experiment WHERE id=? AND user_id=?", (eid,uid))
                    if not result.rowcount:
                        abort(404)
                else:
                    status = request.form.get("status")
                    if status not in {"planned","tried","skipped"}:
                        abort(400)
                    try:
                        observation = safe_note(request.form.get("observation", ""), 400)
                    except ValueError:
                        error = "Комментарий должен быть не длиннее 400 символов."
                    else:
                        with db():
                            result = db().execute("""UPDATE personality_experiment SET status=?, observation=?, updated=?
                                                    WHERE id=? AND user_id=?""",
                                                  (status,observation,datetime.now(ZoneInfo("Europe/Kyiv")).isoformat(),eid,uid))
                        if not result.rowcount:
                            abort(404)
                if error is None:
                    return redirect(url_for("personality_lab",focus=focus,period=period)+"#experiments",code=303)
            elif action == "experiment_export":
                out = io.StringIO()
                writer = csv.writer(out)
                writer.writerow(("domain","planned_date","action","status","observation"))
                for row in db().execute("SELECT domain,planned_day,step,status,observation FROM personality_experiment "
                                        "WHERE user_id=? ORDER BY planned_day,id",(uid,)):
                    writer.writerow((row["domain"],row["planned_day"],csv_cell(row["step"]),row["status"],csv_cell(row["observation"])))
                return Response(out.getvalue(), mimetype="text/csv",
                                headers={"Content-Disposition":"attachment; filename=personality-experiments.csv"})
            elif action == "reflect":
                # Intentional non-persistent comparison. Read only the selected,
                # owner-scoped saved calculation. No actual ratings enter Neon.
                if request.form.get("consent") != "1":
                    error = "Сначала подтверди, что хочешь прочитать символический портрет рядом с наблюдениями."
                else:
                    method = request.form.get("method")
                    if method != "day":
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
                        from numerology_bot.knowledge_store import published_portrait
                        from numerology_bot.personality_v2 import PersonalityCatalog

                        birth = date.fromisoformat(row["birth"])
                        number = digit_root(birth.day)
                        catalog = app.config.get("PERSONALITY_V2_CATALOG") or PersonalityCatalog.from_env()
                        personality, _, _, _ = asyncio.run(published_portrait(number, app.config["KNOWLEDGE_CATALOG"], catalog))
                        if personality is None:
                            error = "Расширенная редакция пока недоступна. Самооценки и графики работают независимо."
                        else:
                            heading, body = personality.sections[BY_KEY[focus].section]
                            reflection = {"number": number, "title": personality.title,
                                          "method": "День рождения",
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
        observation_dates = [r[0] for r in db().execute("SELECT DISTINCT day FROM personality_checkin "
                                                          "WHERE user_id=? ORDER BY day DESC LIMIT 366", (uid,))]
        left_date = request.args.get("from", observation_dates[1] if len(observation_dates)>1 else "")
        right_date = request.args.get("to", observation_dates[0] if observation_dates else "")
        if (left_date and left_date not in observation_dates) or (right_date and right_date not in observation_dates):
            abort(404)
        def values_for(day):
            return {r["domain"]:r["value"] for r in db().execute("SELECT domain,value FROM personality_checkin "
                                                                "WHERE user_id=? AND day=?", (uid,day))} if day else {}
        left, right = values_for(left_date), values_for(right_date)
        wheel_axes,wheel_rings,wheel_full=wheel(right)
        prior_axes,_,prior_full=wheel(left)
        heat_rows = db().execute("SELECT day,domain,value FROM personality_checkin WHERE user_id=? AND day BETWEEN ? AND ?",
                                 (uid,(now-timedelta(days=29)).isoformat(),now.isoformat())).fetchall()
        heat_dates,heat_grid=calendar_grid(heat_rows,now)
        experiments = db().execute("SELECT id,domain,planned_day,step,status,observation FROM personality_experiment "
                                   "WHERE user_id=? ORDER BY planned_day DESC,id DESC LIMIT 100", (uid,)).fetchall()
        return render_template(
            "personality_lab.html", domains=DOMAINS, cards=cards, focus=BY_KEY[focus],
            points=chart(grouped[focus],start,now), history=history, readings=readings, methods=METHODS,
            today=now.isoformat(), start=start.isoformat(), minimum=(now-timedelta(days=365)).isoformat(),
            current=current, period=period, error=error, reflection=reflection,
            edit_open=edit_open, edit_day=edit_day, submitted=submitted,
            trend_note=trend_note, latest=latest, observation_dates=observation_dates,
            left_date=left_date,right_date=right_date,comparison=comparison(left,right),
            wheel_axes=wheel_axes,wheel_rings=wheel_rings,wheel_full=wheel_full,
            prior_axes=prior_axes,prior_full=prior_full and left_date!=right_date,
            heat_dates=heat_dates,heat_grid=heat_grid,experiments=experiments,by_key=BY_KEY,
            max_experiment=(now+timedelta(days=90)).isoformat(),
        ), 400 if error else 200
