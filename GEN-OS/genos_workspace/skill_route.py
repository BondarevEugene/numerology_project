"""Shared engine for authored, browser-local handoff routes."""

import json
import re
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import urlencode

from .accounts import signed_in
from .i18n import tr
from .learning import RECOMMENDATIONS
from .transfer import CASES_BY_TRACK, CASE_INDEX, PROMPTS, TRACKS

URL = "/skill-route"
LEGACY_URL = "/design-route"
LEGACY_TRACK = "design3d"
SLUG = re.compile(r"[a-z0-9-]{1,40}")


@dataclass(frozen=True)
class SkillRoute:
    slug: str
    goal: str
    eyebrow: str
    start: dict[str, tuple[str, ...]]
    next: dict[str, tuple[str, ...]]

    @property
    def url(self):
        return URL + "?" + urlencode({"track": self.slug})

    @property
    def draft(self):
        return CASES_BY_TRACK[self.slug][0]

    @property
    def revision(self):
        return CASES_BY_TRACK[self.slug][1]

    @property
    def start_key(self):
        return f"{self.slug}-start-v1"

    @property
    def next_key(self):
        return f"{self.slug}-next-v1"


def _options(value, size):
    if not isinstance(value, dict) or not 2 <= len(value) <= 5:
        raise ValueError("Expected two to five route choices")
    result = {}
    for key, copy in value.items():
        if not SLUG.fullmatch(key) or not isinstance(copy, list) or len(copy) != size:
            raise ValueError(f"Invalid route choice: {key}")
        result[key] = tuple(_copy(text) for text in copy)
    return result


def _copy(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 600:
        raise ValueError("Invalid route text")
    return value


def load_routes(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise ValueError("Expected a route catalogue")
    result = {}
    for slug, row in data.items():
        if (slug not in TRACKS or not isinstance(row, dict)
                or set(row) != {"goal", "eyebrow", "start", "next"}):
            raise ValueError(f"Invalid route configuration: {slug}")
        result[slug] = SkillRoute(slug, _copy(row["goal"]), _copy(row["eyebrow"]),
                                  _options(row["start"], 3), _options(row["next"], 2))
    return result


ROUTES = load_routes(Path(__file__).with_name("skill_routes.json"))


def route_for_case(case):
    entry = CASE_INDEX.get(case)
    return ROUTES.get(entry[0]) if entry else None


def selected(store, token, key, options):
    value = store.route_choice(token, key)
    return value if value in options else None


def _controls(url, name, options, active):
    return '<div class="skill-route-options">' + "".join(
        f'<form method="post" action="{escape(url)}"><button name="{name}" value="{key}"'
        f' aria-pressed="{str(active == key).lower()}">{tr(copy[0])}</button></form>'
        for key, copy in options.items()
    ) + '</div>'


def practice_context(route, case_key, store, token, earlier):
    mode = selected(store, token, route.start_key, route.start)
    if case_key == route.draft and mode:
        explanation = route.start[mode][2]
    elif case_key == route.revision:
        followup = selected(store, token, route.next_key, route.next)
        explanation = route.next[followup][1] if followup else (
            "Сверься с первой версией и обнови только то, что изменилось. Новая версия сохранится отдельно."
        )
    else:
        return ""
    previous = ""
    if case_key == route.revision and earlier:
        items = "".join(
            f'<dt>{tr(prompt)}</dt><dd>{escape(answer)}</dd>'
            for prompt, answer in zip(PROMPTS, earlier.answers, strict=True)
        )
        previous = f'<details><summary>{tr("Первая версия")}</summary><dl class="practice-record">{items}</dl></details>'
    return f'<aside class="panel skill-route-coach"><p>{tr(explanation)}</p>{previous}</aside>'


def render(route, store, token, case_url):
    records = store.attempts(token)
    draft = next((record for record in records if record.case == route.draft), None)
    revision = next((record for record in reversed(records)
                     if record.case == route.revision and draft and record.id > draft.id), None)
    mode = selected(store, token, route.start_key, route.start)
    followup = selected(store, token, route.next_key, route.next)
    baseline = _controls(route.url, "start", route.start, mode) if not draft else ""
    if revision:
        next_title = "Выбери, что улучшить дальше"
        detail = _controls(route.url, "next", route.next, followup)
        if followup:
            detail += (f'<p>{tr(route.next[followup][1])}</p>'
                       f'<a href="{case_url(route.revision)}#practice-brief">{tr("Доработать итог")}</a>')
    elif draft:
        next_title = "Обнови работу после изменения"
        detail = (f'<p>{tr("Первая версия сохранена. Теперь условия изменились: проверь, что коллеге нужно узнать заново.")}</p>'
                  f'<a class="route-cta" href="{case_url(route.revision)}#practice-brief">{tr("Открыть обновление")}</a>')
    elif mode:
        next_title = "Подготовь первую версию"
        detail = (f'<p>{tr(route.start[mode][1])}</p>'
                  f'<a class="route-cta" href="{case_url(route.draft)}#practice-brief">{tr("Начать задание")}</a>')
    else:
        next_title = "Выбери отправную точку"
        detail = f'<p>{tr("Оба пути ведут к одному результату: коллеге понятно, как продолжить проект.")}</p>'
    current_work = route.revision if draft else route.draft if mode else None
    if current_work in RECOMMENDATIONS and not revision:
        detail += (f'<p><a href="{case_url(current_work)}#study-for-practice">'
                   f'{tr("Материалы к заданию")}</a></p>')
    comparison = ""
    if draft and revision:
        rows = "".join(
            f'<div class="skill-route-compare-row"><h3>{tr(prompt)}</h3>'
            f'<div><small>{tr("Первая версия")}</small><p>{escape(before)}</p></div>'
            f'<div><small>{tr("Последняя версия")}</small><p>{escape(after)}</p></div></div>'
            for prompt, before, after in zip(PROMPTS, draft.answers, revision.answers, strict=True)
        )
        comparison = (f'<section class="panel skill-route-comparison"><h2>{tr("Что изменилось в работе")}</h2>'
                      f'<p class="muted">{tr("Сравни свои записи. Система не выставляет оценку навыка.")}</p>{rows}</section>')
    step_labels = ("Отправная точка", "Первая версия", "Последняя версия", "Дальнейший шаг")
    current = 3 if revision else 2 if draft else 1 if mode else 0
    steps = "".join(
        f'<li class="is-{"done" if i < current else "next" if i == current else "locked"}"'
        + (' aria-current="step"' if i == current else "")
        + f'><span>{i + 1:02}</span>{tr(label)}</li>' for i, label in enumerate(step_labels)
    )
    return (
        f'<section class="personal-hero transfer-hero"><p class="eyebrow">{escape(route.eyebrow)}</p>'
        f'<h1>{tr(TRACKS[route.slug].title)}</h1><p>{tr(route.goal)}</p>'
        '<span class="route-ornament personal-ornament" aria-hidden="true"></span></section>'
        f'<ol class="skill-route-line">{steps}</ol>'
        f'<section class="panel skill-route-action"><p class="eyebrow">{tr("СЕЙЧАС")}</p><h2>{tr(next_title)}</h2>{detail}'
        + (f'<h3>{tr("Отправная точка")}</h3>{baseline}' if not draft else
           f'<p class="muted">{tr("Отправная точка")} · {tr(route.start[mode][0] if mode else "Первая версия")}</p>')
        + f'</section>{comparison}<p class="muted">{tr("Прогресс сохранён в аккаунте." if signed_in() else "Прогресс доступен только в этом браузере.")}</p>'
    )
