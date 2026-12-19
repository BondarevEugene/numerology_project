"""Date arithmetic from the original Genesis project, with no IO or user storage."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

INPUT = re.compile(r"([0-9]{1,2})([./-])([0-9]{1,2})\2([0-9]{4})")
EARLIEST = date(1900, 1, 1)


def parse_birth_date(text: str, *, today: date) -> date:
    match = INPUT.fullmatch(text.strip()) if len(text) <= 32 else None
    if match is None:
        raise ValueError("Напиши дату в формате ДД.ММ.ГГГГ, например 14.09.1992.")
    day, _, month, year = match.groups()
    try:
        birth = date(int(year), int(month), int(day))
    except ValueError:
        raise ValueError("Такой даты в календаре нет. Проверь день, месяц и год.") from None
    if not EARLIEST <= birth <= today:
        raise ValueError("Дата должна быть не раньше 01.01.1900 и не позже сегодняшнего дня.")
    return birth


def digit_sum(value: int | str) -> int:
    return sum(map(int, str(value)))


def digit_root(value: int) -> int:
    while value > 9:
        value = digit_sum(value)
    return value


@dataclass(frozen=True, slots=True)
class Profile:
    birth: date
    archetype: int
    working_numbers: tuple[int, int, int, int]
    counts: tuple[int, ...]

    def count(self, number: int) -> int:
        return self.counts[number - 1]

    def line(self, *numbers: int) -> int:
        return sum(self.count(number) for number in numbers)

    @property
    def temperament(self) -> str:
        value = self.count(2)
        return "outward" if value >= 3 else "inward" if value <= 1 else "balanced"

    @property
    def vector(self) -> str:
        diff = self.line(1, 4, 7) - self.line(3, 6, 9)
        return "ambition" if diff > 2 else "stability" if diff < -2 else "balance"

    @property
    def relationships(self) -> str:
        value = self.line(2, 5, 8)
        return "together" if value >= 5 else "autonomy" if value <= 1 else "both"

    @property
    def self_expression(self) -> str:
        value = self.line(1, 2, 3)
        return "visible" if value > 6 else "quiet" if value < 3 else "steady"

    @property
    def priorities(self) -> str:
        diff = self.line(1, 5, 9) - self.line(3, 5, 7)
        return "ideas" if diff > 2 else "practical" if diff < -2 else "both"


def calculate(birth: date) -> Profile:
    base = f"{birth.day:02d}{birth.month:02d}{birth.year:04d}"
    n1 = digit_sum(base)
    n2 = digit_sum(n1)
    n3 = abs(n1 - 2 * int(str(birth.day)[0]))
    n4 = digit_sum(n3)
    working = (n1, n2, n3, n4)
    digits = base + "".join(map(str, working))
    # The legacy calculator rendered empty cells as '-', then the interpreter
    # used len('-') == 1. Work with raw integer counts so empty truly means zero.
    return Profile(birth, digit_root(birth.day + birth.month + birth.year), working,
                   tuple(digits.count(str(number)) for number in range(1, 10)))
