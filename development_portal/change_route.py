"""Private goals, shared experiment journal, and calendar-month reviews."""

from __future__ import annotations

import calendar
import csv
import io
import re
from datetime import UTC, date, datetime, timedelta

from flask import Response, abort, g, redirect, render_template, request, url_for
from personality_lab import BY_KEY, DOMAINS, csv_cell, experiment_day, safe_note, today

GOAL_STATES = {"active": "В работе", "paused": "На паузе", "completed": "Завершена"}
ACTION_STATES = {"planned": "В планах", "tried": "Попробовал", "skipped": "Пропустил"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS change_goal (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 domain TEXT NOT NULL, title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 100),
 reason TEXT NOT NULL CHECK(length(reason)<=400),
 evidence TEXT NOT NULL CHECK(length(evidence)<=400),
 due TEXT, status TEXT NOT NULL CHECK(status IN ('active','paused','completed')),
 created TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS change_goal_owner ON change_goal(user_id,id);
CREATE TABLE IF NOT EXISTS change_goal_experiment (
 experiment_id INTEGER PRIMARY KEY REFERENCES personality_experiment(id) ON DELETE CASCADE,
 goal_id INTEGER NOT NULL REFERENCES change_goal(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS change_action_goal ON change_goal_experiment(goal_id);
CREATE TABLE IF NOT EXISTS change_review (
 user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
 month TEXT NOT NULL, noticed TEXT NOT NULL CHECK(length(noticed)<=600),
 learned TEXT NOT NULL CHECK(length(learned)<=600),
 next_step TEXT NOT NULL CHECK(length(next_step)<=600), updated TEXT NOT NULL,
 PRIMARY KEY(user_id,month)
);
"""


def month_bounds(raw, now):
    """Current month or previous 23 months, no future-month observations."""
    if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}", raw):
        raise ValueError
    start = date.fromisoformat(raw + "-01")
    distance = (now.year - start.year) * 12 + now.month - start.month
    if not 0 <= distance < 24:
        raise ValueError
    end = min(now, start.replace(day=calendar.monthrange(start.year, start.month)[1]))
    return start, end


def goal_fields(form, now):
    domain = form.get("domain")
    if domain not in BY_KEY:
        raise ValueError
    title = safe_note(form.get("title"), 100, required=True)
    reason = safe_note(form.get("reason", ""), 400)
    evidence = safe_note(form.get("evidence", ""), 400)
    raw_due = form.get("due", "")
    due = None
    if raw_due:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_due):
            raise ValueError
        target = date.fromisoformat(raw_due)
        if not now - timedelta(days=730) <= target <= now + timedelta(days=730):
            raise ValueError
        due = target.isoformat()
    return domain, title, reason, evidence, due


def owned_goal(conn, uid, gid):
    if not gid:
        abort(400)
    row = conn.execute(
        "SELECT * FROM change_goal WHERE id=? AND user_id=?", (gid, uid)
    ).fetchone()
    if row is None:
        abort(404)
    return row


def review_snapshot(conn, uid, start, end):
    """Counts and observed date-to-date changes, never a success rating."""
    dates = (uid, start.isoformat(), end.isoformat())
    ratings = conn.execute(
        "SELECT day,domain,value FROM personality_checkin WHERE user_id=? "
        "AND day BETWEEN ? AND ? ORDER BY day",
        dates,
    ).fetchall()
    series = []
    for domain in DOMAINS:
        rows = [dict(r) for r in ratings if r["domain"] == domain.key]
        first, last = (rows[0], rows[-1]) if rows else (None, None)
        series.append(
            {
                "domain": domain,
                "first": first,
                "last": last,
                "count": len(rows),
                "delta": last["value"] - first["value"] if len(rows) > 1 else None,
            }
        )
    counts = dict.fromkeys(ACTION_STATES, 0)
    for r in conn.execute(
        "SELECT status,COUNT(*) n FROM personality_experiment WHERE user_id=? "
        "AND planned_day BETWEEN ? AND ? GROUP BY status",
        dates,
    ):
        counts[r["status"]] = r["n"]
    return {
        "days": len({r["day"] for r in ratings}),
        "marks": len(ratings),
        "series": series,
        "counts": counts,
    }


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.route("/cabinet/change-route", methods=["GET", "POST"])
    def change_route():
        if not g.user:
            return redirect(url_for("login"))
        uid, now = g.user["id"], today()
        conn = db()
        month = request.args.get("month", now.strftime("%Y-%m"))
        focus = request.args.get("focus", DOMAINS[0].key)
        if focus not in BY_KEY:
            abort(400)
        try:
            start, end = month_bounds(month, now)
        except ValueError:
            abort(400)
        error = None
        if request.method == "POST":
            action = request.form.get("action")
            stamp = datetime.now(UTC).isoformat()
            gid = request.form.get("goal", type=int)
            anchor = "goals"
            try:
                if action == "goal_create":
                    if request.form.get("consent") != "1":
                        raise ValueError
                    fields = goal_fields(request.form, now)
                    with conn:
                        conn.execute("BEGIN IMMEDIATE")
                        if (
                            conn.execute(
                                "SELECT COUNT(*) FROM change_goal WHERE user_id=?",
                                (uid,),
                            ).fetchone()[0]
                            >= 40
                        ):
                            raise ValueError
                        conn.execute(
                            "INSERT INTO change_goal(user_id,domain,title,reason,evidence,due,status,created,updated) "
                            "VALUES(?,?,?,?,?,?,'active',?,?)",
                            (uid, *fields, stamp, stamp),
                        )
                elif action in {"goal_edit", "goal_status", "goal_delete"}:
                    with conn:
                        conn.execute("BEGIN IMMEDIATE")
                        goal = owned_goal(conn, uid, gid)
                        if action == "goal_delete":
                            if request.form.get("confirm") != "1":
                                raise ValueError
                            conn.execute(
                                "DELETE FROM change_goal WHERE id=? AND user_id=?",
                                (gid, uid),
                            )
                        elif action == "goal_status":
                            status = request.form.get("status")
                            if status not in GOAL_STATES:
                                raise ValueError
                            if status in {"active", "paused"} and conn.execute(
                                "SELECT 1 FROM development_vector v JOIN change_goal other_goal ON other_goal.id=v.goal_id "
                                "WHERE v.user_id=? AND other_goal.user_id=? AND v.goal_id<>? "
                                "AND other_goal.status IN ('active','paused') "
                                "AND EXISTS (SELECT 1 FROM development_vector WHERE user_id=? AND goal_id=?)",
                                (uid, uid, gid, uid, gid),
                            ).fetchone():
                                raise ValueError
                            conn.execute(
                                "UPDATE change_goal SET status=?,updated=? WHERE id=? AND user_id=?",
                                (status, stamp, gid, uid),
                            )
                        else:
                            fields = goal_fields(request.form, now)
                            # Keep linked experiments in their original domains; no silently relabelled journal.
                            if (
                                fields[0] != goal["domain"]
                                and conn.execute(
                                    "SELECT 1 FROM change_goal_experiment WHERE goal_id=?",
                                    (gid,),
                                ).fetchone()
                            ):
                                raise ValueError
                            conn.execute(
                                "UPDATE change_goal SET domain=?,title=?,reason=?,evidence=?,due=?,updated=? "
                                "WHERE id=? AND user_id=?",
                                (*fields, stamp, gid, uid),
                            )
                elif action in {
                    "action_create",
                    "action_link",
                    "action_unlink",
                    "action_update",
                }:
                    with conn:
                        conn.execute("BEGIN IMMEDIATE")
                        goal = owned_goal(conn, uid, gid)
                        eid = request.form.get("experiment", type=int)
                        if action == "action_create":
                            if (
                                goal["status"] != "active"
                                or request.form.get("consent") != "1"
                            ):
                                raise ValueError
                            step = safe_note(
                                request.form.get("step"), 300, required=True
                            )
                            planned = experiment_day(
                                request.form.get("planned_day"), now
                            )
                            if (
                                conn.execute(
                                    "SELECT COUNT(*) FROM personality_experiment WHERE user_id=?",
                                    (uid,),
                                ).fetchone()[0]
                                >= 100
                            ):
                                raise ValueError
                            eid = conn.execute(
                                "INSERT INTO personality_experiment(user_id,domain,planned_day,step,created,updated) "
                                "VALUES(?,?,?,?,?,?)",
                                (uid, goal["domain"], planned, step, stamp, stamp),
                            ).lastrowid
                            conn.execute(
                                "INSERT INTO change_goal_experiment VALUES(?,?)",
                                (eid, gid),
                            )
                        elif action == "action_link":
                            if (
                                goal["status"] != "active"
                                or request.form.get("confirm") != "1"
                                or not eid
                            ):
                                raise ValueError
                            exists = conn.execute(
                                "SELECT 1 FROM personality_experiment WHERE id=? AND user_id=? AND domain=?",
                                (eid, uid, goal["domain"]),
                            ).fetchone()
                            if not exists:
                                abort(404)
                            if conn.execute(
                                "SELECT 1 FROM change_goal_experiment WHERE experiment_id=?",
                                (eid,),
                            ).fetchone():
                                raise ValueError
                            conn.execute(
                                "INSERT INTO change_goal_experiment VALUES(?,?)",
                                (eid, gid),
                            )
                        else:
                            row = conn.execute(
                                "SELECT e.id FROM personality_experiment e JOIN change_goal_experiment l "
                                "ON l.experiment_id=e.id WHERE e.user_id=? AND e.id=? AND l.goal_id=?",
                                (uid, eid, gid),
                            ).fetchone()
                            if not row:
                                abort(404)
                            if action == "action_unlink":
                                conn.execute(
                                    "DELETE FROM change_goal_experiment WHERE goal_id=? AND experiment_id=?",
                                    (gid, eid),
                                )
                            else:
                                status = request.form.get("status")
                                if status not in ACTION_STATES:
                                    raise ValueError
                                observation = safe_note(
                                    request.form.get("observation", ""), 400
                                )
                                conn.execute(
                                    "UPDATE personality_experiment SET status=?,observation=?,updated=? "
                                    "WHERE id=? AND user_id=?",
                                    (status, observation, stamp, eid, uid),
                                )
                elif action in {"review_save", "review_delete", "review_export"}:
                    anchor = "review"
                    if action == "review_save":
                        if request.form.get("consent") != "1":
                            raise ValueError
                        fields = [
                            safe_note(request.form.get(k, ""), 600)
                            for k in ("noticed", "learned", "next_step")
                        ]
                        if not any(fields):
                            raise ValueError
                        with conn:
                            conn.execute(
                                "INSERT INTO change_review VALUES(?,?,?,?,?,?) ON CONFLICT(user_id,month) DO UPDATE SET "
                                "noticed=excluded.noticed,learned=excluded.learned,next_step=excluded.next_step,updated=excluded.updated",
                                (uid, month, *fields, stamp),
                            )
                    elif action == "review_delete":
                        if request.form.get("confirm") != "1":
                            raise ValueError
                        with conn:
                            conn.execute(
                                "DELETE FROM change_review WHERE user_id=? AND month=?",
                                (uid, month),
                            )
                    else:
                        if request.form.get("confirm") != "1":
                            raise ValueError
                        snapshot = review_snapshot(conn, uid, start, end)
                        out = io.StringIO()
                        writer = csv.writer(out)
                        writer.writerow(
                            (
                                "month",
                                "domain",
                                "first_date",
                                "first_score",
                                "last_date",
                                "last_score",
                                "delta",
                                "observations",
                            )
                        )
                        for d in snapshot["series"]:
                            first, last = d["first"] or {}, d["last"] or {}
                            writer.writerow(
                                (
                                    month,
                                    d["domain"].key,
                                    first.get("day"),
                                    first.get("value"),
                                    last.get("day"),
                                    last.get("value"),
                                    d["delta"],
                                    d["count"],
                                )
                            )
                        writer.writerow(())
                        writer.writerow(("month", "planned", "tried", "skipped"))
                        writer.writerow(
                            (month, *(snapshot["counts"][k] for k in ACTION_STATES))
                        )
                        review = conn.execute(
                            "SELECT noticed,learned,next_step FROM change_review WHERE user_id=? AND month=?",
                            (uid, month),
                        ).fetchone()
                        if review:
                            writer.writerow(())
                            writer.writerow(("my_review", "value"))
                            for field in ("noticed", "learned", "next_step"):
                                writer.writerow((field, csv_cell(review[field])))
                        return Response(
                            out.getvalue(),
                            mimetype="text/csv",
                            headers={
                                "Content-Disposition": f"attachment; filename=monthly-review-{month}.csv"
                            },
                        )
                else:
                    abort(400)
            except ValueError:
                error = "Проверь данные, длину текста, подтверждение и лимит записей. Изменения не сохранены."
            if error is None:
                return redirect(
                    url_for("change_route", month=month, focus=focus, _anchor=anchor),
                    code=303,
                )
        goals = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM change_goal WHERE user_id=? ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'paused' THEN 1 ELSE 2 END,id DESC",
                (uid,),
            )
        ]
        for goal in goals:
            goal["actions"] = [
                dict(r)
                for r in conn.execute(
                    "SELECT e.id,e.planned_day,e.step,e.status,e.observation FROM personality_experiment e "
                    "JOIN change_goal_experiment l ON l.experiment_id=e.id WHERE e.user_id=? AND l.goal_id=? ORDER BY e.planned_day,e.id",
                    (uid, goal["id"]),
                )
            ]
            goal["available"] = [
                dict(r)
                for r in conn.execute(
                    "SELECT e.id,e.planned_day,e.step FROM personality_experiment e LEFT JOIN change_goal_experiment l "
                    "ON l.experiment_id=e.id WHERE e.user_id=? AND e.domain=? AND l.experiment_id IS NULL ORDER BY e.planned_day DESC",
                    (uid, goal["domain"]),
                )
            ]
        review = conn.execute(
            "SELECT * FROM change_review WHERE user_id=? AND month=?", (uid, month)
        ).fetchone()
        return render_template(
            "change_route.html",
            goals=goals,
            domains=DOMAINS,
            by_key=BY_KEY,
            focus=focus,
            states=GOAL_STATES,
            action_states=ACTION_STATES,
            month=month,
            now=now.isoformat(),
            now_month=now.strftime("%Y-%m"),
            min_day=(now - timedelta(days=365)).isoformat(),
            max_day=(now + timedelta(days=90)).isoformat(),
            snapshot=review_snapshot(conn, uid, start, end),
            review=review,
            error=error,
            start=start.isoformat(),
            end=end.isoformat(),
        ), 400 if error else 200
