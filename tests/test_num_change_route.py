"""Goals share the existing experiment journal; review and publication stay private."""

import re
import sqlite3
from datetime import timedelta
from io import BytesIO

from app import create_app
from personality_lab import today
from pypdf import PdfReader


def token(client, path):
    return re.search(rb'name="csrf" value="([^"]+)"', client.get(path).data)[1].decode()


def register(client, login):
    assert (
        client.post(
            "/register",
            data={
                "csrf": token(client, "/register"),
                "login": login,
                "password": "long-test-route-password",
                "invite": "test-change-invite",
            },
        ).status_code
        == 303
    )


def test_goal_experiment_review_and_private_book(tmp_path):
    path = "/cabinet/change-route"
    dbpath = tmp_path / "route.sqlite"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "route-test-" + "x" * 32,
            "PILOT_CODE": "test-change-invite",
            "DATABASE": str(dbpath),
            "SUITE_ENABLED": True,
            "SESSION_COOKIE_SECURE": False,
        }
    )
    owner, other = app.test_client(), app.test_client()
    assert owner.get(path).status_code == 302
    register(owner, "route-owner")
    register(other, "route-other")
    assert "Маршрут изменений" in owner.get("/cabinet").text
    csrf = token(owner, path)
    othercsrf = token(other, path)
    now = today()
    day = now.isoformat()
    month = now.strftime("%Y-%m")
    payload = {
        "csrf": csrf,
        "action": "goal_create",
        "domain": "learning",
        "title": "Личная цель",
        "reason": "Учу новое",
        "evidence": "Закончу свой пример",
        "consent": "1",
    }
    assert owner.post(path, data=payload).status_code == 303
    assert owner.post(path, data={**payload, "consent": "0"}).status_code == 400
    with sqlite3.connect(dbpath) as conn:
        goal = conn.execute("SELECT id FROM change_goal").fetchone()[0]
        uid = conn.execute("SELECT user_id FROM change_goal").fetchone()[0]
    assert "Личная цель" in owner.get(path).text
    assert "Личная цель" not in other.get(path).text
    assert (
        other.post(
            path,
            data={
                "csrf": othercsrf,
                "goal": goal,
                "action": "goal_status",
                "status": "completed",
            },
        ).status_code
        == 404
    )
    assert (
        owner.post(
            path,
            data={
                "csrf": csrf,
                "goal": goal,
                "action": "action_create",
                "planned_day": day,
                "step": "Личное действие",
                "consent": "1",
            },
        ).status_code
        == 303
    )
    with sqlite3.connect(dbpath) as conn:
        eid = conn.execute(
            "SELECT id FROM personality_experiment WHERE user_id=?", (uid,)
        ).fetchone()[0]
        assert (
            conn.execute("SELECT COUNT(*) FROM change_goal_experiment").fetchone()[0]
            == 1
        )
    assert "Личное действие" in owner.get("/cabinet/personality-lab").text
    assert (
        other.post(
            path,
            data={
                "csrf": othercsrf,
                "goal": goal,
                "experiment": eid,
                "action": "action_update",
                "status": "tried",
                "observation": "attack",
            },
        ).status_code
        == 404
    )
    assert (
        owner.post(
            path,
            data={
                "csrf": csrf,
                "goal": goal,
                "experiment": eid,
                "action": "action_update",
                "status": "tried",
                "observation": "Собственный опыт",
            },
        ).status_code
        == 303
    )
    assert "Собственный опыт" in owner.get("/cabinet/personality-lab").text
    # A linked experiment is not duplicated and remains editable in the laboratory.
    assert (
        owner.post(
            path,
            data={
                "csrf": csrf,
                "goal": goal,
                "experiment": eid,
                "action": "action_link",
                "confirm": "1",
            },
        ).status_code
        == 400
    )
    assert (
        owner.post(
            path,
            data={**payload, "action": "goal_edit", "goal": goal, "domain": "rest"},
        ).status_code
        == 400
    )
    assert (
        owner.post(
            path,
            data={
                "csrf": csrf,
                "goal": goal,
                "action": "goal_status",
                "status": "paused",
            },
        ).status_code
        == 303
    )
    assert (
        owner.post(
            path,
            data={
                "csrf": csrf,
                "goal": goal,
                "action": "action_create",
                "planned_day": day,
                "step": "Не добавлять",
                "consent": "1",
            },
        ).status_code
        == 400
    )
    # Date bounds, zero is a real observation, no fabricated missing data.
    lab = "/cabinet/personality-lab"
    assert (
        owner.post(
            lab,
            data={
                "csrf": token(owner, lab),
                "action": "save",
                "day": day,
                "rating_learning": "0",
                "consent": "1",
            },
        ).status_code
        == 303
    )
    assert (
        owner.post(
            path,
            data={
                "csrf": csrf,
                "action": "review_save",
                "consent": "1",
                "noticed": "=Личный вывод",
                "learned": "Новый опыт",
                "next_step": "Будущий шаг",
            },
        ).status_code
        == 303
    )
    assert "Личный вывод" in owner.get(path).text
    assert "Личный вывод" not in other.get(path).text
    assert owner.get(path + "?month=1900-01").status_code == 400
    exported = owner.post(
        path, data={"csrf": csrf, "action": "review_export", "confirm": "1"}
    )
    assert exported.status_code == 200 and exported.mimetype == "text/csv"
    assert "'=Личный вывод" in exported.text
    assert f"{month},learning,{day},0,{day},0,,1" in exported.text
    assert (
        "Личный вывод"
        not in other.post(
            path, data={"csrf": othercsrf, "action": "review_export", "confirm": "1"}
        ).text
    )
    book = "/cabinet/development-book"
    btoken = token(owner, book)
    pdf = owner.post(
        book,
        data={"csrf": btoken, "section": "change_route", "days": "30", "consent": "1"},
    )
    assert pdf.status_code == 200 and pdf.mimetype == "application/pdf"
    content = "\n".join(
        page.extract_text() for page in PdfReader(BytesIO(pdf.data)).pages
    )
    assert "Личный вывод" in content and "Личная цель" in content
    assert "Собственный опыт" not in content  # Experiments are separately selected.
    pdf = owner.post(
        book, data={"csrf": btoken, "section": "checkins", "days": "30", "consent": "1"}
    )
    assert "Личный вывод" not in "\n".join(
        p.extract_text() for p in PdfReader(BytesIO(pdf.data)).pages
    )
    assert (
        owner.post(
            path,
            data={"csrf": csrf, "goal": goal, "action": "goal_delete", "confirm": "1"},
        ).status_code
        == 303
    )
    assert "Личная цель" not in owner.get(path).text
    assert "Личное действие" in owner.get(lab).text
    assert (
        owner.post(
            path, data={"csrf": csrf, "action": "review_delete", "confirm": "1"}
        ).status_code
        == 303
    )
    assert "Личный вывод" not in owner.get(path).text


def test_month_bounds_and_partial_data():
    from change_route import month_bounds
    from datetime import date
    import pytest

    now = today()
    start, end = month_bounds(now.strftime("%Y-%m"), now)
    assert start.day == 1 and end == now
    with pytest.raises(ValueError):
        month_bounds((now + timedelta(days=32)).strftime("%Y-%m"), now)
    assert month_bounds("2024-02", date(2025, 1, 1))[1] == date(2024, 2, 29)
