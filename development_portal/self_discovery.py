"""Private recurring self-discovery loop over the existing personal records."""
from datetime import UTC, date, datetime, timedelta

from change_route import month_bounds, review_snapshot
from flask import abort, g, redirect, render_template, request, url_for
from numerology_admin import feature_enabled
from personality_lab import BY_KEY, DOMAINS, parse_day, safe_note, today

MOODS = {
    "calm": "Спокойствие", "joy": "Радость", "interest": "Интерес",
    "tension": "Напряжение", "sadness": "Грусть", "anger": "Раздражение",
    "mixed": "Смешанные чувства", "other": "Другое",
}
TOPICS = {
    "decision": "Решение", "relationship": "Отношения", "work": "Дела",
    "rest": "Восстановление", "learning": "Обучение", "values": "Ценности",
    "other": "Другое",
}
# Optional symbolic prompts; not measured traits, forecasts or assigned tasks.
PRACTICES = {
    1: ("relationships", "В одном разговоре сначала узнать мнение другого человека, прежде чем предложить своё решение."),
    2: ("clarity", "Самостоятельно выбрать один маленький шаг и записать, почему он важен именно мне."),
    3: ("learning", "Объяснить одну полезную идею тому, кто сам заинтересован, и спросить, что осталось непонятным."),
    4: ("organization", "Выбрать одну идею и превратить её в конкретный выполнимый шаг с датой."),
    5: ("work", "Выделить ограниченное время одному делу, не переключаясь на другие проекты."),
    6: ("work", "Завершить одно небольшое начатое дело и отметить, что помогло довести его до конца."),
    7: ("organization", "Перед одним решением записать цель, вариант действия и возможное препятствие."),
    8: ("relationships", "Договориться о распределении одной небольшой задачи, оставив другой стороне право на свой способ."),
    9: ("meaning", "Перед тем как предложить помощь, спросить, нужна ли она, и уточнить собственные границы."),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS self_discovery_day (
 user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 day TEXT NOT NULL, mood TEXT NOT NULL, topic TEXT NOT NULL,
 event TEXT NOT NULL CHECK(length(event)<=600),
 thought TEXT NOT NULL CHECK(length(thought)<=600),
 updated TEXT NOT NULL, PRIMARY KEY(user_id,day)
);
"""


def journal_summary(conn, uid, start, end):
    rows = conn.execute(
        "SELECT day,mood,topic FROM self_discovery_day WHERE user_id=? "
        "AND day BETWEEN ? AND ? ORDER BY day",
        (uid, start.isoformat(), end.isoformat()),
    ).fetchall()
    return {
        "total": len(rows),
        "moods": [(label, sum(r["mood"] == key for r in rows)) for key,label in MOODS.items()],
        "topics": [(label, sum(r["topic"] == key for r in rows)) for key,label in TOPICS.items()],
    }


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/cabinet/self-discovery", methods=["GET", "POST"])
    def self_discovery():
        if not g.user:
            return redirect(url_for("login"))
        uid, now = g.user["id"], today()
        conn = db()
        try:
            day = parse_day(request.args.get("day", now.isoformat()), now)
            month = request.args.get("month", now.strftime("%Y-%m"))
            start, end = month_bounds(month, now)
            theme = request.args.get("theme", type=int)
            if request.args.get("theme") and theme not in PRACTICES:
                raise ValueError
        except ValueError:
            abort(400)
        week_start = now - timedelta(days=now.weekday())
        week_end = week_start + timedelta(days=6)
        plan_end = max(week_end, now + timedelta(days=6))
        if request.method == "POST":
            action = request.form.get("action")
            if request.form.get("consent") != "1":
                abort(400)
            stamp = datetime.now(UTC).isoformat()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if action == "journal_save":
                        mood, topic = request.form.get("mood"), request.form.get("topic")
                        if mood not in MOODS or topic not in TOPICS:
                            raise ValueError
                        event = safe_note(request.form.get("event", ""), 600)
                        thought = safe_note(request.form.get("thought", ""), 600)
                        conn.execute(
                            "INSERT INTO self_discovery_day VALUES(?,?,?,?,?,?,?) "
                            "ON CONFLICT(user_id,day) DO UPDATE SET mood=excluded.mood,topic=excluded.topic,"
                            "event=excluded.event,thought=excluded.thought,updated=excluded.updated",
                            (uid, day.isoformat(), mood, topic, event, thought, stamp),
                        )
                    elif action == "journal_delete":
                        conn.execute("DELETE FROM self_discovery_day WHERE user_id=? AND day=?", (uid,day.isoformat()))
                    elif action == "practice":
                        domain = request.form.get("domain")
                        step = safe_note(request.form.get("step"), 300, required=True)
                        planned = date.fromisoformat(request.form.get("planned_day", ""))
                        if domain not in BY_KEY or not now <= planned <= now + timedelta(days=6):
                            raise ValueError
                        args = (uid, domain, planned.isoformat(), step)
                        exists = conn.execute(
                            "SELECT 1 FROM personality_experiment WHERE user_id=? AND domain=? AND planned_day=? AND step=?", args,
                        ).fetchone()
                        if not exists:
                            if conn.execute("SELECT COUNT(*) FROM personality_experiment WHERE user_id=?", (uid,)).fetchone()[0] >= 100:
                                abort(409)
                            conn.execute(
                                "INSERT INTO personality_experiment(user_id,domain,planned_day,step,created,updated) VALUES(?,?,?,?,?,?)",
                                (*args, stamp, stamp),
                            )
                    elif action == "practice_update":
                        eid = request.form.get("experiment", type=int)
                        status = request.form.get("status")
                        observation = safe_note(request.form.get("observation", ""), 400)
                        if not eid or status not in {"planned","tried","skipped"}:
                            raise ValueError
                        if not conn.execute(
                            "UPDATE personality_experiment SET status=?,observation=?,updated=? "
                            "WHERE id=? AND user_id=? AND planned_day BETWEEN ? AND ?",
                            (status,observation,stamp,eid,uid,week_start.isoformat(),plan_end.isoformat()),
                        ).rowcount:
                            abort(404)
                    else:
                        abort(400)
            except (ValueError, TypeError):
                abort(400)
            return redirect(url_for("self_discovery", day=day.isoformat(), month=month, theme=theme) +
                            ("#week" if action.startswith("practice") else "#journal"), code=303)

        entry = conn.execute("SELECT * FROM self_discovery_day WHERE user_id=? AND day=?", (uid,day.isoformat())).fetchone()
        recent = conn.execute(
            "SELECT day,mood,topic FROM self_discovery_day WHERE user_id=? AND day<=? ORDER BY day DESC LIMIT 14",
            (uid,now.isoformat()),
        ).fetchall()
        enabled = {key: feature_enabled(db,key) for key in ("portrait","daily_focus","reflection","change_route","development_book")}
        selected = None
        if enabled["portrait"]:
            from numerology_bot.engine import digit_root
            selected = conn.execute(
                "SELECT r.id,r.birth FROM personality_map_selection s JOIN numerology_reading r "
                "ON r.id=s.reading_id AND r.user_id=s.user_id WHERE s.user_id=?", (uid,),
            ).fetchone()
        symbol = theme or (digit_root(date.fromisoformat(selected["birth"]).day) if selected else None)
        suggestion = PRACTICES.get(symbol)
        experiments = conn.execute(
            "SELECT id,domain,planned_day,step,status,observation FROM personality_experiment "
            "WHERE user_id=? AND planned_day BETWEEN ? AND ? ORDER BY planned_day,id",
            (uid,week_start.isoformat(),plan_end.isoformat()),
        ).fetchall()
        calendar = []
        for i in range(7):
            d = week_start + timedelta(days=i)
            calendar.append({"day":d,"logged":any(row["day"]==d.isoformat() for row in recent),
                             "planned":sum(row["planned_day"]==d.isoformat() for row in experiments),
                             "tried":sum(row["planned_day"]==d.isoformat() and row["status"]=="tried" for row in experiments)})
        summary = journal_summary(conn,uid,start,end)
        review = review_snapshot(conn,uid,start,end)
        # Counts only: no situation text or AI output fetched by this page.
        reflections = conn.execute("SELECT COUNT(*) FROM reflection_entry WHERE user_id=? AND status='ready'", (uid,)).fetchone()[0] if enabled["reflection"] else None
        from decision_workshop import due_summary
        decision_counts = due_summary(conn, uid) if enabled["reflection"] else None
        focus = conn.execute("SELECT question,step,status FROM daily_focus_entry WHERE user_id=? AND day=?", (uid,now.isoformat())).fetchone() if enabled["daily_focus"] else None
        return render_template(
            "self_discovery.html", now=now,day=day,month=month,start=start,end=end,
            moods=MOODS,topics=TOPICS,entry=entry,recent=recent,domains=DOMAINS,by_key=BY_KEY,
            selection=selected,symbol=symbol,suggestion=suggestion,experiments=experiments,
            calendar=calendar,week_start=week_start,week_end=week_end,max_plan=now+timedelta(days=6),
            summary=summary,review=review,reflections=reflections,focus=focus,enabled=enabled,
            decision_counts=decision_counts,
            min_day=now-timedelta(days=365),
        )
