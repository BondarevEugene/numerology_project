"""Symbolic numerology convention for the printable yearly reflection."""
from datetime import UTC, date, datetime

COPY = {
    "ru": (
        "СИМВОЛИЧЕСКИЙ ЦИКЛ", "Личный год", "ТЕМА ДЛЯ РАЗМЫШЛЕНИЯ",
        "Сложи день и месяц рождения с календарным годом отчёта (UTC). Повторяй сложение цифр суммы до одной цифры.",
        "Это повод для размышления, не прогноз и не измерение биоритмов.",
        ("Начало", "Сотрудничество", "Самовыражение", "Опора", "Проба нового",
         "Забота", "Переосмысление", "Ресурсы", "Завершение"),
        ("Что можно начать с одного небольшого шага?",
         "Кого стоит позвать к обсуждению до того, как принять решение?",
         "Какую мысль стоит выразить яснее и кому?",
         "Какой простой порядок облегчит регулярное дело?",
         "Какой новый подход можно попробовать без большого риска?",
         "Где забота о другом не требует отказываться от своих границ?",
         "Какое решение стоит пересмотреть после паузы?",
         "Чему стоит отдать больше времени, а от чего отказаться?",
         "Что пора закончить или осознанно оставить?"),
    ),
    "uk": (
        "СИМВОЛІЧНИЙ ЦИКЛ", "Особистий рік", "ТЕМА ДЛЯ РОЗДУМІВ",
        "Додай день і місяць народження до календарного року звіту (UTC). Повторюй додавання цифр суми до однієї цифри.",
        "Це привід для роздумів, не прогноз і не вимірювання біоритмів.",
        ("Початок", "Співпраця", "Самовираження", "Опора", "Новий досвід",
         "Турбота", "Переосмислення", "Ресурси", "Завершення"),
        ("Що можна почати з одного невеликого кроку?",
         "Кого варто запросити до обговорення, перш ніж ухвалити рішення?",
         "Яку думку варто висловити ясніше й кому?",
         "Який простий порядок полегшить регулярну справу?",
         "Який новий підхід можна випробувати без великого ризику?",
         "Де турбота про іншого не вимагає відмовлятися від своїх меж?",
         "Яке рішення варто переглянути після паузи?",
         "Чому варто приділити більше часу, а від чого відмовитися?",
         "Що час завершити або свідомо залишити?"),
    ),
    "en": (
        "SYMBOLIC CYCLE", "Personal year", "REFLECTION PROMPT",
        "Add your birth day and month to the report's calendar year (UTC). Keep adding the digits of the result until one digit remains.",
        "A prompt for reflection, not a prediction or a measurement of biorhythms.",
        ("Beginning", "Cooperation", "Expression", "Foundations", "Experimenting",
         "Care", "Rethinking", "Resources", "Completion"),
        ("What could you begin with one small step?",
         "Who should be part of the discussion before you decide?",
         "Which idea could you express more clearly, and to whom?",
         "What simple routine would make a regular task easier?",
         "What new approach could you try without taking a big risk?",
         "How can you care for someone without giving up your boundaries?",
         "Which decision deserves a fresh look after a break?",
         "What deserves more of your time, and what could you let go?",
         "What is ready to finish or deliberately leave behind?"),
    ),
}


def personal_year(birth: date, report_year: int | None = None) -> tuple[int, tuple[int, ...]]:
    year = report_year if report_year is not None else datetime.now(UTC).year
    if type(year) is not int or not 1 <= year <= 9999:
        raise ValueError("Invalid report year")
    sums = [birth.day + birth.month + year]
    while sums[-1] >= 10:
        sums.append(sum(map(int, str(sums[-1]))))
    return year, tuple(sums)



def wheel_centres() -> tuple[int, ...]:
    """Shared PDF/Telegram wheel ordering; phase 1 starts at twelve o’clock."""
    return tuple(90 - phase * 40 for phase in range(9))


# Arithmetic only, explicitly distinguished from the approved yearly copy.
# The calendar-cycle convention is documented by Hans Decoz; no forecast
# or month/day interpretation from the source is included or fetched at runtime.
CALENDAR_METHOD_SOURCE = "https://www.worldnumerology.com/do-your-own-reading/"


def _single_digit_steps(value: int) -> tuple[int, ...]:
    steps = [value]
    while steps[-1] >= 10:
        steps.append(sum(map(int, str(steps[-1]))))
    return tuple(steps)


def calendar_cycles(birth: date, period: date) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
    """Add a civil month to the personal year and a civil day to that month.

    Uses the existing personal_year() for the first reduction unchanged.
    Returns the full arithmetic chain for each symbolic number (1–9).
    Callers explicitly select the date or use the current UTC date.
    """
    if not isinstance(period, date):
        raise TypeError("Invalid calendar period")
    _, year = personal_year(birth, period.year)
    month = _single_digit_steps(year[-1] + period.month)
    day = _single_digit_steps(month[-1] + period.day)
    return year, month, day
