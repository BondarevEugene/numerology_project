"""One reusable practice, with two fictional occupational contexts."""

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

from .chapters import EXERCISES
from .i18n import tr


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
ROUTE_CASES = {
    "support-transfer": Case(
        "support-transfer", "15-1232.00", "Новый запрос",
        "«Принтер перестал печатать».",
        "Документ нужен до обеда. Пока неизвестно, печатаются ли другие документы.",
        (),
    ),
    "support-diagnostics": Case(
        "support-diagnostics", "15-1232.00", "Диагностика",
        "«Общая папка больше не открывается».",
        "Проблему описал один человек. Пока неизвестно, видят ли папку коллеги.",
        (),
    ),
    "support-communication": Case(
        "support-communication", "15-1232.00", "Общение",
        "«Когда вы наконец почините отчёт?»",
        "Запрос принят, но причина пока неизвестна и срок не подтверждён.",
        (),
    ),
}
CHAPTER_PROMPTS = {row[0]: row[4:] for row in EXERCISES}
ROUTE_CASES.update({
    key: Case(key, "15-1232.00", title, request, facts, ())
    for key, title, request, facts, *_ in EXERCISES
})
CASES.update(ROUTE_CASES)

TITLE = "Преврати расплывчатый запрос в ясную задачу"
PARTS = (
    ("fact", "Профессиональный навык", "Кратко опиши задачу", "Я отделил известные факты от предположений."),
    ("question", "Гибкий навык", "Задай один уточняющий вопрос", "Ответ на вопрос изменит мой следующий шаг."),
    ("reply", "Ценности", "Объясни человеку, что будет дальше", "Я не обвиняю человека и не обещаю того, чего не знаю."),
)


CHAPTER_CRITERIA = (
    "Мой план опирается на известные факты.",
    "Из моего сообщения понятно, что делать дальше.",
    "Я не скрываю неопределённость и учитываю других людей.",
)


def case_parts(case):
    if case.key not in CHAPTER_PROMPTS:
        return PARTS
    return tuple(
        (key, label, prompt, criterion)
        for (key, label, *_), prompt, criterion in
        zip(PARTS, CHAPTER_PROMPTS[case.key], CHAPTER_CRITERIA, strict=True)
    )


def case_url(key):
    return "/practice?" + urlencode({"case": key})


def parse_attempt(fields):
    answers = tuple(fields.get(key, [""])[0].strip() for key, *_ in PARTS)
    if any(not 8 <= len(value) <= 600 for value in answers):
        return answers, f"{tr('Заполни все три ответа: от 8 до 600 символов в каждом.')}"
    if set(fields.get("check", ())) != {key for key, *_ in PARTS}:
        return answers, f"{tr('Перед сохранением пройди три пункта самопроверки.')}"
    return answers, ""


def exercise_page(case, answers=(), error="", latest=None, route_outcome=None):
    parts = case_parts(case)
    title = case.label if case.key in CHAPTER_PROMPTS else TITLE
    nav = "".join(
        f'<li{" aria-current=page" if key == case.key else ""}>'
        f'<a href="{case_url(key)}">{tr(item.label)}</a></li>'
        for key, item in CASES.items() if key not in ROUTE_CASES or key == case.key
    )
    result = ""
    if latest:
        saved = "".join(
            f'<dt>{tr(prompt)}</dt><dd>{escape(answer)}</dd>'
            for (_, _, prompt, _), answer in zip(parts, latest.answers, strict=True)
        )
        result = (
            '<section id="practice-result" tabindex="-1" class="panel" aria-labelledby="practice-saved">'
            f'<p class="eyebrow">{tr('РЕЗУЛЬТАТ ПРАКТИКИ')}</p><h2 id="practice-saved">{tr('Попытка сохранена')}</h2>'
            f'<dl class="practice-record">{saved}</dl>'
            f'<p class="muted">{tr('Это запись практики и твоя самопроверка, не оценка уровня навыка.')}</p>'
            + (f'<p class="chapter-milestone"><span aria-hidden="true">◇</span>{tr(route_outcome)}</p>'
               if route_outcome else "")
            + f'<a href="/history">{tr('Открыть журнал')}</a>'
            + (f' <a class="route-cta" href="/route">{tr("Вернуться к личному маршруту")}</a>'
               if case.role == "15-1232.00" else "") + '</section>'
        )
    body = []
    for i, (key, line, prompt, criterion) in enumerate(parts):
        value = answers[i] if i < len(answers) else ""
        body.append(
            '<section class="practice-step">'
            f'<p class="eyebrow">{tr(line)}</p><label for="{key}"><strong>{tr(prompt)}</strong></label>'
            f'<textarea id="{key}" name="{key}" rows="3" minlength="8" maxlength="600" required>'
            f'{escape(value)}</textarea><p class="muted practice-criterion">{tr(criterion)}</p></section>'
        )
    checkboxes = "".join(
        f'<label class="skill"><input type="checkbox" name="check" value="{key}" required>{tr(criterion)}</label>'
        for key, _, _, criterion in parts
    )
    samples = "".join(f"<li>{escape(tr(sample))}</li>" for sample in case.examples)
    alert = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    return (
        f'<p class="eyebrow">{tr('МОЙ МАРШРУТ / ПРАКТИКА')}</p>'
        f'<h1>{tr(title)}</h1><nav aria-label="{tr('Контексты упражнения')}"><ul class="practice-contexts">{nav}</ul></nav>'
        f'{result}<section class="practice-brief"><p class="eyebrow">{tr(case.label).upper()}</p>'
        f'<h2>{escape(tr(case.request))}</h2><p>{escape(tr(case.facts))}</p></section>'
        f'<p>{tr('Используй вымышленный пример, не добавляй имена, номера и данные клиентов.')}</p>'
        + (f'<details><summary>{tr("Посмотреть пример ответа")}</summary><ol>{samples}</ol></details>'
           if case.examples else '')
        + 
        f'<form class="practice-form" method="post" action="{case_url(case.key)}">{alert}'
        f'{"".join(body)}<fieldset><legend>{tr('Самопроверка')}</legend>{checkboxes}</fieldset>'
        f'<p class="muted">{tr('Сохраняется в локальном журнале. Автоматической оценки ответа нет.')}</p>'
        f'<button>{tr('Сохранить попытку')}</button></form>'
    )
