"""Local-only browser preview: role, skill inventory and remaining skills."""

from argparse import ArgumentParser
import sqlite3
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode
from wsgiref.simple_server import make_server
from wsgiref.util import application_uri

from . import accounts, growth, market_view, possibilities
from .market import MarketSnapshot
from .catalog import ARCHIVE, SOURCE
from . import cabinet, competency_map, learning, learning_chapter, material_finder
from .i18n import current_locale, localize_request, relative_switch_links, source_text, tr, translate
from .practice import CASES, ROUTE_CASES, case_url, exercise_page, parse_attempt
from .reference import (
    DEFAULT_DB, DIGCOMP_ARCHIVE, DIGCOMP_URL, ESCO_ARCHIVE, ESCO_URL, Reference, rebuild,
)
from . import body_plan, course_progress, progress_overview, skill_lab, skill_route, start_corner, work_practice
from .progress import ProgressStore, browser_token, profile_cookie
from .transfer import CASE_INDEX, TRANSFER_URL, TrackState, overview
from .route import ADVANCED, BRANCHES, ROLE, ROUTE_KEY, route_page, route_state

STYLE = Path(__file__).with_name("workspace.css").read_text(encoding="utf-8") + competency_map.STYLE
STYLE += Path(__file__).with_name("start.css").read_text(encoding="utf-8") + body_plan.STYLE
STYLE += Path(__file__).with_name("progress_overview.css").read_text(encoding="utf-8")
ACTION_STYLE = Path(__file__).with_name("action_contrast.css").read_text(encoding="utf-8")

def page_shell(content, *, history_enabled=False, pilot_entry=False):
    if pilot_entry:
        chrome = cabinet.render_entry(content)
    elif history_enabled or accounts.signed_in():
        chrome = cabinet.render(content, signed_in=accounts.signed_in(), current_account=accounts.navigation())
    else:
        chrome = (
            '<main class="cab-entry"><header class="brand"><a class="brand-title" href="/">GEN–OS</a>'
            f'<small>{tr("Кабинет развития")}</small>{accounts.navigation()}</header>'
            f'<nav class="language-nav" aria-label="{tr("Язык интерфейса")}">{relative_switch_links()}</nav>'
            f'{content}</main>'
        )
    return (
        f'<!doctype html><html lang="{current_locale()}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>GEN-OS · {tr("Кабинет развития")}</title><style>{STYLE}{cabinet.STYLE}'
        f'{cabinet.ENTRY_STYLE if pilot_entry else ""}{ACTION_STYLE}</style></head>'
        f'<body>{chrome}</body></html>'
    )


def error_page(message):
    return page_shell(
        f'<section class="panel"><span class="eyebrow error">{tr('Не удалось открыть запрос')}</span>'
        f'<h1>{escape(message)}</h1><p><a href="/">{tr('Вернуться к маршруту')}</a></p></section>'
    )


def history_panel(profession, records):
    if not records:
        return ""
    first, latest = records[0], records[-1]
    names = {s.key: s.name for s in profession.skills}
    added = set(latest.skills) - set(first.skills)
    removed = set(first.skills) - set(latest.skills)

    def changes(title, keys):
        if not keys:
            return ""
        rows = "".join(f"<li>{escape(names.get(k, k))}</li>" for k in sorted(keys))
        return f"<h3>{title}</h3><ul>{rows}</ul>"

    return (
        '<section class="panel" id="history-result" tabindex="-1">'
        f'<span class="eyebrow">{tr('ЖУРНАЛ САМООЦЕНКИ')}</span><h2>{tr('Было → стало')}</h2>'
        f'<p><strong>{len(first.skills)}</strong> {tr('на старте →')} <strong>{len(latest.skills)}</strong> {tr('сейчас')}</p>'
        f'<p class="muted">{tr('Старт:')} {escape(first.date[:10])} · {tr('Срезов:')} {len(records)}. '
        f'{tr('Дата в UTC. Это изменения в твоих отметках, а не подтверждение освоения навыка.')}</p>'
        f'{changes(f"{tr('Добавил отметки')}", added)}{changes(f"{tr('Снял отметки')}", removed)}'
        f'<p><a href="/history">{tr('Открыть историю')}</a></p></section>'
    )


def route_track(points):
    baseline, current = points[0], points[-1]
    first, last = len(baseline.skills), len(current.skills)
    ceiling = max(first, last, 1)
    before_y, now_y = (58 - (n * 35 // ceiling) for n in (first, last))
    # Only actual first/current observations. A dash denotes the unmeasured interval.
    single = len(points) == 1
    connector = "" if single else (
        f'<line x1="8" y1="{before_y}" x2="92" y2="{now_y}" '
        'vector-effect="non-scaling-stroke" stroke-dasharray="5 4"/>'
    )
    diagram = (
        '<div class="route-diagram" aria-hidden="true">'
        '<svg viewBox="0 0 100 78" preserveAspectRatio="none" focusable="false">'
        f'{connector}</svg>'
        + ("" if single else f'<span class="route-origin" style="--y:{before_y * 100 / 78:.2f}%"></span>')
        + f'<span class="route-current{" is-single" if single else ""}" '
        f'style="--y:{now_y * 100 / 78:.2f}%"></span></div>'
    )

    def reading(mark, snap, count, css=""):
        return (
            f'<div class="route-reading {css}"><dt>{mark}</dt>'
            f'<dd><strong>{count}</strong> {tr('отмечено')}'
            f'<time datetime="{escape(snap.date)}">{escape(snap.date[:10])}</time></dd></div>'
        )

    readings = (
        reading(f"{tr('ПЕРВЫЙ СРЕЗ')}", current, last, "is-current") if single else
        reading(f"{tr('СТАРТ')}", baseline, first) + reading(f"{tr('ТЕКУЩИЙ СРЕЗ')}", current, last, "is-current")
    )
    return f'{diagram}<dl class="route-readings{" is-single" if single else ""}">{readings}</dl>'


def history_page(catalog, records, attempts=()):
    groups = {}
    for record in records:
        groups.setdefault(record.role, []).append(record)
    sections = []
    for code, points in groups.items():
        name = catalog[code].title if code in catalog else code
        href = "/?" + escape(urlencode({"role": code}))
        rows = "".join(
            f'<li>{escape(p.date[:10])} · {len(p.skills)} {tr('отмечено')}'
            + (f" · {tr('отправная точка')}" if i == 0 else "") + "</li>"
            for i, p in enumerate(points)
        )
        accessible_name = escape(f"{translate('Открыть маршрут:')} {name}")
        sections.append(
            '<article class="route-card">'
            f'<div class="route-head"><div><p class="eyebrow">{tr('СОХРАНЁННЫЙ МАРШРУТ')}</p>'
            f'<h2>{escape(name)}</h2></div><span class="route-ornament" aria-hidden="true"></span></div>'
            '<div class="route-stats">'
            f'<span>{tr('Срезов:')} <strong>{len(points)}</strong></span>'
            f'<span>{tr('Последний срез')} <time datetime="{escape(points[-1].date)}">'
            f'{escape(points[-1].date[:10])}</time></span></div>'
            f'{route_track(points)}<details class="route-details"><summary>{tr('Все срезы')}</summary>'
            f'<ol class="route-timeline">{rows}</ol></details>'
            f'<a class="route-cta" aria-label="{accessible_name}" href="{href}">'
            f'{tr('Открыть маршрут')}</a></article>'
        )
    if any(item.case in CASES for item in attempts):
        rows = "".join(
            f'<li><time datetime="{escape(item.date)}">{escape(item.date[:10])}</time> · '
            f'<a href="{escape(case_url(item.case))}&amp;attempt={item.id}#practice-result">{tr(CASES[item.case].label)}</a></li>'
            for item in reversed(attempts) if item.case in CASES
        )
        journal = f'<section class="panel"><h2>{tr('Практика')}</h2><ol>{rows}</ol></section>'
    else:
        journal = ""
    empty = f'<p class="muted">{tr('Пока нет срезов. Выбери профессию и сохрани отправную точку.')}</p>'
    return page_shell(
        f'<span class="eyebrow">{tr('МОЙ МАРШРУТ')}</span><h1>{tr('История')}</h1>'
        f'<p>{tr('Первый срез остаётся отправной точкой. Даты показаны в UTC.')}</p>'
        f'<p><a href="/">{tr('Вернуться к маршруту')}</a></p>'
        + ("".join(sections) if sections else empty) + journal + work_practice.journal(attempts),
        history_enabled=True,
    )


PRACTICE_TASKS = {"support": "1282", "design": "305"}


def task_label(row):
    key = f"onet:30.3:task:{row['O*NET-SOC Code']}:{row['Task ID']}"
    return source_text(key, row["Task"])


def digital_label(row, field):
    return source_text("digcomp:3.0:" + row["@id"], row[field])


def task_page(profession, reference, offset, *, can_practice=False):
    role = profession.key
    rows = reference.tasks(role, offset=offset, limit=21)
    mapped = reference.task_activity_codes(role)
    names = reference.activity_index[1]
    items = "".join(
        f'<li>{task_label(row)}'
        + work_practice.activities_markup(mapped.get((role, row["Task ID"]), ()), names)
        + (work_practice.link_for_task(role, row["Task ID"]) if can_practice else "")
        + '</li>' for row in rows[:20]
    )
    prior = urlencode({"role": role, "offset": max(0, offset - 20)})
    following = urlencode({"role": role, "offset": offset + 20})
    pagination = (
        (f'<a href="/tasks?{escape(prior)}">{tr('Назад по списку')}</a> ' if offset else "")
        + (f'<a href="/tasks?{escape(following)}">{tr('Следующие задачи')}</a>' if len(rows) > 20 else "")
    )
    return page_shell(
        f'<p class="eyebrow">{tr('МОЙ МАРШРУТ / РАБОЧИЕ ЗАДАЧИ')}</p>'
        f'<h1>{escape(profession.title)}</h1><section class="panel">'
        f'<h2>{tr('Что делают на работе')}</h2>'
        f'<p class="muted">O*NET 30.3, {tr('США. Описание работы, не инструкция и не требование для допуска.')}</p>'
        + (f'<ol start="{offset+1}">{items}</ol>' if items else f'<p>{tr('Нет задач на этой странице.')}</p>')
        + f'<p>{pagination}</p><a href="/?{urlencode({"role": role})}">{tr('Вернуться к навыкам')}</a></section>'
    )


def esco_page(reference, query):
    results = "".join(
        f'<li><a href="/?{urlencode({"role": "esco:" + key})}">{escape(label)}</a>'
        + (f' <span class="muted" lang="en">· {escape(original)}</span>' if original != label else "")
        + '</li>' for key, label, original in reference.esco_search(query, current_locale())
    )
    return page_shell(
        f'<p class="eyebrow">{tr('МОЙ МАРШРУТ / КАТАЛОГ ЕС')}</p><h1>{tr('Профессии ESCO')}</h1>'
        f'<section class="panel"><form class="reference-search" action="/esco"><label for="esco-q">{tr('Название на украинском или английском')}</label>'
        f'<input id="esco-q" type="search" name="q" minlength="2" maxlength="100" required value="{escape(query)}">'
        f'<button>{tr('Найти профессию')}</button></form>'
        + (f'<ul class="reference-results">{results}</ul>' if results else f'<p>{tr('Нет результатов. Попробуй другое название.')}</p>' if query else '')
        + f'<p class="muted">{tr('До 40 совпадений. Источник:')} <a href="{ESCO_URL}">ESCO 1.2.1</a>.</p>'
        f'<a href="/">{tr('Мой маршрут')}</a></section>'
    )


def digital_page(reference, competence):
    index = reference.digital_skills()
    if competence:
        description = next(item for item in index if item["@id"] == competence)
        title = digital_label(description, "name")
        levels = {"Basic": f"{tr('Базовый')}", "Intermediate": f"{tr('Средний')}",
                  "Advanced": f"{tr('Продвинутый')}", "HighlyAdvanced": f"{tr('Экспертный')}"}
        groups = {}
        for row in reference.digital_skills(competence):
            level = row.get("four_levels_proficiency_name", "").split("/")[-1]
            groups.setdefault(level, []).append(f'<li>{digital_label(row, "description")}</li>')
        listings = "".join(
            f'<details{" open" if i==0 else ""}><summary>{name} · {len(groups[level])}</summary>'
            f'<ul class="reference-results">{"".join(groups[level])}</ul></details>'
            for i, (level, name) in enumerate(levels.items()) if level in groups
        )
        listings += "".join(
            f'<details><summary>{escape(level or f"{tr('Без уровня')}")}</summary>'
            f'<ul class="reference-results">{"".join(rows)}</ul></details>'
            for level, rows in groups.items() if level not in levels
        )
        listings += f'<p><a href="/digital">{tr('Все компетенции')}</a></p>'
    else:
        title = tr("Цифровые навыки по уровням")
        listings = '<ul class="reference-results">' + "".join(
            f'<li><a href="/digital?{urlencode({"competence": row["@id"]})}">{digital_label(row, "name")}</a></li>'
            for row in index
        ) + '</ul>'
    return page_shell(
        f'<p class="eyebrow">{tr('МОЙ МАРШРУТ / ЦИФРОВЫЕ НАВЫКИ')}</p>'
        f'<h1>{title}</h1><section class="panel">'
        f'<p>{tr('Что человек может знать и делать на каждом уровне. Это не курсы и не оценка.')}</p>'
        f'{listings}<p class="muted">{tr('Источник:')} <a href="{DIGCOMP_URL}">DigComp 3.0, JRC {tr('Европейской комиссии')}</a>. '
        f'{tr('Если перевода нет, показан оригинал.')}</p><a href="/">{tr('Мой маршрут')}</a></section>'
    )


def render(catalog, role="", selected=(), compared=False, history_enabled=False, records=(),
           reference=None, market_enabled=False, growth_sample=None, from_growth=False):
    profession = catalog.get(role)
    stage = 2 if profession and compared else 1 if profession else 0
    steps = "".join(
        f'<li{" aria-current=step" if index == stage else ""}>{index + 1:02d} {name}</li>'
        for index, name in enumerate((f"{tr('Цель')}", f"{tr('Навыки')}", f"{tr('Сверка')}"))
    )
    opts = "".join(
        f'<option value="{escape(p.key)}"{" selected" if p.key == role else ""}>'
        f'{escape(p.title)}</option>'
        for p in sorted(catalog.values(), key=lambda item: (item.title.casefold(), item.key))
    )
    esco = role.startswith("esco:")
    if esco and profession:
        opts = f'<option value="{escape(role)}" selected>{escape(profession.title)}</option>' + opts
    chooser_button = (f'<button class="secondary">{tr('Открыть навыки')}</button>' if profession
                      else f'<button>{tr('Открыть навыки')}</button>')
    workspace = ""
    route_link = (
        f'<p><a class="route-cta" href="/route">{tr("Открыть маршрут «Первый шаг в техподдержку»")}</a></p>'
        if history_enabled and (not role or role == ROLE) else ""
    )
    if market_enabled:
        route_link = f'<p><a href="/market">{tr("Каталог рынка труда")}</a></p>' + route_link
    if profession:
        skills = profession.skills
        known = set(selected).intersection(skill.key for skill in skills)
        unknown = [skill for skill in skills if skill.key not in known]

        def check(skill):
            return (
                '<label class="skill">'
                f'<input type="checkbox" name="skill" value="{escape(skill.key)}"'
                f'{" checked" if skill.key in known else ""}>{escape(skill.name)}{f" · {tr('основной')}" if skill.kind == "essential" else f" · {tr('дополнительный')}" if skill.kind == "optional" else ""}</label>'
            )

        skills_markup = "".join(check(skill) for skill in skills if skill.kind != "tool")
        tools_markup = "".join(check(skill) for skill in skills if skill.kind == "tool")
        if tools_markup:
            tools_markup = (
                f'<details{" open" if any(s.key in known and s.kind == "tool" for s in skills) else ""}>'
                f'<summary>{tr('Инструменты')}</summary>{tools_markup}</details>'
            )
        after = ""
        if compared:
            names = "".join(f"<li>{escape(skill.name)}</li>" for skill in unknown[:10])
            if skills:
                content = (
                    f'<div class="metrics"><p class="metric">{len(known)} <span>{tr('уже отмечено')}</span></p>'
                    '<div class="measure"><label class="meter-label" for="skill-count">'
                    f'{tr('Отмечено')} <strong>{len(known)} / {len(skills)}</strong></label>'
                    f'<meter id="skill-count" min="0" max="{len(skills)}" value="{len(known)}"></meter>'
                    '</div></div>'
                )
                if unknown:
                    content += (
                        f'<p class="muted">{tr('Не отмечено:')} {len(unknown)} {tr('навыков и инструментов.')}</p>'
                        f'<h3>{tr('Из списка профессии')}</h3><p class="muted">{tr('До десяти записей по порядку каталога.')}</p>'
                        f'<ul>{names}</ul>'
                    )
                else:
                    content += f"<p>{tr('Все показанные навыки и инструменты отмечены.')}</p>"
            else:
                content = f"<p>{tr('Для этой профессии в выбранных таблицах нет связей.')}</p>"
            after = (
                '<section id="result" class="panel result is-current" tabindex="-1">'
                f'<span class="eyebrow">03 / {tr('Сверка с каталогом')}</span><h2>{tr('Чего не хватает')}</h2>'
                f'{content}<p class="muted">{tr('Это самооценка, не оценка пригодности.')} '
                f'{tr('Курсы пока не подключены.')}</p></section>'
            )
        else:
            after = (
                f'<section class="panel result"><span class="eyebrow">03 / {tr('Следующий шаг')}</span>'
                f'<h2>{tr('Сверь навыки с целью')}</h2><p class="muted">{tr('Отметь, что уже умеешь.')} '
                f'{tr('После сверки здесь появятся навыки и инструменты, которых ещё нет в твоём списке.')}</p>'
                '</section>'
            )

        tasks = reference.tasks(role, limit=4) if reference and not esco else []
        tasks_markup = ""
        if tasks:
            preview = "".join(f"<li>{task_label(row)}</li>" for row in tasks[:3])
            tasks_markup = (
                f'<details><summary>{tr('Рабочие задачи O*NET')}</summary>'
                f'<ul>{preview}</ul><p><a href="/tasks?{urlencode({"role": role})}">'
                f'{tr('Открыть список рабочих задач')}</a></p></details>'
            )
        inventory = (
            f'<section id="baseline" class="panel"><span class="eyebrow">02 / {tr('Отправная точка')}</span>'
            f'<h2>{escape(profession.title)}</h2><details class="role-description">'
            f'<summary>{tr('О профессии')}</summary><p class="muted">{escape(profession.description)}</p></details>'
            f'{tasks_markup}'
            f'<form method="post" action="/#result"><input type="hidden" name="role" value="{escape(role)}">'
            f'<fieldset><legend>{tr('Что я уже умею')}</legend>{skills_markup}{tools_markup}</fieldset>'
            f'<div class="form-action"><button>{tr('Показать, чего не хватает')}</button></div></form></section>'
        )
        if history_enabled:
            label = f"{tr('Сохранить новый срез')}" if records else f"{tr('Сохранить отправную точку')}"
            if from_growth:
                hidden = "".join(
                    f'<input type="hidden" name="{key}" value="{escape(value)}">'
                    for key, value in zip(("market", "since", "until"), growth_sample, strict=True)
                ) if growth_sample else ""
                inventory = inventory.replace(
                    f'<button>{tr("Показать, чего не хватает")}</button>',
                    f'{hidden}<button name="intent" value="save-growth">{tr("Сохранить и вернуться к плану")}</button>',
                    1,
                )
            else:
                inventory = inventory.replace(
                    "</button></div></form>",
                    f'</button><button class="secondary" name="intent" value="save">{label}</button></div></form>',
                    1,
                )
            after += (f'<p><a class="route-cta" href="{escape(growth.link(role, growth_sample))}">'
                      f'{tr("Открыть план развития")}</a></p>')
        linked = next((case for case in CASES.values() if case.role == role and case.key in PRACTICE_TASKS), None)
        if linked and history_enabled:
            evidence = reference.tasks(role, PRACTICE_TASKS[linked.key], limit=1) if reference else []
            basis = (
                f'<details><summary>{tr('Почему это упражнение')}</summary><p class="muted">'
                f'O*NET {PRACTICE_TASKS[linked.key]} · {tr('Рабочая задача, из которой взяли идею:')}</p>'
                f"<p>{task_label(evidence[0])}</p></details>" if evidence else ""
            )
            after += (
                f'<section class="panel"><p class="eyebrow">{tr('СЛЕДУЮЩИЙ ШАГ')}</p>'
                f'<h2>{tr('Попробуй навык в ситуации')}</h2>'
                f'<p><a href="{case_url(linked.key)}">{tr('Открыть практику:')} {tr(linked.label)}</a></p>{basis}</section>'
            )
        report = history_panel(profession, records)
        sections = (after + inventory if compared else inventory + after) + report
        workspace = f'<div class="stack">{sections}</div>'

    source = (f'<a href="{ESCO_URL}">ESCO 1.2.1</a>. {tr('Навыки на украинском или английском.')} '
              if esco else
              f'<a href="https://www.onetcenter.org/database.html">{SOURCE}</a>. {tr('Если перевода нет, показан оригинал.')} ')
    return page_shell(
        f'<ol class="stages" aria-label="{tr('Этапы сверки')}">{steps}</ol>'
        f'<div class="eyebrow">{tr('ПРОФЕССИОНАЛЬНЫЕ НАВЫКИ')}</div><h1>{tr('Мой маршрут')}</h1>'
        f'<p class="muted">{tr('Выбери профессию и сравни её навыки со своими.')}</p>'
        '<section class="panel chooser"><form method="get">'
        f'<label for="role" class="eyebrow">01 / {tr('Целевая профессия')}</label><div class="selector">'
        f'<select name="role" id="role" required><option value="">{tr('Выбрать…')}</option>{opts}</select>'
        f'{chooser_button}</div></form>'
        + (f'<p><a href="/esco">{tr('Поиск в европейском каталоге ESCO')}</a></p>' if reference and reference.has_source("esco") else '')
        + (f'<p><a href="/digital">{tr('Цифровые навыки по уровням · DigComp')}</a></p>'
           if reference and reference.has_source("digcomp") else '')
        + f'{route_link}</section>{workspace}<footer>{tr('Источник:')} {source}'
        + (f'{tr('Срезы доступны в аккаунте.' if accounts.signed_in() else 'Срезы доступны в этом браузере.')}' if history_enabled else f'{tr('Выбор не сохраняется.')}')
        + '</footer>', history_enabled=history_enabled,
    )


def serve_practice(store, token, environ, method):
    if method not in {"GET", "POST"}:
        return "405 Method Not Allowed", error_page(f"{tr('Метод не поддерживается.')}"), []
    try:
        query = parse_qs(environ.get("QUERY_STRING", ""), max_num_fields=8)
        case = CASES.get(query.get("case", ["support"])[0])
        if not case:
            return "404 Not Found", error_page(f"{tr('Ситуация не найдена.')}"), []
        state = route_state(store, token) if case.key in ROUTE_CASES else None
        transfer = TrackState.from_attempts(store.attempts(token)) if case.key in CASE_INDEX else None
        if (state and not state.can_open(case.key)) or (transfer and not transfer.can_open(case.key)):
            return "409 Conflict", page_shell(
                f'<h1>{tr("Этот шаг пока закрыт.")}</h1>'
                + (f'<p><a href="{TRANSFER_URL}">{tr("Вернуться к двум маршрутам")}</a></p>' if transfer else
                   f'<p><a href="/route">{tr("Вернуться к личному маршруту")}</a></p>'),
                history_enabled=True,
            ), []
        recent = store.attempts(token, case.key)
        latest = recent[-1] if recent else None
        skill_path = skill_route.route_for_case(case.key)
        ctx = {}
        if skill_path:
            earlier = next((item for item in store.attempts(token, skill_path.draft)), None)
            ctx = {
                "context_html": skill_route.practice_context(skill_path, case.key, store, token, earlier),
                "return_link": f' <a class="route-cta" href="{escape(skill_path.url)}">{tr("Вернуться к своему маршруту")}</a>',
            }
        if method == "GET":
            if "attempt" in query:
                selected = query["attempt"][0]
                latest = next((item for item in recent if str(item.id) == selected), None)
                if latest is None:
                    return "404 Not Found", error_page(f"{tr('Попытка не найдена.')}"), []
            outcome = None
            if state and latest and state.evidence.get(case.key) == latest:
                if case.key == ADVANCED[-1]:
                    outcome = "Маршрут завершён. Сравни первый и финальный ответы."
                elif case.key in BRANCHES and state.next_case == ADVANCED[0]:
                    outcome = "Открыта глава «От жалобы к плану»."
                elif case.key == "support-triage" and state.next_case == "support-handoff":
                    outcome = "Открыта глава «От решения к результату»."
                elif case.key in ADVANCED[:-1] and state.next_case == ADVANCED[ADVANCED.index(case.key) + 1]:
                    outcome = "Следующее задание открыто."
            if transfer and latest and transfer.evidence.get(case.key) == latest:
                slug, index = CASE_INDEX[case.key]
                if not index and transfer.next_case(slug):
                    outcome = "Следующее задание открыто."
                elif index:
                    outcome = "Маршрут завершён. Итог доступен на общей карте."
            previous_answers = (
                latest.answers if latest and "attempt" not in query and skill_path and case.key == skill_path.revision
                and skill_route.selected(store, token, skill_path.next_key, skill_path.next) else ()
            )
            return "200 OK", page_shell(
                exercise_page(case, answers=previous_answers, latest=latest, route_outcome=outcome, **ctx),
                history_enabled=True,
            ), []
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if not 0 < length <= 16000:
            raise ValueError("Invalid practice size")
        fields = parse_qs(environ["wsgi.input"].read(length).decode("utf-8"), max_num_fields=12)
        answers, error = parse_attempt(fields)
        if error:
            page = exercise_page(case, answers=answers, error=error, latest=latest, **ctx)
            return "422 Unprocessable Entity", page_shell(page, history_enabled=True), []
        profile = store.save_attempt(token, case.key, answers)
        headers = [("Location", f"{case_url(case.key)}#practice-result")]
        if profile != token:
            headers.append(("Set-Cookie", profile_cookie(profile)))
        return "303 See Other", "", headers
    except (ValueError, UnicodeError):
        return "400 Bad Request", error_page(f"{tr('Некорректные параметры.')}"), []


def serve_skill_route(store, token, environ, method):
    if method not in {"GET", "POST"}:
        return "405 Method Not Allowed", error_page(translate("Метод не поддерживается.")), []
    try:
        if environ.get("PATH_INFO") == skill_route.LEGACY_URL:
            slug = skill_route.LEGACY_TRACK
        else:
            query = parse_qs(environ.get("QUERY_STRING", ""), max_num_fields=4)
            slug = query.get("track", [""])[0]
        route = skill_route.ROUTES.get(slug)
        if not route:
            return "404 Not Found", error_page(translate("Маршрут не найден.")), []
        if method == "GET":
            return "200 OK", page_shell(skill_route.render(route, store, token, case_url), history_enabled=True), []
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if not 0 < length <= 256:
            raise ValueError("Invalid route form")
        fields = parse_qs(environ["wsgi.input"].read(length).decode("utf-8"), max_num_fields=1)
        action, value = next(iter(fields.items()), ("", [""]))
        choice = {"start": (route.start_key, route.start), "next": (route.next_key, route.next)}.get(action)
        if not choice or value[0] not in choice[1]:
            raise ValueError("Unknown choice")
        evidence = TrackState.from_attempts(store.attempts(token)).evidence
        if ((action == "start" and route.draft in evidence)
                or (action == "next" and route.revision not in evidence)):
            return "409 Conflict", error_page(translate("Этот шаг пока закрыт.")), []
        profile = store.save_route_choice(token, choice[0], value[0])
        headers = [("Location", route.url)]
        if profile != token:
            headers.append(("Set-Cookie", profile_cookie(profile)))
        return "303 See Other", "", headers
    except (ValueError, UnicodeError):
        return "400 Bad Request", error_page(translate("Некорректные параметры.")), []


def serve_account(auth, store, environ, method, identity, guest, *, closed=False):
    has_guest = bool(guest and (store.history(guest) or store.attempts(guest)
                    or any(store.route_choice(guest, r.start_key) for r in skill_route.ROUTES.values())))
    if method == "GET":
        if not identity:
            return "200 OK", page_shell(accounts.sign_in_form(has_guest, closed=closed), pilot_entry=closed), []
        profile = identity.profile
        last = store.route_choice(profile, "account-last-route")
        if not last:
            latest = next((skill_route.route_for_case(a.case) for a in reversed(store.attempts(profile))
                           if skill_route.route_for_case(a.case)), None)
            last = latest.slug if latest else next(
                (route.slug for route in skill_route.ROUTES.values()
                 if store.route_choice(profile, route.start_key)), None
            )
        current = skill_route.ROUTES.get(last)
        target = current.url if current else "/route" if last == "support" else TRANSFER_URL
        page = (
            '<section id="account-settings" tabindex="-1" class="panel account-panel"><p class="eyebrow">GEN–OS</p>'
            f'<h2>{tr("Мой аккаунт")}</h2><p>{escape(identity.login)}</p>'
            f'<p>{tr("Войди на другом устройстве с тем же ключом, чтобы продолжить.")}</p>'
            f'<p><a href="{escape(target)}">{tr("Продолжить маршрут")}</a></p>'
            f'<p><a href="/history">{tr("История")}</a> · <a href="/opportunities">{tr("Дерево возможностей")}</a></p>'
            f'<form method="post" action="/logout"><button>{tr("Выйти на этом устройстве")}</button></form></section>'
        )
        attempts = store.attempts(profile)
        return "200 OK", page_shell(
            progress_overview.render(store, profile, compact=True, course_summary=course_progress.read_summary(store, profile))
            + start_corner.entry() + skill_lab.dashboard(attempts)
            + learning_chapter.dashboard(learning_chapter.progress(store, profile)) + page
            + possibilities.rewards(attempts), history_enabled=True), []
    if method != "POST":
        return "405 Method Not Allowed", error_page(translate("Метод не поддерживается.")), []
    if identity:
        return "303 See Other", "", [("Location", "/account")]
    try:
        form = accounts.read_form(environ)
        migrate = guest if form.get("move") == ["1"] else None
        session, conflict = auth.sign_in(form.get("login", [""])[0], form.get("key", [""])[0].strip(),
                                         migrate=migrate)
    except (ValueError, UnicodeError):
        return "400 Bad Request", error_page(translate("Некорректные параметры.")), []
    if not session:
        error = ("В аккаунте уже есть прогресс. Войди без переноса: данные браузера останутся на месте."
                 if conflict else "Логин или ключ доступа не подошли.")
        return ("409 Conflict" if conflict else "401 Unauthorized",
                page_shell(accounts.sign_in_form(has_guest, error, closed=closed), pilot_entry=closed), [])
    headers = [("Location", "/account"), ("Set-Cookie", auth.cookie(session, accounts.SESSION_AGE))]
    if migrate:
        headers.append(("Set-Cookie", auth.cookie(name=accounts.COOKIE)))
    return "303 See Other", "", headers



def serve_opportunities(catalog, reference, store, token, environ, method):
    if method not in {"GET", "POST"}:
        return "405 Method Not Allowed", error_page(translate("Метод не поддерживается.")), []
    try:
        args = parse_qs(environ.get("QUERY_STRING", "")[:2048], max_num_fields=6)
        scenario = args.get("scenario", ["balance"])[0]
        if scenario not in possibilities.SCENARIOS:
            raise ValueError("Unknown scenario")
        role = args.get("role", [""])[0].removeprefix("onet:")
        history = store.history(token)
        if not role:
            default = store.route_choice(token, possibilities.PIN) or (history[-1].role if history else "")
            if default and method == "GET":
                return "303 See Other", "", [("Location", possibilities.link(default, scenario=scenario))]
            if method == "POST":
                raise ValueError("A role must be selected")
            return "200 OK", page_shell(
                f'<section class="panel"><h1>{tr("Дерево возможностей")}</h1>'
                f'<p>{tr("Выбери стартовую профессию. Мы покажем общие навыки, пробелы и смежные направления.")}</p>'
                f'<p><a class="route-cta" href="/">{tr("Выбрать профессию")}</a> · <a href="/esco">ESCO</a></p></section>'
                + possibilities.rewards(store.attempts(token)), history_enabled=True,
            ), []
        primary = catalog.get(role)
        if reference and role.startswith("esco:"):
            primary = reference.esco_profession(role, current_locale())
        if not primary:
            return "404 Not Found", error_page(translate("Профессия не найдена.")), []
        if role.startswith("esco:"):
            similar = reference.esco_neighbors(role, current_locale()) if reference else ()
            candidates = {p.key: p for p in similar if p}
            related = ()
        else:
            candidates = catalog
            related = reference.onet_neighbors(role) if reference else ()
        assessed_roles = {role: primary}
        for key in {h.role for h in history} - {role}:
            p = catalog.get(key) or (
                reference.esco_profession(key, current_locale()) if reference and key.startswith("esco:") else None)
            if p:
                assessed_roles[key] = p
        assessed, known = possibilities.inventory(history, store.prefixed_choices(token, possibilities.LEVEL), assessed_roles)
        branches = possibilities.build(primary, candidates, assessed, known, related, scenario=scenario)
        skills = {s.key for b in branches for s, _ in b.entries}
        display = args.get("skill", [""])[0]
        if method == "GET":
            return "200 OK", page_shell(possibilities.render(
                branches, store.attempts(token), len({h.role for h in history}),
                display=display if display in skills else None, scenario=scenario,
            ), history_enabled=True), []
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if not 0 < length <= 5000:
            raise ValueError("Invalid opportunity form")
        form = parse_qs(environ["wsgi.input"].read(length).decode(), max_num_fields=2)
        if any(len(values)!=1 for values in form.values()):
            raise ValueError("Multiple values")
        target = possibilities.link(role, scenario=scenario)
        if set(form) == {"pin"} and form["pin"][0] in {b.profession.key for b in branches}:
            selected = form["pin"][0]
            saved = store.save_route_choice(token, possibilities.PIN, selected)
            target = possibilities.link(selected, scenario=scenario)
        elif form.get("skill", [""])[0] in skills:
            key = form["skill"][0]
            if set(form) == {"skill","level"} and form["level"][0] in {"known","gap"}:
                saved = store.save_route_choice(token, possibilities.LEVEL + key, form["level"][0])
                target += "&" + urlencode({"skill":key}) + "#op-board"
            elif set(form) == {"skill","evidence"} and key in growth.METHODS:
                evidence = form["evidence"][0].strip()
                if not 12 <= len(evidence) <= 600:
                    raise ValueError("Evidence outside bounds")
                saved = store.save_badge_once(token, possibilities.BADGE + possibilities.TASK_FOR[key], evidence)
                target += "#achievements"
            else:
                raise ValueError("Unsupported skill action")
        else:
            raise ValueError("Not a graph node")
        headers = [("Location",target)]
        if saved != token:
            headers.append(("Set-Cookie",profile_cookie(saved)))
        return "303 See Other", "", headers
    except (ValueError, UnicodeError):
        return "400 Bad Request", error_page(translate("Некорректные параметры.")), []


def serve_growth(catalog, reference, snapshot, store, token, environ, method):
    if method not in {"GET", "POST"}:
        return "405 Method Not Allowed", error_page(translate("Метод не поддерживается.")), []
    try:
        query = environ.get("QUERY_STRING", "")
        role = growth.parse_role(query)
        if not role and method == "GET":
            recent = store.route_choice(token, growth.LAST)
            if recent and recent.startswith("/growth?role="):
                return "303 See Other", "", [("Location", recent)]
            return "200 OK", page_shell(
                f'<section class="panel"><h1>{tr("Мой план развития")}</h1>'
                f'<p>{tr("Выбери профессию, для которой хочешь построить план.")}</p>'
                + (f'<p><a href="/market">{tr("Каталог рынка труда")}</a></p>' if snapshot else "")
                + f'<p><a href="/">{tr("Выбрать профессию")}</a></p></section>',
                history_enabled=True,
            ), []
        profession = catalog.get(role)
        if reference and role.startswith("esco:"):
            profession = reference.esco_profession(role, current_locale())
        if profession is None:
            return "404 Not Found", error_page(translate("Профессия не найдена.")), []
        history = store.history(token, role)
        market, sample = growth.describe_sample(snapshot, role, query)
        plan = growth.build_plan(profession, history, store.route_choice(token, growth.focus_key(role)), market, sample)
        action = growth.link(role, sample)
        vector_mode = growth.vectors.selected_mode(
            parse_qs(query[:2048], max_num_fields=6).get("vector", ["balance"])[0], plan.advertisements
        )
        if method == "GET":
            records = store.attempts(token) if plan.assessed else ()
            return "200 OK", page_shell(growth.render(plan, action, records, vector_mode=vector_mode),
                                        history_enabled=True), []
        action += "&" + urlencode({"vector": vector_mode})
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if not 0 < length <= 10_000:
            raise ValueError("Invalid growth form")
        form = parse_qs(environ["wsgi.input"].read(length).decode(), max_num_fields=2)
        if set(form) == {"result", "skill"}:
            if not plan.focus or form["skill"][0] != plan.focus:
                return "409 Conflict", error_page(translate("Этот навык сейчас нельзя выбрать.")), []
            result = form["result"][0].strip()
            if not 8 <= len(result) <= 600:
                return "422 Unprocessable Entity", error_page(translate("Опиши результат: от 8 до 600 символов.")), []
            profile = store.save_attempt(token, growth.evidence_key(plan.focus), [result])
        elif set(form) in ({"focus"}, {"focus", "board"}) and form.get("board", ["1"]) in (["1"], ["inline"]):
            focus = form["focus"][0]
            if focus not in {skill.key for skill in plan.missing}:
                return "409 Conflict", error_page(translate("Этот навык сейчас нельзя выбрать.")), []
            profile = store.save_route_choices(token, {growth.focus_key(role): focus, growth.LAST: action})
        else:
            raise ValueError("Invalid growth action")
        anchor = {"1": "#vector-board", "inline": "#skill-vector"}.get(
            form.get("board", [""])[0], "#growth-focus",
        )
        headers = [("Location", action + anchor)]
        if profile != token:
            headers.append(("Set-Cookie", profile_cookie(profile)))
        return "303 See Other", "", headers
    except (ValueError, UnicodeError):
        return "400 Bad Request", error_page(translate("Некорректные параметры.")), []

def create_app(catalog, store=None, reference=None, *, account_origin=None, market=None,
               closed=False, competency_evidence=None, material_export=(), week_selector=None):
    material_index = material_finder.default_index(material_export)
    auth = accounts.Accounts(store, account_origin) if account_origin and store else None
    if competency_evidence and not closed:
        raise ValueError("Reviewed vacancy excerpts require a closed pilot")
    if closed and not auth:
        raise ValueError("Closed pilot requires accounts")
    def app(environ, start_response):
        status = "200 OK"
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO")
        guest = browser_token(environ) if store and not closed else None
        identity = environ.get("genos.account_identity") if auth else None
        token = identity.profile if identity else guest
        extra_headers = []
        if auth and method == "POST" and environ.get("HTTP_ORIGIN") != auth.origin:
            status, page = "403 Forbidden", error_page(translate("Открой форму на этом сайте и попробуй ещё раз."))
        elif path == "/account" and auth:
            status, page, extra_headers = serve_account(auth, store, environ, method, identity, guest, closed=closed)
        elif path == "/logout" and auth:
            if method == "POST":
                auth.sign_out(environ)
                status, page = "303 See Other", ""
                extra_headers = [("Location", "/account"), ("Set-Cookie", auth.cookie())]
            else:
                status, page = "405 Method Not Allowed", error_page(translate("Метод не поддерживается."))
        elif closed and not identity:
            if method in {"GET", "HEAD"}:
                status, page = "303 See Other", ""
                extra_headers = [("Location", "/account?" + urlencode({"lang": current_locale()}))]
            else:
                status, page = "401 Unauthorized", error_page(translate("Войти в GEN-OS"))
        elif path == progress_overview.PATH and auth:
            if not identity:
                status, page = "303 See Other", ""
                extra_headers = [("Location", "/account?" + urlencode({"lang": current_locale()}))]
            elif method not in {"GET", "HEAD"}:
                status, page = "405 Method Not Allowed", error_page(tr("Метод не поддерживается."))
                extra_headers = [("Allow", "GET, HEAD")]
            else:
                page = page_shell(progress_overview.render(
                    store, identity.profile, course_summary=course_progress.read_summary(store, identity.profile)),
                    history_enabled=True)
        elif path == course_progress.PATH and auth:
            status, body, extra_headers = course_progress.serve(store, auth, identity, environ, method)
            page = (page_shell(body, history_enabled=True) if status.startswith("200")
                    else error_page(body) if body else "")
        elif path in start_corner.START_PATHS:
            status, body, extra_headers = start_corner.serve(
                path, store, auth, identity, environ, method, week_selector)
            page = (page_shell(body, history_enabled=True) if status.startswith("200")
                    else error_page(body) if body else "")
        elif path in cabinet.ASSETS and method in {"GET", "HEAD"}:
            asset = cabinet.ASSETS[path]
            start_response("200 OK", [("Content-Type", "text/javascript; charset=utf-8"),
                         ("Content-Length", str(len(asset))), ("Cache-Control", "no-store")])
            return [asset if method == "GET" else b""]
        elif path == possibilities.PATH and store:
            status, page, extra_headers = serve_opportunities(catalog, reference, store, token, environ, method)
        elif path == growth.PATH and store:
            status, page, extra_headers = serve_growth(catalog, reference, market, store, token, environ, method)
        elif path in {learning_chapter.PATH, skill_lab.PATH} and store:
            try:
                origin = auth.origin if auth else application_uri(environ).rstrip("/")
                serve_learning = skill_lab.serve if path == skill_lab.PATH else learning_chapter.serve
                status, body, extra_headers = serve_learning(
                    store, token, environ, method,
                    allowed_origin=environ.get("HTTP_ORIGIN") == origin)
                page = page_shell(body, history_enabled=True) if body else ""
            except (ValueError, UnicodeError):
                status, page = "400 Bad Request", error_page(tr("Некорректные параметры."))
        elif path == material_finder.PATH:
            if method not in {"GET", "HEAD"}:
                status, page = "405 Method Not Allowed", error_page(tr("Метод не поддерживается."))
            else:
                try:
                    status, body = material_finder.render(
                        material_index, catalog, reference, environ.get("QUERY_STRING", ""))
                    page = page_shell(body, history_enabled=store is not None)
                except ValueError:
                    status, page = "400 Bad Request", error_page(tr("Некорректные параметры."))
        elif path == learning.PATH:
            if method not in {"GET", "HEAD"}:
                status, page = "405 Method Not Allowed", error_page(tr("Метод не поддерживается."))
            else:
                try:
                    entry = (learning_chapter.library_entry(learning_chapter.progress(store, token))
                             + skill_lab.library_entry()) if store else ""
                    page = page_shell(learning.catalogue(environ.get("QUERY_STRING", ""), chapter_entry=entry,
                                                         finder_entry=material_finder.link()),
                                      history_enabled=store is not None)
                except ValueError:
                    status, page = "400 Bad Request", error_page(tr("Некорректные параметры."))
        elif path == competency_map.PATH and store:
            if method != "GET":
                status, page = "405 Method Not Allowed", error_page(tr("Метод не поддерживается."))
            else:
                try:
                    args = competency_map.args(environ.get("QUERY_STRING", ""))
                    available = tuple(code for code in competency_map.DATA if code in catalog)
                    role = args.get("role", [available[0] if available else ""])[0]
                    if role not in available:
                        status, page = "404 Not Found", error_page(tr("Карта для этой профессии пока не собрана."))
                    else:
                        status, content = competency_map.render(
                            catalog[role], args, store.history(token, role), store.attempts(token), available=available,
                            evidence_by_role=competency_evidence)
                        page = page_shell(content, history_enabled=True)
                except ValueError:
                    status, page = "400 Bad Request", error_page(tr("Некорректные параметры."))
        elif path == "/market" and market:
            if method != "GET":
                status, page = "405 Method Not Allowed", error_page(translate("Метод не поддерживается."))
            else:
                try:
                    page = page_shell(market_view.render(market, environ.get("QUERY_STRING", ""), growth_enabled=store is not None),
                                      history_enabled=store is not None)
                except ValueError:
                    status, page = "400 Bad Request", error_page(translate("Некорректные параметры."))
        elif path == "/history" and store and method == "GET":
            records = store.history(token)
            supplemental = {}
            if reference:
                for role in {item.role for item in records if item.role.startswith("esco:")}:
                    if profession := reference.esco_profession(role, current_locale()):
                        supplemental[role] = profession
            page = history_page({**catalog, **supplemental}, records, store.attempts(token))
        elif path == work_practice.PATH and store:
            try:
                status, page, extra_headers = work_practice.serve(store, token, environ, method)
                if page:
                    page = page_shell(page, history_enabled=True)
            except (ValueError, UnicodeError):
                status, page = "400 Bad Request", error_page(translate("Некорректные параметры."))
        elif path == "/route" and store:
            state = route_state(store, token)
            if method == "GET":
                if identity:
                    store.save_route_choice(token, "account-last-route", "support")
                page = page_shell(route_page(state), history_enabled=True)
            elif method == "POST":
                try:
                    length = int(environ.get("CONTENT_LENGTH") or 0)
                    if not 0 < length <= 256:
                        raise ValueError("Invalid direction form")
                    fields = parse_qs(environ["wsgi.input"].read(length).decode("utf-8"), max_num_fields=1)
                    direction = fields.get("direction", [""])[0]
                    if direction not in BRANCHES:
                        raise ValueError("Unknown direction")
                    if not state.can_choose:
                        status = "409 Conflict"
                        page = page_shell(
                            f'<p role="alert">{tr("Выбор откроется после первых двух практик.")}</p>'
                            + route_page(state), history_enabled=True,
                        )
                    else:
                        store.save_route_choice(token, ROUTE_KEY, direction)
                        extra_headers.append(("Location", "/route"))
                        status, page = "303 See Other", ""
                except (ValueError, UnicodeError):
                    status, page = "400 Bad Request", error_page(translate("Некорректные параметры."))
            else:
                status, page = "405 Method Not Allowed", error_page(translate("Метод не поддерживается."))
        elif path in {skill_route.URL, skill_route.LEGACY_URL} and store:
            status, page, extra_headers = serve_skill_route(store, token, environ, method)
            if identity and status == "200 OK" and method == "GET":
                track = (skill_route.LEGACY_TRACK if path == skill_route.LEGACY_URL
                         else parse_qs(environ.get("QUERY_STRING", ""), max_num_fields=4)["track"][0])
                store.save_route_choice(token, "account-last-route", track)
        elif path == TRANSFER_URL and store:
            if method == "GET":
                page = page_shell(overview(TrackState.from_attempts(store.attempts(token)), case_url,
                                           {slug: route.url for slug, route in skill_route.ROUTES.items()}),
                                  history_enabled=True)
            else:
                status, page = "405 Method Not Allowed", error_page(translate("Метод не поддерживается."))
        elif path == "/practice" and store:
            status, page, extra_headers = serve_practice(store, token, environ, method)
        elif path in {"/tasks", "/esco", "/digital"} and reference and method == "GET":
            try:
                fields = parse_qs(environ.get("QUERY_STRING", ""), max_num_fields=4)
                if path == "/esco":
                    page = esco_page(reference, fields.get("q", [""])[0][:100])
                elif path == "/digital":
                    competence = fields.get("competence", [""])[0]
                    if competence and not any(row["@id"] == competence for row in reference.digital_skills()):
                        status, page = "404 Not Found", error_page(f"{tr('Компетенция не найдена.')}")
                    else:
                        page = digital_page(reference, competence)
                else:
                    role = fields.get("role", [""])[0]
                    offset = int(fields.get("offset", ["0"])[0])
                    if offset < 0 or offset > 10000 or offset % 20:
                        raise ValueError("Invalid offset")
                    if role not in catalog:
                        status, page = "404 Not Found", error_page(f"{tr('Профессия не найдена.')}")
                    else:
                        page = task_page(catalog[role], reference, offset, can_practice=store is not None)
            except ValueError:
                status, page = "400 Bad Request", error_page(f"{tr('Некорректные параметры.')}")
        elif path != "/":
            status, page = "404 Not Found", error_page(f"{tr('Страница не найдена.')}")
        elif method not in {"GET", "POST"}:
            status, page = "405 Method Not Allowed", error_page(f"{tr('Метод не поддерживается.')}")
        else:
            try:
                length = int(environ.get("CONTENT_LENGTH") or 0)
                if not 0 <= length <= 65536:
                    raise ValueError("Invalid size")
                if method == "POST":
                    content = environ["wsgi.input"].read(length).decode("utf-8")
                else:
                    content = environ.get("QUERY_STRING", "")
                fields = parse_qs(content, max_num_fields=512)
                role = fields.get("role", [""])[0]
                view = catalog
                if reference and role.startswith("esco:"):
                    profession = reference.esco_profession(role, current_locale())
                    if profession:
                        view = {**catalog, role: profession}
                if role and role not in view:
                    status, page = "404 Not Found", error_page(f"{tr('Профессия не найдена.')}")
                else:
                    records = store.history(token, role) if store and role else ()
                    selected = (
                        fields.get("skill", ()) if method == "POST"
                        else records[-1].skills if records else ()
                    )
                    intent = fields.get("intent", [""])[0]
                    from_growth = fields.get("from_growth") == ["1"] or intent == "save-growth"
                    growth_sample = None
                    if market and from_growth and "market" in fields:
                        sample_fields = {k: fields[k][0] for k in ("market", "since", "until") if k in fields}
                        growth_sample = market_view.fields(urlencode(sample_fields))[:3]
                    if store and method == "POST" and intent in {"save", "save-growth"} and role:
                        allowed = {skill.key for skill in view[role].skills}
                        saved = store.save(token, role, allowed.intersection(selected))
                        target = (growth.link(role, growth_sample) if intent == "save-growth" else
                                  "/?" + urlencode({"role": role}) + "#history-result")
                        extra_headers.append(("Location", target))
                        if saved != token:
                            extra_headers.append(("Set-Cookie", profile_cookie(saved)))
                        status, page = "303 See Other", ""
                    else:
                        page = render(view, role, selected, compared=method == "POST",
                                      history_enabled=store is not None, records=records, reference=reference,
                                      market_enabled=market is not None, growth_sample=growth_sample, from_growth=from_growth)
            except (UnicodeError, ValueError):
                status, page = "400 Bad Request", error_page(f"{tr('Некорректные параметры.')}")
        body = page.encode("utf-8")
        headers = [("Content-Type", "text/html; charset=utf-8"),
                   ("Content-Length", str(len(body))), ("Cache-Control", "no-store")]
        if status.startswith("405"):
            headers.append(("Allow", "GET, POST"))
        start_response(status, headers + extra_headers)
        return [body]
    return localize_request(auth.wrap(app) if auth else app)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive", default=ARCHIVE)
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--progress-db", type=Path, default=Path.home() / ".local/share/genos/progress.sqlite3")
    parser.add_argument("--catalog-db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--esco-archive", type=Path)
    parser.add_argument("--material-index", type=Path, help="Optional reviewed learning metadata export (JSON)")
    parser.add_argument("--market-db", type=Path, help="Optional, separately built job-market snapshot")
    parser.add_argument("--competency-review-db", type=Path)
    parser.add_argument("--competency-decisions", type=Path)
    parser.add_argument("--import-only", action="store_true")
    parser.add_argument("--account-origin", help="Enable closed pilot accounts for this exact browser origin")
    admin = parser.add_mutually_exclusive_group()
    admin.add_argument("--issue-access", metavar="LOGIN")
    admin.add_argument("--rotate-access", metavar="LOGIN")
    admin.add_argument("--revoke-access", metavar="LOGIN")
    args = parser.parse_args()
    if args.catalog_db.resolve() == args.progress_db.resolve():
        parser.error("Catalogue and progress databases must be distinct")
    if args.issue_access or args.rotate_access or args.revoke_access:
        try:
            auth = accounts.Accounts(ProgressStore(args.progress_db), args.account_origin or "http://127.0.0.1:8090")
            if args.revoke_access:
                auth.revoke(args.revoke_access)
                print("Access revoked.")
            else:
                print(auth.issue(args.issue_access or args.rotate_access, replace=bool(args.rotate_access)))
        except ValueError as exc:
            parser.error(str(exc))
        return
    esco = args.esco_archive or (ESCO_ARCHIVE if ESCO_ARCHIVE.is_file() else None)
    digcomp = DIGCOMP_ARCHIVE if DIGCOMP_ARCHIVE.is_file() else None
    rebuild(args.catalog_db, args.archive, esco, digcomp)
    reference = Reference(args.catalog_db)
    if args.import_only:
        from json import dumps
        print(dumps(reference.counts(), ensure_ascii=False, indent=2, sort_keys=True))
        return
    catalog = reference.onet_catalog()
    market = MarketSnapshot(args.market_db) if args.market_db else None
    if bool(args.competency_review_db) != bool(args.competency_decisions):
        parser.error("Both competency review files must be passed together")
    evidence = None
    if args.competency_review_db:
        if not args.account_origin:
            parser.error("Approved vacancy excerpts require closed pilot accounts")
        try:
            evidence = competency_map.load_approved(args.competency_review_db, args.competency_decisions)
        except (ValueError, OSError, sqlite3.Error) as exc:
            parser.error(str(exc))
    try:
        extras = material_finder.load_export(args.material_index) if args.material_index else ()
        app = create_app(catalog, ProgressStore(args.progress_db), reference,
                         account_origin=args.account_origin, market=market,
                         closed=bool(evidence), competency_evidence=evidence, material_export=extras)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    with make_server("127.0.0.1", args.port, app) as server:
        print(f"GEN-OS: http://127.0.0.1:{server.server_port}/")
        server.serve_forever()


if __name__ == "__main__":
    main()
