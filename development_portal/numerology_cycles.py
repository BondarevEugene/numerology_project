"""Private civil calendar linked to the bot's existing symbolic personal year.

The bot's cycle.py is the single source of both the arithmetic and the copy.
The approved calendar extensions are arithmetic only, with the method's
source linked. The annual reflection copy is unchanged; the month/day
numbers have no imported or invented predictions.
"""

import calendar
import importlib.util
import re
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS numerology_observation (
    user_id INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    reading_id INTEGER NOT NULL REFERENCES numerology_reading(id) ON DELETE CASCADE,
    observed_on TEXT NOT NULL,
    note TEXT NOT NULL,
    updated TEXT NOT NULL,
    PRIMARY KEY(user_id,reading_id,observed_on)
);
CREATE INDEX IF NOT EXISTS numerology_observation_reading
    ON numerology_observation(reading_id);
"""
MAX_NOTES = 366
MAX_NOTE_LENGTH = 300
PERIOD_MIN = date(1900, 1, 1)
PERIOD_MAX = date(2100, 12, 31)
MONTHS = (
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
)
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")

# Explicit first-party file; avoids importing any Telegram dependencies or
# mutating sys.path. Container copies precisely this existing source.
_cycle_file = Path(__file__).resolve().parents[1] / "telegram_bot/numerology_bot/cycle.py"
_spec = importlib.util.spec_from_file_location("_numerology_shared_cycle", _cycle_file)
if _spec is None or _spec.loader is None:
    raise RuntimeError("Missing shared Numerology cycle source")
_cycle = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_cycle)
COPY = _cycle.COPY
personal_year = _cycle.personal_year
wheel_centres = _cycle.wheel_centres
calendar_cycles = _cycle.calendar_cycles
CALENDAR_METHOD_SOURCE = _cycle.CALENDAR_METHOD_SOURCE


def parse_date(value: str, minimum: date, maximum: date) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("invalid date")
    parsed = date.fromisoformat(value)
    if not minimum <= parsed <= maximum:
        raise ValueError("invalid date range")
    return parsed


def shift_month(day: date, shift: int) -> date | None:
    index = day.year * 12 + day.month - 1 + shift
    year, month = divmod(index, 12)
    if not PERIOD_MIN.year <= year <= PERIOD_MAX.year:
        return None
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def month_weeks(day: date) -> tuple[tuple[date | None, ...], ...]:
    return tuple(
        tuple(value if value.month == day.month else None for value in week)
        for week in calendar.Calendar().monthdatescalendar(day.year, day.month)
    )


def cycle_context(birth: date, period: date) -> dict:
    from math import cos, radians, sin
    year = period.year
    steps, month_steps, day_steps = calendar_cycles(birth, period)
    phase = steps[-1]
    # Same phase ordering and wheel angles as PDF/Telegram.
    wheel = []
    for index, angle in enumerate(wheel_centres(), 1):
        a = radians(angle)
        wheel.append({
            "number": index,
            "x": round(180 + 140 * cos(a), 2),
            "y": round(180 - 140 * sin(a), 2),
            "active": index == phase,
        })
    return {
        "phase": phase, "steps": steps, "year": year,
        "month_number": month_steps[-1], "day_number": day_steps[-1],
        "month_formula": f"{phase} + {period.month} = " + " → ".join(map(str, month_steps)),
        "day_formula": f"{month_steps[-1]} + {period.day} = " + " → ".join(map(str, day_steps)),
        "formula": f"{birth.day} + {birth.month} + {year} = " + " → ".join(map(str, steps)),
        "theme": COPY["ru"][5][phase - 1],
        "question": COPY["ru"][6][phase - 1],
        "method": COPY["ru"][3],
        "notice": COPY["ru"][4],
        "wheel": wheel, "source_url": CALENDAR_METHOD_SOURCE,
    }


def _owned_birth(conn: sqlite3.Connection, user_id: int, reading_id: int) -> str | None:
    row = conn.execute(
        "SELECT birth FROM numerology_reading WHERE id=? AND user_id=?",
        (reading_id, user_id),
    ).fetchone()
    return row[0] if row else None


def _note_rows(conn: sqlite3.Connection, user_id: int, reading_id: int, year: int) -> dict:
    return {
        row[0]: row[1]
        for row in conn.execute(
            "SELECT observed_on,note FROM numerology_observation "
            "WHERE user_id=? AND reading_id=? AND observed_on BETWEEN ? AND ? ORDER BY observed_on",
            (user_id, reading_id, f"{year:04d}-01-01", f"{year:04d}-12-31"),
        )
    }


def _checked_note(conn, user_id, reading_id, period, text, action, today):
    """Atomic owner-check and bounded write/delete; return human error if any."""
    if period > today:
        return "Личное наблюдение можно записать только сегодня или за прошедший день."
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if not _owned_birth(conn, user_id, reading_id):
            return "Этот сохранённый расчёт недоступен."
        if action == "delete":
            conn.execute(
                "DELETE FROM numerology_observation WHERE user_id=? AND reading_id=? AND observed_on=?",
                (user_id, reading_id, period.isoformat()),
            )
            return None
        text = text.strip()
        if not text or len(text) > MAX_NOTE_LENGTH or any(ord(c) < 32 and c not in "\r\n\t" for c in text):
            return f"Напиши наблюдение от 1 до {MAX_NOTE_LENGTH} символов."
        existing = conn.execute(
            "SELECT 1 FROM numerology_observation WHERE user_id=? AND reading_id=? AND observed_on=?",
            (user_id, reading_id, period.isoformat()),
        ).fetchone()
        if not existing:
            count = conn.execute(
                "SELECT COUNT(*) FROM numerology_observation WHERE user_id=?", (user_id,)
            ).fetchone()[0]
            if count >= MAX_NOTES:
                return f"В дневнике уже {MAX_NOTES} записей. Удали ненужную запись."
        conn.execute(
            "INSERT INTO numerology_observation(user_id,reading_id,observed_on,note,updated) "
            "VALUES(?,?,?,?,?) ON CONFLICT(user_id,reading_id,observed_on) "
            "DO UPDATE SET note=excluded.note,updated=excluded.updated",
            (user_id, reading_id, period.isoformat(), text, datetime.now(UTC).isoformat()),
        )
    return None


def register(app, db):
    """Called from create_app; use existing session, CSRF and DB provider."""
    from flask import abort, g, redirect, render_template, request, url_for

    if app.config["SUITE_ENABLED"]:
        with app.app_context():
            db().executescript(SCHEMA)

    @app.route("/cabinet/cycles", methods=["GET", "POST"])
    def cabinet_cycles():
        if not app.config["SUITE_ENABLED"]:
            abort(404)
        if not g.user:
            return redirect(url_for("login"))
        user_id = g.user["id"]
        today = datetime.now(UTC).date()
        # Reads saved dates only inside this authenticated profile.
        readings = db().execute(
            "SELECT id,birth FROM numerology_reading WHERE user_id=? ORDER BY id DESC LIMIT 50",
            (user_id,),
        ).fetchall()
        source = ""
        manual_birth = ""
        birth = None
        reading_id = None
        period = today
        error = None
        notice = None
        draft_note = None

        if request.method == "POST":
            action = request.form.get("action", "")
            if action not in {"preview", "save", "delete"}:
                abort(400)
            source = request.form.get("source", "")
            manual_birth = request.form.get("birth", "")
            if source == "manual":
                try:
                    birth = parse_date(manual_birth, PERIOD_MIN, today)
                except ValueError:
                    error = "Выбери корректную дату рождения."
            elif re.fullmatch(r"saved-[1-9][0-9]{0,17}", source or ""):
                reading_id = int(source.split("-", 1)[1])
                value = _owned_birth(db(), user_id, reading_id)
                if not value:
                    abort(404)
                manual_birth = ""
                try:
                    birth = parse_date(value, PERIOD_MIN, today)
                except ValueError:
                    error = "Дата в сохранённом расчёте некорректна."
            else:
                error = "Выбери сохранённый расчёт или введи дату вручную."

            try:
                period = parse_date(request.form.get("period", today.isoformat()), PERIOD_MIN, PERIOD_MAX)
            except ValueError:
                error = "Выбери дату календаря от 1900 до 2100 года."

            if action == "save":
                draft_note = request.form.get("note", "")[:MAX_NOTE_LENGTH]
            if not error and action != "preview":
                if reading_id is None:
                    error = "Чтобы сохранять наблюдения, сначала сам сохрани расчёт в кабинете."
                elif request.form.get("confirm") != "1":
                    error = "Подтверди действие с личной записью."
                else:
                    error = _checked_note(
                        db(), user_id, reading_id, period, request.form.get("note", ""), action, today
                    )
                    if not error:
                        notice = "Наблюдение сохранено." if action == "save" else "Наблюдение удалено."

        notes = _note_rows(db(), user_id, reading_id, period.year) if reading_id and birth else {}
        months = []
        for i, month in enumerate(MONTHS, 1):
            months.append({
                "title": month,
                "date": date(period.year, i, 1),
                "active": i == period.month,
                "notes": sum(1 for d in notes if int(d[5:7]) == i),
                "number": calendar_cycles(birth, date(period.year, i, 1))[1][-1] if birth else None,
            })

        return render_template(
            "numerology_cycles.html", readings=readings, source=source,
            day_numbers={cell.isoformat(): calendar_cycles(birth, cell)[2][-1]
                         for week in month_weeks(period) for cell in week if cell and birth},
            manual_birth=manual_birth if source == "manual" else "", reading_id=reading_id,
            today=today, period=period, month_name=MONTHS[period.month - 1],
            weekdays=WEEKDAYS, months=months, weeks=month_weeks(period),
            previous_month=shift_month(period, -1), next_month=shift_month(period, 1),
            previous_year=shift_month(period, -12), next_year=shift_month(period, 12),
            model=cycle_context(birth, period) if birth else None,
            notes=notes, note=draft_note if error and draft_note is not None else notes.get(period.isoformat(), ""),
            error=error, notice=notice,
        ), 400 if error else 200
