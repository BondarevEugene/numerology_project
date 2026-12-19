"""Browser-local personalization of the existing 3D handoff practice."""

from html import escape

from .i18n import tr
from .transfer import CASES_BY_TRACK, PROMPTS

URL = "/design-route"
START_KEY = "design3d-start-v1"
NEXT_KEY = "design3d-next-v1"
DRAFT, REVISION = CASES_BY_TRACK["design3d"]
START = {
    "guided": (
        "Хочу опору",
        "Ты пока не уверен, как фиксировать версии и ресурсы. Начни с короткой схемы передачи.",
        "Запиши по порядку: рабочий файл и версия → недостающий ресурс → кто проверит результат.",
    ),
    "challenge": (
        "Уже передаю проекты",
        "Ты уже фиксируешь версии и ресурсы. Попробуй разобраться с противоречивыми указаниями без подсказки.",
        "Дополнительное условие: в старом письме коллега назвал scene_v02.blend финалом. Объясни, на что можно опираться сейчас и что нужно подтвердить перед передачей.",
    ),
}
NEXT = {
    "quality": (
        "Проверить качество передачи",
        "Дополни итог критерием готовности: что именно коллега должен проверить в рендере и как сообщит результат?",
    ),
    "team": (
        "Улучшить сообщение команде",
        "Перепиши итог в три строки для коллеги: что изменилось, что сделать дальше и у кого уточнять.",
    ),
}


def selected(store, token, key, options):
    value = store.route_choice(token, key)
    return value if value in options else None


def _controls(name, options, active):
    return '<div class="design-options">' + "".join(
        f'<form method="post" action="{URL}"><button name="{name}" value="{key}"'
        f' aria-pressed="{str(active == key).lower()}">{tr(copy[0])}</button></form>'
        for key, copy in options.items()
    ) + '</div>'


def practice_context(case_key, store, token, earlier):
    mode = selected(store, token, START_KEY, START)
    if case_key == DRAFT and mode:
        explanation = START[mode][2]
    elif case_key == REVISION:
        followup = selected(store, token, NEXT_KEY, NEXT)
        explanation = NEXT[followup][1] if followup else (
            "Сверься с первой версией и обнови только то, что изменилось. Новая версия сохранится отдельно."
        )
    else:
        return ""
    previous = ""
    if case_key == REVISION and earlier:
        items = "".join(
            f'<dt>{tr(prompt)}</dt><dd>{escape(answer)}</dd>'
            for prompt, answer in zip(PROMPTS, earlier.answers, strict=True)
        )
        previous = f'<details><summary>{tr("Первая версия")}</summary><dl class="practice-record">{items}</dl></details>'
    return f'<aside class="panel design-coach"><p>{tr(explanation)}</p>{previous}</aside>'


def render(store, token, case_url):
    records = store.attempts(token)
    draft = next((record for record in records if record.case == DRAFT), None)
    revision = next((record for record in reversed(records)
                     if record.case == REVISION and draft and record.id > draft.id), None)
    mode = selected(store, token, START_KEY, START)
    followup = selected(store, token, NEXT_KEY, NEXT)
    if draft:
        baseline = f'<p>{tr(START[mode][0] if mode else "Первая версия уже сохранена.")}</p>'
    else:
        baseline = _controls("start", START, mode)
    if revision:
        next_title = "Выбери, что улучшить дальше"
        detail = _controls("next", NEXT, followup)
        if followup:
            detail += (f'<p>{tr(NEXT[followup][1])}</p>'
                       f'<a href="{case_url(REVISION)}#practice-form">{tr("Доработать итог")}</a>')
    elif draft:
        next_title = "Обнови работу после изменения"
        detail = (f'<p>{tr("Первая версия сохранена. Теперь условия изменились: проверь, что коллеге нужно узнать заново.")}</p>'
                  f'<a class="route-cta" href="{case_url(REVISION)}#practice-form">{tr("Открыть обновление")}</a>')
    elif mode:
        next_title = "Подготовь первую версию"
        detail = (f'<p>{tr(START[mode][1])}</p>'
                  f'<a class="route-cta" href="{case_url(DRAFT)}#practice-form">{tr("Начать задание")}</a>')
    else:
        next_title = "Выбери отправную точку"
        detail = f'<p>{tr("Оба пути ведут к одному результату: коллеге понятно, как продолжить проект.")}</p>'
    comparison = ""
    if draft and revision:
        rows = "".join(
            f'<div class="design-compare-row data-{index}"><h3>{tr(prompt)}</h3>'
            f'<div><small>{tr("Первая версия")}</small><p>{escape(before)}</p></div>'
            f'<div><small>{tr("Последняя версия")}</small><p>{escape(after)}</p></div></div>'
            for index, (prompt, before, after) in enumerate(zip(PROMPTS, draft.answers, revision.answers, strict=True))
        )
        comparison = (f'<section class="panel design-comparison"><h2>{tr("Что изменилось в работе")}</h2>'
                      f'<p class="muted">{tr("Сравни свои записи. Система не выставляет оценку навыка.")}</p>{rows}</section>')
    step_labels = ("Отправная точка", "Первая версия", "Последняя версия", "Дальнейший шаг")
    current = 3 if revision else 2 if draft else 1 if mode else 0
    steps = "".join(
        f'<li class="is-{"done" if i < current or (i == 3 and followup) else "next" if i == current else "locked"}"'
        + (' aria-current="step"' if i == current else "")
        + f'><span>{i + 1:02}</span>{tr(label)}</li>' for i, label in enumerate(step_labels)
    )
    return (
        '<section class="personal-hero transfer-hero"><p class="eyebrow">GEN–OS / 3D</p>'
        f'<h1>{tr("Передача 3D-проекта")}</h1><p>{tr("Цель: передать сцену так, чтобы коллега мог продолжить работу.")}</p>'
        '<span class="route-ornament personal-ornament" aria-hidden="true"></span></section>'
        f'<ol class="design-line">{steps}</ol>'
        f'<section class="panel design-action"><p class="eyebrow">{tr("СЕЙЧАС")}</p><h2>{tr(next_title)}</h2>{detail}'
        + (f'<h3>{tr("Отправная точка")}</h3>{baseline}' if not draft else
           f'<p class="muted">{tr("Отправная точка")} · {tr(START[mode][0] if mode else "Первая версия")}</p>')
        + f'</section>{comparison}<p class="muted">{tr("Прогресс доступен только в этом браузере.")}</p>'
    )
