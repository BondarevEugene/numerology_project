"""Visual projection of the two existing numerology methods, never an assessment."""
from __future__ import annotations

from datetime import date

from content import ARCHETYPES
from mind_logic import NODES_INFO, calculate_full_matrix_logic, sum_digits
from numerology_bot.engine import calculate


def _reduction_steps(number: int) -> tuple[int, ...]:
    steps = [number]
    while steps[-1] > 9:
        steps.append(sum(int(digit) for digit in str(steps[-1])))
    return tuple(steps)


def portrait(birth: date, report: dict) -> dict:
    """Calculate both methods through existing engines and show the arithmetic."""
    if not isinstance(birth, date):
        raise TypeError("birth date required")
    full_base = birth.day + birth.month + birth.year
    legacy_number = str(sum_digits(full_base))
    day_profile = calculate(birth)
    day_number = str(day_profile.archetype)
    if legacy_number != report.get("number"):
        raise ValueError("legacy result disagrees with original formula")
    matrix = report["matrix"]
    digits = []
    for n in range(1, 10):
        key = str(n)
        raw = matrix.get(key) or ""
        if any(c != key for c in raw):
            raise ValueError("invalid matrix digit")
        traditional = NODES_INFO[key]
        digits.append(
            {
                "key": key,
                "count": len(raw),
                "raw": raw,
                "bot_count": day_profile.count(n),
                "name": traditional["name"],
                "variants": tuple(
                    {"label": label, "text": traditional[variant]}
                    for variant, label in (
                        ("low", "Вариант «мало»"),
                        ("mid", "Вариант «середина»"),
                        ("high", "Вариант «много»"),
                    )
                ),
            }
        )
    return {
        "methods": (
            {
                "label": "Полная дата · архив портала",
                "number": legacy_number,
                "addition": f"{birth.day} + {birth.month} + {birth.year} = {full_base}",
                "steps": _reduction_steps(full_base),
                "title": ARCHETYPES[legacy_number]["title"].strip("᚛᚜ "),
                "text": ARCHETYPES[legacy_number]["full_text"].strip(),
            },
            {
                "label": "День рождения · формула бота",
                "number": day_number,
                "addition": str(birth.day),
                "steps": _reduction_steps(birth.day),
                "title": ARCHETYPES[day_number]["title"].strip("᚛᚜ "),
                "text": ARCHETYPES[day_number]["full_text"].strip(),
            },
        ),
        "digits": digits,
        "same_matrix": all(row["count"] == row["bot_count"] for row in digits),
        "working_numbers": day_profile.working_numbers,
    }


def make_legacy_projection(birth: date) -> dict:
    """Convenience for offline tests of the unchanged source data."""
    matrix, *_ = calculate_full_matrix_logic(birth.day, birth.month, birth.year)
    return {
        "number": str(sum_digits(birth.day + birth.month + birth.year)),
        "matrix": {key: value if value != "-" else "" for key, value in matrix.items()},
    }
