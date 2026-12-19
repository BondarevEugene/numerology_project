"""One reusable practice, with two fictional occupational contexts."""

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode


@dataclass(frozen=True)
class Case:
    key: str
    role: str
    label: str
    request: str
    facts: str
    examples: tuple[str, str, str]


CASES = {
    "support": Case(
        "support", "15-1232.00", "Техподдержка", "«У меня не открывается отчёт».",
        "Известно только, что отчёт нужен сегодня. Название файла и текст ошибки неизвестны.",
        (
            "Отчёт не открывается, нужен сегодня. Причина неизвестна.",
            "Какой отчёт открываете и что именно появляется вместо него?",
            "Уточню детали и подскажу следующий шаг. Пока не нужно заново создавать отчёт.",
        ),
    ),
    "design": Case(
        "design", "27-1024.00", "Дизайн", "«Нужен современный баннер».",
        "В пятницу публикуется анонс события. Канал публикации и формат пока неизвестны.",
        (
            "Нужен баннер для анонса к пятнице. Канал и формат не согласованы.",
            "Где будет размещён баннер и какое действие должен сделать читатель?",
            "После уточнения формата пришлю первый эскиз. До согласования не буду делать все размеры.",
        ),
    ),
}
TITLE = "Преврати расплывчатый запрос в ясную задачу"
PARTS = (
    ("fact", "Профессиональный навык", "Кратко опиши задачу", "Я отделил известные факты от предположений."),
    ("question", "Гибкий навык", "Задай один уточняющий вопрос", "Ответ на вопрос изменит мой следующий шаг."),
    ("reply", "Ценности", "Объясни человеку, что будет дальше", "Я не обвиняю человека и не обещаю того, чего не знаю."),
)


def case_url(key):
    return "/practice?" + urlencode({"case": key})


def parse_attempt(fields):
    answers = tuple(fields.get(key, [""])[0].strip() for key, *_ in PARTS)
    if any(not 8 <= len(value) <= 600 for value in answers):
        return answers, "Заполни все три ответа: от 8 до 600 символов в каждом."
    if set(fields.get("check", ())) != {key for key, *_ in PARTS}:
        return answers, "Перед сохранением пройди три пункта самопроверки."
    return answers, ""


def exercise_page(case, answers=(), error="", latest=None):
    nav = "".join(
        f'<li{" aria-current=page" if key == case.key else ""}>'
        f'<a href="{case_url(key)}">{item.label}</a></li>'
        for key, item in CASES.items()
    )
    result = ""
    if latest:
        saved = "".join(
            f'<dt>{prompt}</dt><dd>{escape(answer)}</dd>'
            for (_, _, prompt, _), answer in zip(PARTS, latest.answers, strict=True)
        )
        result = (
            '<section id="practice-result" tabindex="-1" class="panel" aria-labelledby="practice-saved">'
            '<p class="eyebrow">РЕЗУЛЬТАТ ПРАКТИКИ</p><h2 id="practice-saved">Попытка сохранена</h2>'
            f'<dl class="practice-record">{saved}</dl>'
            '<p class="muted">Это запись практики и твоя самопроверка, не оценка уровня навыка.</p>'
            '<a href="/history">Открыть журнал</a></section>'
        )
    body = []
    for i, (key, line, prompt, criterion) in enumerate(PARTS):
        value = answers[i] if i < len(answers) else ""
        body.append(
            '<section class="practice-step">'
            f'<p class="eyebrow">{line}</p><label for="{key}"><strong>{prompt}</strong></label>'
            f'<textarea id="{key}" name="{key}" rows="3" minlength="8" maxlength="600" required>'
            f'{escape(value)}</textarea><p class="muted practice-criterion">{criterion}</p></section>'
        )
    checkboxes = "".join(
        f'<label class="skill"><input type="checkbox" name="check" value="{key}" required>{criterion}</label>'
        for key, _, _, criterion in PARTS
    )
    samples = "".join(f"<li>{escape(sample)}</li>" for sample in case.examples)
    alert = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    return (
        '<p class="eyebrow">МОЙ МАРШРУТ / ПРАКТИКА</p>'
        f'<h1>{TITLE}</h1><nav aria-label="Контексты упражнения"><ul class="practice-contexts">{nav}</ul></nav>'
        f'{result}<section class="practice-brief"><p class="eyebrow">{case.label.upper()}</p>'
        f'<h2>{escape(case.request)}</h2><p>{escape(case.facts)}</p></section>'
        '<p>Используй вымышленный пример, не добавляй имена, номера и данные клиентов.</p>'
        f'<details><summary>Посмотреть пример ответа</summary><ol>{samples}</ol></details>'
        f'<form class="practice-form" method="post" action="{case_url(case.key)}">{alert}'
        f'{"".join(body)}<fieldset><legend>Самопроверка</legend>{checkboxes}</fieldset>'
        '<p class="muted">Сохраняется в локальном журнале. Автоматической оценки ответа нет.</p>'
        '<button>Сохранить попытку</button></form>'
    )
