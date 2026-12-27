"""A voluntary 30-day plan using the existing goal and experiment journal."""
from datetime import UTC, date, datetime, timedelta

from flask import abort, g, redirect, render_template, request, url_for
from numerology_admin import feature_enabled
from numerology_bot.engine import digit_root
from personality_lab import BY_KEY, DOMAINS, safe_note, today

# No prediction or assessment from the birth number. These prompts remain optional.
THEMES = {
    1: ("Инициатива", "Где я могу начать сам и при этом услышать других?"),
    2: ("Партнёрство", "Как сохранить своё мнение, оставаясь открытым к диалогу?"),
    3: ("Созидание", "Как показать одну идею в понятной и полезной форме?"),
    4: ("Цель и структура", "Как сделать идею конкретной, не теряя гибкости?"),
    5: ("Общение и свобода", "Где мне полезно выбрать один фокус и сохранить свободу?"),
    6: ("Забота и завершение", "Как сочетать комфорт с завершением выбранного дела?"),
    7: ("Движение и дисциплина", "Как превратить энергию в спокойный, обдуманный шаг?"),
    8: ("Ответственность и доверие", "Что я могу контролировать, а что разумнее делегировать?"),
    9: ("Понимание и помощь", "Как помочь, сохранив границы и учитывая просьбу другого?"),
}
# Each domain has its own actionable material, not a generic score-based prescription.
ANCHORS = {
    "clarity": ("одно решение", "два возможных варианта", "критерий важности", "небольшой обратимый выбор"),
    "rest": ("доступный перерыв", "источник повседневной нагрузки", "условие спокойного отдыха", "реалистичная пауза"),
    "relationships": ("один разговор", "ожидания обеих сторон", "личная граница", "один уточняющий вопрос"),
    "work": ("конкретный рабочий результат", "препятствие на пути к результату", "критерий готовности", "маленькая рабочая задача"),
    "resources": ("одна ресурсная цель", "необходимые фактические данные", "приоритет", "обратимый шаг наведения порядка"),
    "learning": ("один навык или увлечение", "доступный учебный материал", "пример применения", "короткая проба навыка"),
    "organization": ("одна повторяющаяся задача", "лишнее действие", "понятная последовательность", "небольшое упрощение"),
    "meaning": ("одна важная ценность", "связанный с ней поступок", "конкретный принцип", "маленькое действие в согласии с ним"),
}
PHASES = ("Наблюдать", "Пробовать", "Уточнять", "Закреплять", "Подвести итог")
# Thirty different actions; each refers to the user's selected focus.
PATTERNS = (
    "Назови {a}. Почему это важно именно сейчас?",
    "Вспомни недавнюю ситуацию на тему «{a}». Запиши только наблюдаемые факты.",
    "Опиши {b} своими словами, не пытаясь сразу всё исправить.",
    "Выбери {c}. Что для тебя будет заметным признаком полезного изменения?",
    "Запиши две вещи, которые помогают, и одну, которая мешает.",
    "Выдели несколько удобных минут и придумай {d}.",
    "Посмотри записи недели: что стоит сохранить, а что изменить?",
    "Попробуй {d}, если это сейчас безопасно и уместно.",
    "Запиши, что произошло на самом деле; отдели своё ожидание от результата.",
    "Проверь, что можно уменьшить или упростить, не меняя самой цели.",
    "Сформулируй вопрос на тему «{b}»; найди доступный источник ответа или спроси согласного собеседника.",
    "Повтори {d} в удобное время и отметь различие с первой попыткой.",
    "Уточни {c}: подходит ли он после наблюдений?",
    "Сравни две попытки. Что изменилось в обстоятельствах, а не только в твоих действиях?",
    "Выбери из прошедших шагов один самый полезный лично тебе.",
    "Запиши другое объяснение недавнего результата, не оценивая себя.",
    "Сделай маленькую пробу с одним изменённым условием.",
    "Отметь, какое ограничение нужно уважать, чтобы действовать спокойно.",
    "Посмотри, можно ли попросить поддержку или выбрать более простой вариант.",
    "Проверь {c} на конкретном примере; запиши факт, а не оценку личности.",
    "Подведи итог недели: что продолжить, скорректировать или временно отложить?",
    "Найди удобный момент для действия: {d}; оставь себе возможность пропустить.",
    "Проверь, сохранился ли интерес к теме «{a}». Если нет, запиши почему.",
    "Сформулируй свой способ справиться с типичным затруднением.",
    "Запиши один результат, который можешь подтвердить наблюдением.",
    "Попробуй применить полезный приём в другой подходящей ситуации.",
    "Назови одну вещь, которую не нужно делать ради этой цели.",
    "Выбери один повторяемый шаг на следующую неделю и опиши его условия.",
    "Сравни исходный и текущий опыт. Где данных пока недостаточно?",
    "Сделай собственный итог: продолжить, изменить направление или закончить маршрут.",
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS development_vector (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 goal_id INTEGER NOT NULL UNIQUE REFERENCES change_goal(id) ON DELETE CASCADE,
 start TEXT NOT NULL, domain TEXT NOT NULL, theme INTEGER,
 basis_day TEXT, basis_value INTEGER,
 created TEXT NOT NULL,
 CHECK(theme IS NULL OR theme BETWEEN 1 AND 9)
);
CREATE INDEX IF NOT EXISTS vector_owner ON development_vector(user_id,id);
CREATE TABLE IF NOT EXISTS development_vector_day (
 vector_id INTEGER NOT NULL REFERENCES development_vector(id) ON DELETE CASCADE,
 ordinal INTEGER NOT NULL CHECK(ordinal BETWEEN 1 AND 30),
 step TEXT NOT NULL CHECK(length(step) BETWEEN 1 AND 300),
 experiment_id INTEGER UNIQUE REFERENCES personality_experiment(id) ON DELETE SET NULL,
 PRIMARY KEY(vector_id,ordinal)
);
CREATE TABLE IF NOT EXISTS development_vector_review (
 vector_id INTEGER NOT NULL REFERENCES development_vector(id) ON DELETE CASCADE,
 week INTEGER NOT NULL CHECK(week BETWEEN 1 AND 5),
 insight TEXT NOT NULL CHECK(length(insight)<=600),
 next_step TEXT NOT NULL CHECK(length(next_step)<=300),
 updated TEXT NOT NULL, PRIMARY KEY(vector_id,week)
);
"""

def plan_steps(domain):
    a, b, c, d = ANCHORS[domain]
    return [p.format(a=a, b=b, c=c, d=d) for p in PATTERNS]


def selected_theme(conn, uid):
    # Stored personal map selection; do not infer from another saved person's birth date.
    row = conn.execute(
        "SELECT r.birth FROM personality_map_selection s JOIN numerology_reading r "
        "ON r.id=s.reading_id AND r.user_id=s.user_id WHERE s.user_id=?", (uid,),
    ).fetchone()
    return digit_root(date.fromisoformat(row["birth"]).day) if row else None


def latest_ratings(conn, uid, now):
    rows = conn.execute(
        "SELECT domain,day,value FROM personality_checkin WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day DESC",
        (uid, (now-timedelta(days=30)).isoformat(), now.isoformat()),
    )
    result = {}
    for row in rows:
        result.setdefault(row["domain"], dict(row))
    return result


def get_vector(conn, uid, vid=None):
    sql = ("SELECT v.*,g.title,g.status FROM development_vector v JOIN change_goal g "
           "ON g.id=v.goal_id AND g.user_id=v.user_id WHERE v.user_id=?")
    if vid:
        return conn.execute(sql + " AND v.id=?", (uid, vid)).fetchone()
    return conn.execute(sql + " ORDER BY v.id DESC LIMIT 1", (uid,)).fetchone()


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/cabinet/development-vector", methods=["GET","POST"])
    def development_vector():
        if not g.user:
            return redirect(url_for("login"))
        uid, now, conn = g.user["id"], today(), db()
        if not feature_enabled(db, "personality"):
            abort(404)
        ratings = latest_ratings(conn, uid, now)
        suggestion = min(ratings.values(), key=lambda r: (r["value"], r["domain"])) if ratings else None
        domain = request.args.get("focus", suggestion["domain"] if suggestion else "clarity")
        if domain not in BY_KEY:
            abort(400)
        theme = selected_theme(conn, uid)
        vid = request.args.get("plan", type=int)
        vector = get_vector(conn, uid, vid)
        if "plan" in request.args and (not vid or not vector):
            abort(404)
        error = None
        if request.method == "POST":
            action = request.form.get("action")
            stamp = datetime.now(UTC).isoformat()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if action == "start":
                        domain = request.form.get("domain")
                        title = safe_note(request.form.get("title"), 100, required=True)
                        if domain not in BY_KEY or request.form.get("consent") != "1":
                            raise ValueError
                        active = conn.execute(
                            "SELECT 1 FROM development_vector v JOIN change_goal g ON g.id=v.goal_id "
                            "WHERE v.user_id=? AND g.user_id=? AND g.status IN ('active','paused')",
                            (uid, uid),
                        ).fetchone()
                        if active:
                            raise ValueError
                        if conn.execute("SELECT COUNT(*) FROM change_goal WHERE user_id=?", (uid,)).fetchone()[0] >= 40:
                            raise ValueError
                        symbol = theme if request.form.get("use_theme") == "1" else None
                        end = now + timedelta(days=29)
                        goal = conn.execute(
                            "INSERT INTO change_goal(user_id,domain,title,reason,evidence,due,status,created,updated) "
                            "VALUES(?,?,?,?,?,?,'active',?,?)",
                            (uid,domain,title,"30-дневный личный маршрут","Мой собственный вывод по итогам",end.isoformat(),stamp,stamp),
                        ).lastrowid
                        basis = ratings.get(domain, {})
                        vid = conn.execute(
                            "INSERT INTO development_vector(user_id,goal_id,start,domain,theme,basis_day,basis_value,created) "
                            "VALUES(?,?,?,?,?,?,?,?)",
                            (uid,goal,now.isoformat(),domain,symbol,basis.get("day"),basis.get("value"),stamp),
                        ).lastrowid
                        conn.executemany(
                            "INSERT INTO development_vector_day(vector_id,ordinal,step) VALUES(?,?,?)",
                            [(vid,i,s) for i,s in enumerate(plan_steps(domain),1)],
                        )
                    else:
                        target = request.form.get("plan", type=int)
                        vector = get_vector(conn, uid, target) if target else None
                        if not vector:
                            abort(404)
                        vid = vector["id"]
                        start = date.fromisoformat(vector["start"])
                        if action == "mark":
                            ordinal = request.form.get("ordinal", type=int)
                            state = request.form.get("status")
                            if ordinal not in range(1,31) or state not in ("tried","skipped") or request.form.get("consent") != "1":
                                raise ValueError
                            day = start+timedelta(days=ordinal-1)
                            if day > now or vector["status"] != "active":
                                raise ValueError
                            step = conn.execute(
                                "SELECT * FROM development_vector_day WHERE vector_id=? AND ordinal=?", (vid,ordinal),
                            ).fetchone()
                            note = safe_note(request.form.get("observation",""),400)
                            eid = step["experiment_id"]
                            if eid:
                                changed = conn.execute(
                                    "UPDATE personality_experiment SET status=?,observation=?,updated=? WHERE id=? AND user_id=?",
                                    (state,note,stamp,eid,uid),
                                ).rowcount
                                if not changed:
                                    abort(404)
                            else:
                                if conn.execute("SELECT COUNT(*) FROM personality_experiment WHERE user_id=?",(uid,)).fetchone()[0] >= 100:
                                    raise ValueError
                                eid = conn.execute(
                                    "INSERT INTO personality_experiment(user_id,domain,planned_day,step,status,observation,created,updated) "
                                    "VALUES(?,?,?,?,?,?,?,?)",
                                    (uid,vector["domain"],day.isoformat(),step["step"],state,note,stamp,stamp),
                                ).lastrowid
                                conn.execute("INSERT INTO change_goal_experiment VALUES(?,?)",(eid,vector["goal_id"]))
                                conn.execute("UPDATE development_vector_day SET experiment_id=? WHERE vector_id=? AND ordinal=?",(eid,vid,ordinal))
                        elif action == "edit_step":
                            ordinal = request.form.get("ordinal", type=int)
                            step = safe_note(request.form.get("step"),300,required=True)
                            if ordinal not in range(1,31) or vector["status"] != "active" or start+timedelta(days=ordinal-1) < now:
                                raise ValueError
                            if not conn.execute(
                                "UPDATE development_vector_day SET step=? WHERE vector_id=? AND ordinal=? AND experiment_id IS NULL",
                                (step,vid,ordinal),
                            ).rowcount:
                                raise ValueError
                        elif action == "review":
                            week = request.form.get("week",type=int)
                            if week not in range(1,6) or now < start+timedelta(days=min(week*7,30)-1):
                                raise ValueError
                            insight = safe_note(request.form.get("insight",""),600)
                            next_step = safe_note(request.form.get("next_step",""),300)
                            if not (insight or next_step) or request.form.get("consent") != "1":
                                raise ValueError
                            conn.execute(
                                "INSERT INTO development_vector_review VALUES(?,?,?,?,?) ON CONFLICT(vector_id,week) DO UPDATE SET "
                                "insight=excluded.insight,next_step=excluded.next_step,updated=excluded.updated",
                                (vid,week,insight,next_step,stamp),
                            )
                        elif action == "status":
                            state = request.form.get("status")
                            if state not in ("active","paused","completed"):
                                raise ValueError
                            if state in ("active","paused") and conn.execute(
                                "SELECT 1 FROM development_vector v JOIN change_goal g ON g.id=v.goal_id "
                                "WHERE v.user_id=? AND g.user_id=? AND v.id<>? AND g.status IN ('active','paused')",
                                (uid,uid,vid),
                            ).fetchone():
                                raise ValueError
                            conn.execute("UPDATE change_goal SET status=?,updated=? WHERE id=? AND user_id=?",(state,stamp,vector["goal_id"],uid))
                        elif action == "delete":
                            if request.form.get("confirm") != "1":
                                raise ValueError
                            # Delete plan metadata only. The existing goal and recorded actions remain.
                            conn.execute("DELETE FROM development_vector WHERE id=? AND user_id=?",(vid,uid))
                            vid = None
                        else:
                            abort(400)
                return redirect(url_for("development_vector",plan=vid) if vid else url_for("development_vector"),code=303)
            except ValueError:
                error = "Проверь подтверждение, даты и лимиты. Доступен только один незавершённый вектор, до 40 целей и 100 записанных действий."
                vector = get_vector(conn,uid)
                if domain not in BY_KEY:
                    domain = "clarity"
        plans = conn.execute(
            "SELECT v.id,v.start,g.title,g.status FROM development_vector v JOIN change_goal g ON g.id=v.goal_id "
            "WHERE v.user_id=? AND g.user_id=? ORDER BY v.id DESC",(uid,uid),
        ).fetchall()
        weeks, counts, observations = [], {"tried":0,"skipped":0}, []
        if vector:
            start = date.fromisoformat(vector["start"])
            end = start+timedelta(days=29)
            days = conn.execute(
                "SELECT d.*,e.status,e.observation FROM development_vector_day d "
                "LEFT JOIN personality_experiment e ON e.id=d.experiment_id AND e.user_id=? "
                "WHERE d.vector_id=? ORDER BY ordinal",(uid,vector["id"]),
            ).fetchall()
            reviews = {r["week"]:dict(r) for r in conn.execute("SELECT * FROM development_vector_review WHERE vector_id=?",(vector["id"],))}
            for week, phase in enumerate(PHASES,1):
                group = []
                for row in days[(week-1)*7:week*7]:
                    item = dict(row)
                    day = start+timedelta(days=item["ordinal"]-1)
                    item.update(day=day,available=day<=now,editable=day>=now and not item["experiment_id"], current=day==now)
                    if item["status"] in counts:
                        counts[item["status"]] += 1
                    group.append(item)
                weeks.append(dict(number=week,phase=phase,days=group,review=reviews.get(week),
                                  review_ready=now>=group[-1]["day"], current=any(r["current"] for r in group)))
            observations = [dict(r) for r in conn.execute(
                "SELECT day,value FROM personality_checkin WHERE user_id=? AND domain=? AND day BETWEEN ? AND ? ORDER BY day",
                (uid,vector["domain"],start.isoformat(),min(end,now).isoformat()),
            )]
        return render_template("development_vector.html", domains=DOMAINS, by_key=BY_KEY, domain=domain,
                               suggestion=suggestion, ratings=ratings, theme=theme, themes=THEMES,
                               preview=plan_steps(domain), vector=vector, plans=plans, weeks=weeks,
                               counts=counts, observations=observations, now=now, error=error), 400 if error else 200
