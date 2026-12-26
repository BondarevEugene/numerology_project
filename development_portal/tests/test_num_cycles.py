"""Tests for the actual registered calendar route and the shared arithmetic."""

import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

import pytest

from app import create_app
from numerology_cycles import (
    CALENDAR_METHOD_SOURCE,
    calendar_cycles,
    cycle_context,
    month_weeks,
    personal_year,
    shift_month,
)

ROOT = Path(__file__).resolve().parents[2]
# Verify the site uses exactly the bot's source, not a translated formula.
sys.path.insert(0, str(ROOT / "telegram_bot"))
from numerology_bot import cycle as bot_cycle  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-only-cycle-key-" + "s" * 35,
        "PILOT_CODE": "test-only-cycle-invite",
        "SESSION_COOKIE_SECURE": False,
        "DATABASE": str(tmp_path / "calendar.sqlite3"),
        "SUITE_ENABLED": True,
    })


def csrf(response):
    match = re.search(rb'name="csrf" value="([^"]+)"', response.data)
    assert match
    return match.group(1).decode()


def login(client, name):
    response = client.post("/register", data={
        "csrf": csrf(client.get("/register")),
        "login": name,
        "password": "cycle-test-password-123",
        "invite": "test-only-cycle-invite",
    })
    assert response.status_code == 303


def add_saved_date(app, name, birth):
    # Fixture insertion mirrors the existing consented reading record.
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        uid = conn.execute("SELECT id FROM account WHERE login=?", (name,)).fetchone()[0]
        reading = conn.execute(
            "INSERT INTO numerology_reading(user_id,birth,saved) VALUES(?,?,?)",
            (uid, birth, "fixture"),
        ).lastrowid
    return reading


def submit(client, **fields):
    fields["csrf"] = csrf(client.get("/cabinet/cycles"))
    return client.post("/cabinet/cycles", data=fields)


def test_shared_calendar_source_and_examples():
    birth, period = date(1990, 5, 15), date(2026, 2, 3)
    # Published example: 2046 -> 12 -> 3, February -> 5, day three -> 8.
    assert calendar_cycles(birth, period) == ((2046, 12, 3), (5,), (8,))
    for year in (1900, 2024, 2026, 2099, 2100):
        for month in range(1, 13):
            period = date(year, month, 28)
            annual, monthly, daily = calendar_cycles(birth, period)
            assert annual == personal_year(birth, year)[1]
            assert (annual, monthly, daily) == bot_cycle.calendar_cycles(birth, period)
            assert all(1 <= number <= 9 for number in (annual[-1], monthly[-1], daily[-1]))
    model = cycle_context(birth, date(2026, 2, 3))
    assert model["theme"] == bot_cycle.COPY["ru"][5][2]
    assert model["question"] == bot_cycle.COPY["ru"][6][2]
    assert model["source_url"] == CALENDAR_METHOD_SOURCE
    assert len(model["wheel"]) == 9 and sum(node["active"] for node in model["wheel"]) == 1


def test_calendar_bounds_and_leap_day():
    assert shift_month(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert shift_month(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert shift_month(date(1900, 1, 1), -1) is None
    assert shift_month(date(2100, 12, 31), 1) is None
    assert sum(cell is not None for week in month_weeks(date(2024, 2, 3)) for cell in week) == 29
    assert sum(cell is not None for week in month_weeks(date(2100, 2, 3)) for cell in week) == 28


def test_private_calendar_and_observations(app):
    first, second, guest = app.test_client(), app.test_client(), app.test_client()
    assert guest.get("/cabinet/cycles").status_code == 302
    assert guest.post("/cabinet/cycles").status_code == 400  # existing CSRF gate
    login(first, "first")
    login(second, "second")
    saved = add_saved_date(app, "first", "1990-05-15")
    add_saved_date(app, "second", "1987-02-04")
    blank = first.get("/cabinet/cycles")
    assert blank.status_code == 200
    assert "Открыть календарь" in blank.text and "Мой личный цикл" in blank.text
    assert 'id="nc-calculated"' not in blank.text
    assert "1987-02-04" not in blank.text
    assert blank.headers["Cache-Control"] == "no-store"
    assert second.post("/cabinet/cycles", data={
        "csrf": csrf(second.get("/cabinet/cycles")),
        "action": "preview", "source": f"saved-{saved}", "period":"2024-02-29",
    }).status_code == 404
    fields = {"source": f"saved-{saved}", "period": "2024-02-29"}
    preview = submit(first, action="preview", **fields)
    assert preview.status_code == 200
    assert "Февраль 2024" in preview.text and "2024-02-29" in preview.text
    assert "Числа месяца и дня" in preview.text
    assert "Hans Decoz" in preview.text
    assert "Дата в сохранённом расчёте" not in preview.text
    assert submit(first, action="save", note="НЕ СОХРАНЯТЬ", **fields).status_code == 400
    result = submit(first, action="save", note="<script>моё наблюдение</script>", confirm="1", **fields)
    assert result.status_code == 200
    assert "Наблюдение сохранено." in result.text
    assert "&lt;script&gt;моё наблюдение&lt;/script&gt;" in result.text
    assert "<script>моё наблюдение" not in result.text
    assert "моё наблюдение" not in second.get("/cabinet/cycles").text

    # Same date is an update, not an unbounded sequence of POST entries.
    assert submit(first, action="save", note="Снова обдумал", confirm="1", **fields).status_code == 200
    assert submit(first, action="save", note="x" * 301, confirm="1", **fields).status_code == 400
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        assert conn.execute("SELECT note FROM numerology_observation").fetchall() == [("Снова обдумал",)]
    assert submit(first, action="delete", **fields, confirm="1").status_code == 200
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        assert conn.execute("SELECT COUNT(*) FROM numerology_observation").fetchone()[0] == 0


def test_manual_preview_and_cascade(app):
    owner = app.test_client()
    login(owner, "owner")
    manual = submit(owner, action="preview", source="manual", birth="1990-05-15", period="2026-02-03")
    assert manual.status_code == 200
    assert "15 + 5 + 2026 = 2046" in manual.text
    assert "5 + 3 = 8" in manual.text
    assert "При ручном вводе дневник не сохраняется" in manual.text
    assert submit(
        owner, action="save", source="manual", birth="1990-05-15",
        period="2024-02-03", note="test", confirm="1",
    ).status_code == 400
    assert submit(owner, action="preview", source="manual", birth="1990-02-30", period="2024-02-03").status_code == 400
    assert submit(owner, action="preview", source="manual", birth="1990-05-15", period="2200-01-01").status_code == 400
    rid = add_saved_date(app, "owner", "1990-05-15")
    assert submit(owner, action="save", source=f"saved-{rid}", period="2100-01-01", note="future", confirm="1").status_code == 400
    assert submit(owner, action="save", source=f"saved-{rid}", period="2024-02-03", note="valid", confirm="1").status_code == 200
    # Reading deletion must also remove its attached observation.
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("DELETE FROM numerology_reading WHERE id=?", (rid,))
        assert conn.execute("SELECT COUNT(*) FROM numerology_observation").fetchone()[0] == 0
