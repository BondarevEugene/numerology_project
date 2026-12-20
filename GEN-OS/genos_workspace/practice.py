"""One reusable practice, with two fictional occupational contexts."""

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

from .accounts import signed_in
from .chapters import EXERCISES
from . import learning
from .i18n import tr
from .transfer import CASE_INDEX, PROMPTS, STEPS, STEP_TITLES, TRACKS, TRANSFER_URL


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
CASES.update({
    key: Case(key, TRACKS[slug].role, STEP_TITLES[STEPS[index]], *TRACKS[slug].briefs[index], ())
    for key, (slug, index) in CASE_INDEX.items()
})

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
    if case.key in CASE_INDEX:
        track = TRACKS[CASE_INDEX[case.key][0]]
        return tuple(
            (key, label, prompt, criterion)
            for (key, label, *_), prompt, criterion in zip(PARTS, PROMPTS, track.rubric, strict=True)
        )
    if case.key not in CHAPTER_PROMPTS:
        return PARTS
    return tuple(
        (key, label, prompt, criterion)
        for (key, label, *_), prompt, criterion in
        zip(PARTS, CHAPTER_PROMPTS[case.key], CHAPTER_CRITERIA, strict=True)
    )


def skill_lens(parts=PARTS, extra=""):
    """Show how one exercise joins three dimensions, without scoring the person."""
    orbit = (
        '<svg class="lens-orbit" viewBox="0 0 220 170" aria-hidden="true" focusable="false">'
        '<circle class="lens-grid" cx="110" cy="88" r="69"/>'
        '<circle class="lens-grid" cx="110" cy="88" r="43"/>'
        '<path class="lens-grid" d="M110 13V160M32 88H188"/>'
        '<path class="lens-triangle" d="M110 19 46 126h128Z"/>'
        '<path class="lens-rays" d="M110 19v69L46 126m64-38 64 38"/>'
        '<path class="lens-core" d="m110 78 10 10-10 10-10-10Z"/>'
        '<circle class="lens-point" cx="110" cy="19" r="12"/>'
        '<circle class="lens-point" cx="46" cy="126" r="12"/>'
        '<circle class="lens-point" cx="174" cy="126" r="12"/>'
        '<text x="110" y="19">1</text><text x="46" y="126">2</text>'
        '<text x="174" y="126">3</text></svg>'
    )
    panels = "".join(
        f'<li><span aria-hidden="true">{index:02d}</span><div><h3>{tr(label)}</h3>'
        f'<p>{tr(prompt)}</p><small>{tr(criterion)}</small></div></li>'
        for index, (_, label, prompt, criterion) in enumerate(parts, 1)
    )
    return (
        '<details class="practice-lens">'
        f'<summary>{tr("Увидеть связи")}</summary>'
        f'<p class="muted">{tr("Одна ситуация тренирует три вещи сразу. Вот как их заметить в своём ответе.")}</p>'
        f'<div class="lens-layout">{orbit}<ol>{panels}</ol></div>{extra}</details>'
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


def exercise_page(case, answers=(), error="", latest=None, route_outcome=None, *,
                  context_html="", return_link="", trial_action="", trial_result=""):
    parts = case_parts(case)
    transfer = case.key in CASE_INDEX
    track = TRACKS[CASE_INDEX[case.key][0]] if transfer else None
    title = "Попробуй рабочую задачу" if trial_action else case.label if case.key in CHAPTER_PROMPTS or transfer else TITLE
    nav = "".join(
        f'<li{" aria-current=page" if key == case.key else ""}>'
        f'<a href="{case_url(key)}">{tr(item.label)}</a></li>'
        for key, item in CASES.items() if (key not in ROUTE_CASES and key not in CASE_INDEX) or key == case.key
    )
    if track:
        nav = f'<li><a href="{TRANSFER_URL}">{tr("Навыки в разных профессиях")}</a></li>'
    result = ""
    if latest:
        saved = "".join(
            f'<dt>{tr(prompt)}</dt><dd>{escape(answer)}</dd>'
            for (_, _, prompt, _), answer in zip(parts, latest.answers, strict=True)
        )
        result = (
            f'<section id="practice-result" tabindex="-1" class="panel{" trial-saved" if trial_action else ""}"'
            ' aria-labelledby="practice-saved">'
            f'<p class="eyebrow">{tr('РЕЗУЛЬТАТ ПРАКТИКИ')}</p><h2 id="practice-saved">{tr('Попытка сохранена')}</h2>'
            f'{trial_result}<dl class="practice-record">{saved}</dl>'
            f'<p class="muted">{tr('Это запись практики и твоя самопроверка, не оценка уровня навыка.')}</p>'
            + (f'<p class="chapter-milestone"><span aria-hidden="true">◇</span>{tr(route_outcome)}</p>'
               if route_outcome else "")
            + f'<a href="/history">{tr('Открыть журнал')}</a>'
            + (f' <a class="route-cta" href="/route">{tr("Вернуться к личному маршруту")}</a>'
               if case.role == "15-1232.00" else
               f' <a class="route-cta" href="{TRANSFER_URL}">{tr("Вернуться к двум маршрутам")}</a>'
               if track else "") + return_link + '</section>'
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
    context = (
        f'<p class="eyebrow">{tr(track.title)} · {tr(track.artifact)}</p>'
        + (f'<p class="transfer-safety">{tr(track.context_note)}</p>' if track.context_note else "")
        if track else ""
    )
    samples = "".join(f"<li>{escape(tr(sample))}</li>" for sample in case.examples)
    alert = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    navigation = (f'<nav aria-label="{tr("Контексты упражнения")}"><ul class="practice-contexts">{nav}</ul></nav>'
                  if not trial_action else "")
    label = tr("СИТУАЦИЯ") if trial_action else tr(case.label).upper()
    return (
        f'<p class="eyebrow">{tr("ПРОБА ПРОФЕССИИ · 01" if trial_action else "МОЙ МАРШРУТ / ПРАКТИКА")}</p>'
        f'<h1>{tr(title)}</h1>{navigation}'
        f'{result}<section id="practice-brief" class="practice-brief"><p class="eyebrow">{label}</p>'
        f'<h2>{tr(case.request)}</h2><p>{tr(case.facts)}</p>{context}</section>{context_html}'
        f'<p>{tr('Используй вымышленный пример, не добавляй имена, номера и данные клиентов.')}</p>'
        f'{skill_lens(parts) if case.key in ROUTE_CASES or transfer else ""}'
        + (f'<details><summary>{tr("Посмотреть пример ответа")}</summary><ol>{samples}</ol></details>'
           if case.examples else '')
        + (learning.panel(case.key) if not trial_action else "")
        + f'<form id="practice-form" class="practice-form" method="post" action="{escape(trial_action or case_url(case.key), quote=True)}">{alert}'
        f'{"".join(body)}<fieldset><legend>{tr('Самопроверка')}</legend>{checkboxes}</fieldset>'
        f'<p class="muted">{tr('Сохраняется в аккаунте. Автоматической оценки ответа нет.' if signed_in() else 'Сохраняется в локальном журнале. Автоматической оценки ответа нет.')}</p>'
        f'<button>{tr('Сохранить попытку')}</button></form>'
    )
