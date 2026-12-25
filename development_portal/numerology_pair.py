"""A privacy-preserving comparison of two dates, using the existing legacy engine.

The report is a transient view: no partner information is written to the
portal database, session, Telegram, or an external service.
"""
from __future__ import annotations

import re
from datetime import date

# Existing conversation prompts from telegram_bot/numerology_bot/explorer.py.
# They are deliberately independent of the numerical result.
DIALOGUE = (
    ("01", "Общение",
     "Расскажите о недавнем недопонимании. Что каждый тогда услышал, а что хотел сказать?"),
    ("02", "Близость и границы",
     "Назовите по одному привычному способу сблизиться и по одному способу попросить пространство."),
    ("03", "Совместные планы",
     "Выберите одно общее дело. Запишите, кто начнёт, что значит «готово» и когда сверитесь."),
)

_DIGITS = "123456789"


def _display_date(value: str) -> str:
    """Redisplay only the bounded input format, rather than arbitrary POST data."""
    return value if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) else ""


def _count_symbols(matrix: dict, digit: str) -> int:
    """Count the symbol itself; an empty cell (or historical dash) counts zero."""
    return str(matrix.get(digit) or "").count(digit)


def compare_reports(first: dict, second: dict) -> dict:
    """Describe the literal two matrices, without compatibility metrics."""
    rows = []
    shared, first_only, second_only, absent = [], [], [], []
    for digit in _DIGITS:
        a = _count_symbols(first["matrix"], digit)
        b = _count_symbols(second["matrix"], digit)
        if a and b:
            shared.append(digit)
            state = "shared"
            description = "Есть в обеих" if a != b else "Одинаковая частота"
        elif a:
            first_only.append(digit)
            state, description = "first", "Только в первой"
        elif b:
            second_only.append(digit)
            state, description = "second", "Только во второй"
        else:
            absent.append(digit)
            state, description = "absent", "Нет в обеих"
        rows.append({
            "digit": digit, "first": a, "second": b,
            "state": state, "description": description,
        })
    return {
        "rows": rows, "shared": shared, "first_only": first_only,
        "second_only": second_only, "absent": absent,
    }


def calculate_comparison(first: date, second: date, report_maker=None) -> dict:
    """Keep both the full-date web portrait and day-based method distinct."""
    from mind_logic import sum_digits

    if report_maker is None:
        from hr_v82 import make_report
        report_maker = make_report

    # Keep the archived pair calculation; do not read its constant score.
    a, b = report_maker(first, second), report_maker(second)
    return {
        "first": a, "second": b,
        "first_day": sum_digits(first.day),
        "second_day": sum_digits(second.day),
        "pair_arcane": a["pair"],
        "first_full_sum": first.day + first.month + first.year,
        "second_full_sum": second.day + second.month + second.year,
        "first_day_raw": first.day, "second_day_raw": second.day,
        "comparison": compare_reports(a, b),
    }


def register(app, _db):
    """Register on the existing app: its auth middleware supplies CSRF and headers."""
    from flask import abort, render_template, request

    @app.route("/pair", methods=["GET", "POST"])
    def numerology_pair():
        if not app.config["SUITE_ENABLED"]:
            abort(404)

        first_date = second_date = ""
        error = result = None
        consent = False
        if request.method == "POST":
            from hr_v82 import parse_birth

            first_date = _display_date(request.form.get("first_date", ""))
            second_date = _display_date(request.form.get("second_date", ""))
            consent = request.form.get("consent") == "1"
            if not consent:
                error = "Подтверди, что у тебя есть согласие человека или обе даты вымышлены."
            else:
                try:
                    first = parse_birth(first_date)
                    second = parse_birth(second_date)
                except ValueError:
                    error = "Проверь обе даты: с 01.01.1900 по сегодняшний день."
                else:
                    result = calculate_comparison(first, second)

        return render_template(
            "numerology_pair.html", result=result, error=error,
            first_date=first_date, second_date=second_date, consent=consent,
            today=date.today().isoformat(), dialogue=DIALOGUE,
        ), 400 if error else 200
