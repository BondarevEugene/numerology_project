"""Visual projection of the birth-day numerology method, never an assessment."""
from __future__ import annotations

from datetime import date

from content import ARCHETYPES
from mind_logic import NODES_INFO
from numerology_bot.engine import calculate


def _reduction_steps(number: int) -> tuple[int, ...]:
    steps = [number]
    while steps[-1] > 9:
        steps.append(sum(int(digit) for digit in str(steps[-1])))
    return tuple(steps)


def portrait(birth: date) -> dict:
    """Single birth-day archetype and factual digit counts from the bot engine."""
    day_profile = calculate(birth)
    number = str(day_profile.archetype)
    digits = []
    for n in range(1, 10):
        key = str(n)
        count = day_profile.count(n)
        traditional = NODES_INFO[key]
        digits.append({
            "key": key, "count": count, "raw": key * count,
            "name": traditional["name"],
            "variants": tuple(
                {"label": label, "text": traditional[variant]}
                for variant, label in (
                    ("low", "Вариант «мало»"), ("mid", "Вариант «середина»"),
                    ("high", "Вариант «много»"),
                )
            ),
        })
    steps = _reduction_steps(birth.day)
    return {
        "number": number, "steps": steps,
        "addition": " → ".join(" + ".join(str(n)) + " = " + str(m)
                              for n, m in zip(steps, steps[1:])),
        "original": ARCHETYPES[number]["full_text"].strip(),
        "digits": digits, "working_numbers": day_profile.working_numbers,
    }


