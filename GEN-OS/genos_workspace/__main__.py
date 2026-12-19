"""Local-only browser preview: role, skill inventory and remaining skills."""

from argparse import ArgumentParser
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode
from wsgiref.simple_server import make_server

from .catalog import ARCHIVE, SOURCE
from .practice import CASES, case_url, exercise_page, parse_attempt
from .reference import (
    DEFAULT_DB, DIGCOMP_ARCHIVE, DIGCOMP_URL, ESCO_ARCHIVE, ESCO_URL, Reference, rebuild,
)
from .progress import ProgressStore, browser_token, profile_cookie

STYLE = Path(__file__).with_name("workspace.css").read_text(encoding="utf-8")
def page_shell(content, *, history_enabled=False):
    history_link = (
        '<nav class="portal-links" aria-label="Разделы кабинета"><a href="/practice">Практика</a>'
        '<a href="/history">История</a></nav>' if history_enabled else ""
    )
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>GEN-OS · Кабинет развития</title><style>{STYLE}</style></head><body>'
        '<main><header class="brand"><a class="brand-title" href="/">GEN–OS</a>'
        f'<small>ЛИЧНЫЙ КАБИНЕТ<br>ЛОКАЛЬНЫЙ ПРОТОТИП</small>{history_link}</header>'
        f'{content}</main></body></html>'
    )


def error_page(message):
    return page_shell(
        '<section class="panel"><span class="eyebrow error">Не удалось открыть запрос</span>'
        f'<h1>{escape(message)}</h1><p><a href="/">Вернуться к маршруту</a></p></section>'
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
        '<span class="eyebrow">ЖУРНАЛ САМООЦЕНКИ</span><h2>Было → стало</h2>'
        f'<p><strong>{len(first.skills)}</strong> на старте → <strong>{len(latest.skills)}</strong> сейчас</p>'
        f'<p class="muted">Старт: {escape(first.date[:10])} · Срезов: {len(records)}. '
        'Дата в UTC. Это изменения в твоих отметках, а не подтверждение освоения навыка.</p>'
        f'{changes("Добавил отметки", added)}{changes("Снял отметки", removed)}'
        '<p><a href="/history">Открыть историю</a></p></section>'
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
            f'<dd><strong>{count}</strong> отмечено'
            f'<time datetime="{escape(snap.date)}">{escape(snap.date[:10])}</time></dd></div>'
        )

    readings = (
        reading("ПЕРВЫЙ СРЕЗ", current, last, "is-current") if single else
        reading("СТАРТ", baseline, first) + reading("ТЕКУЩИЙ СРЕЗ", current, last, "is-current")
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
            f'<li>{escape(p.date[:10])} · {len(p.skills)} отмечено'
            + (" · отправная точка" if i == 0 else "") + "</li>"
            for i, p in enumerate(points)
        )
        accessible_name = escape(f"Открыть маршрут: {name}")
        sections.append(
            '<article class="route-card">'
            '<div class="route-head"><div><p class="eyebrow">СОХРАНЁННЫЙ МАРШРУТ</p>'
            f'<h2>{escape(name)}</h2></div><span class="route-ornament" aria-hidden="true"></span></div>'
            '<div class="route-stats">'
            f'<span>Срезов: <strong>{len(points)}</strong></span>'
            f'<span>Последний срез <time datetime="{escape(points[-1].date)}">'
            f'{escape(points[-1].date[:10])}</time></span></div>'
            f'{route_track(points)}<details class="route-details"><summary>Все срезы</summary>'
            f'<ol class="route-timeline">{rows}</ol></details>'
            f'<a class="route-cta" aria-label="{accessible_name}" href="{href}">'
            'Открыть маршрут</a></article>'
        )
    if attempts:
        rows = "".join(
            f'<li><time datetime="{escape(item.date)}">{escape(item.date[:10])}</time> · '
            f'<a href="{escape(case_url(item.case))}&amp;attempt={item.id}#practice-result">{escape(CASES[item.case].label)}</a></li>'
            for item in reversed(attempts) if item.case in CASES
        )
        journal = f'<section class="panel"><h2>Практика</h2><ol>{rows}</ol></section>'
    else:
        journal = ""
    empty = '<p class="muted">Пока нет срезов. Выбери профессию и сохрани отправную точку.</p>'
    return page_shell(
        '<span class="eyebrow">МОЙ МАРШРУТ</span><h1>История</h1>'
        '<p>Первый срез остаётся отправной точкой. Даты показаны в UTC.</p>'
        '<p><a href="/">Вернуться к маршруту</a></p>'
        + ("".join(sections) if sections else empty) + journal,
        history_enabled=True,
    )


PRACTICE_TASKS = {"support": "1282", "design": "305"}


def task_page(profession, reference, offset):
    role = profession.key
    rows = reference.tasks(role, offset=offset, limit=21)
    items = "".join(f'<li lang="en">{escape(row["Task"])}</li>' for row in rows[:20])
    prior = urlencode({"role": role, "offset": max(0, offset - 20)})
    following = urlencode({"role": role, "offset": offset + 20})
    pagination = (
        (f'<a href="/tasks?{escape(prior)}">Назад по списку</a> ' if offset else "")
        + (f'<a href="/tasks?{escape(following)}">Следующие задачи</a>' if len(rows) > 20 else "")
    )
    return page_shell(
        '<p class="eyebrow">МОЙ МАРШРУТ / РАБОЧИЕ ЗАДАЧИ</p>'
        f'<h1>{escape(profession.title)}</h1><section class="panel">'
        '<h2>Что делают на работе</h2>'
        '<p class="muted">O*NET 30.3, США. Описание работы, не инструкция и не требование для допуска.</p>'
        + (f'<ol start="{offset+1}">{items}</ol>' if items else '<p>Нет задач на этой странице.</p>')
        + f'<p>{pagination}</p><a href="/?{urlencode({"role": role})}">Вернуться к навыкам</a></section>'
    )


def esco_page(reference, query):
    results = "".join(
        f'<li><a href="/?{urlencode({"role": "esco:" + key})}">{escape(label)}</a>'
        + (f' <span class="muted" lang="en">· {escape(original)}</span>' if original != label else "")
        + '</li>' for key, label, original in reference.esco_search(query)
    )
    return page_shell(
        '<p class="eyebrow">МОЙ МАРШРУТ / КАТАЛОГ ЕС</p><h1>Профессии ESCO</h1>'
        '<section class="panel"><form class="reference-search" action="/esco"><label for="esco-q">Название на украинском или английском</label>'
        f'<input id="esco-q" type="search" name="q" minlength="2" maxlength="100" required value="{escape(query)}">'
        '<button>Найти профессию</button></form>'
        + (f'<ul class="reference-results">{results}</ul>' if results else '<p>Нет результатов. Попробуй другое название.</p>' if query else '')
        + f'<p class="muted">До 40 совпадений. Источник: <a href="{ESCO_URL}">ESCO 1.2.1</a>.</p>'
        '<a href="/">Мой маршрут</a></section>'
    )


def digital_page(reference, competence):
    index = reference.digital_skills()
    if competence:
        description = next(item for item in index if item["@id"] == competence)
        title = description["name"]
        levels = {"Basic": "Базовый", "Intermediate": "Средний",
                  "Advanced": "Продвинутый", "HighlyAdvanced": "Экспертный"}
        groups = {}
        for row in reference.digital_skills(competence):
            level = row.get("four_levels_proficiency_name", "").split("/")[-1]
            groups.setdefault(level, []).append(f'<li lang="en">{escape(row["description"])}</li>')
        listings = "".join(
            f'<details{" open" if i==0 else ""}><summary>{name} · {len(groups[level])}</summary>'
            f'<ul class="reference-results">{"".join(groups[level])}</ul></details>'
            for i, (level, name) in enumerate(levels.items()) if level in groups
        )
        listings += "".join(
            f'<details><summary>{escape(level or "Без уровня")}</summary>'
            f'<ul class="reference-results">{"".join(rows)}</ul></details>'
            for level, rows in groups.items() if level not in levels
        )
        listings += '<p><a href="/digital">Все компетенции</a></p>'
    else:
        title = "Цифровые навыки по уровням"
        listings = '<ul class="reference-results">' + "".join(
            f'<li><a href="/digital?{urlencode({"competence": row["@id"]})}" lang="en">{escape(row["name"])}</a></li>'
            for row in index
        ) + '</ul>'
    return page_shell(
        '<p class="eyebrow">МОЙ МАРШРУТ / ЦИФРОВЫЕ НАВЫКИ</p>'
        f'<h1>{escape(title)}</h1><section class="panel">'
        '<p>Что человек может знать и делать на каждом уровне. Это не курсы и не оценка.</p>'
        f'{listings}<p class="muted">Источник: <a href="{DIGCOMP_URL}">DigComp 3.0, JRC Европейской комиссии</a>. '
        'Формулировки на английском.</p><a href="/">Мой маршрут</a></section>'
    )


def render(catalog, role="", selected=(), compared=False, history_enabled=False, records=(), reference=None):
    profession = catalog.get(role)
    stage = 2 if profession and compared else 1 if profession else 0
    steps = "".join(
        f'<li{" aria-current=step" if index == stage else ""}>{index + 1:02d} {name}</li>'
        for index, name in enumerate(("Цель", "Навыки", "Сверка"))
    )
    opts = "".join(
        f'<option value="{escape(p.key)}"{" selected" if p.key == role else ""}>'
        f'{escape(p.title)}</option>'
        for p in sorted(catalog.values(), key=lambda item: (item.title.casefold(), item.key))
    )
    esco = role.startswith("esco:")
    if esco and profession:
        opts = f'<option value="{escape(role)}" selected>{escape(profession.title)}</option>' + opts
    chooser_button = ('<button class="secondary">Открыть навыки</button>' if profession
                      else '<button>Открыть навыки</button>')
    workspace = ""
    if profession:
        skills = profession.skills
        known = set(selected).intersection(skill.key for skill in skills)
        unknown = [skill for skill in skills if skill.key not in known]

        def check(skill):
            return (
                '<label class="skill">'
                f'<input type="checkbox" name="skill" value="{escape(skill.key)}"'
                f'{" checked" if skill.key in known else ""}>{escape(skill.name)}{" · основной" if skill.kind == "essential" else " · дополнительный" if skill.kind == "optional" else ""}</label>'
            )

        skills_markup = "".join(check(skill) for skill in skills if skill.kind != "tool")
        tools_markup = "".join(check(skill) for skill in skills if skill.kind == "tool")
        if tools_markup:
            tools_markup = (
                f'<details{" open" if any(s.key in known and s.kind == "tool" for s in skills) else ""}>'
                f'<summary>Инструменты</summary>{tools_markup}</details>'
            )
        after = ""
        if compared:
            names = "".join(f"<li>{escape(skill.name)}</li>" for skill in unknown[:10])
            if skills:
                content = (
                    f'<div class="metrics"><p class="metric">{len(known)} <span>уже отмечено</span></p>'
                    '<div class="measure"><label class="meter-label" for="skill-count">'
                    f'Отмечено <strong>{len(known)} / {len(skills)}</strong></label>'
                    f'<meter id="skill-count" min="0" max="{len(skills)}" value="{len(known)}"></meter>'
                    '</div></div>'
                )
                if unknown:
                    content += (
                        f'<p class="muted">Не отмечено: {len(unknown)} навыков и инструментов.</p>'
                        f'<h3>Из списка профессии</h3><p class="muted">До десяти записей по порядку каталога.</p>'
                        f'<ul>{names}</ul>'
                    )
                else:
                    content += "<p>Все показанные навыки и инструменты отмечены.</p>"
            else:
                content = "<p>Для этой профессии в выбранных таблицах нет связей.</p>"
            after = (
                '<section id="result" class="panel result is-current" tabindex="-1">'
                '<span class="eyebrow">03 / Сверка с каталогом</span><h2>Чего не хватает</h2>'
                f'{content}<p class="muted">Это самооценка, не оценка пригодности. '
                'Курсы пока не подключены.</p></section>'
            )
        else:
            after = (
                '<section class="panel result"><span class="eyebrow">03 / Следующий шаг</span>'
                '<h2>Сверь навыки с целью</h2><p class="muted">Отметь, что уже умеешь. '
                'После сверки здесь появятся навыки и инструменты, которых ещё нет в твоём списке.</p>'
                '</section>'
            )

        tasks = reference.tasks(role, limit=4) if reference and not esco else []
        tasks_markup = ""
        if tasks:
            preview = "".join(f'<li lang="en">{escape(row["Task"])}</li>' for row in tasks[:3])
            tasks_markup = (
                '<details><summary>Рабочие задачи O*NET</summary>'
                f'<ul>{preview}</ul><p><a href="/tasks?{urlencode({"role": role})}">'
                'Открыть список рабочих задач</a></p></details>'
            )
        inventory = (
            '<section class="panel"><span class="eyebrow">02 / Отправная точка</span>'
            f'<h2>{escape(profession.title)}</h2><details class="role-description">'
            f'<summary>О профессии</summary><p class="muted">{escape(profession.description)}</p></details>'
            f'{tasks_markup}'
            f'<form method="post" action="/#result"><input type="hidden" name="role" value="{escape(role)}">'
            f'<fieldset><legend>Что я уже умею</legend>{skills_markup}{tools_markup}</fieldset>'
            '<div class="form-action"><button>Показать, чего не хватает</button></div></form></section>'
        )
        if history_enabled:
            label = "Сохранить новый срез" if records else "Сохранить отправную точку"
            inventory = inventory.replace(
                "</button></div></form>",
                f'</button><button class="secondary" name="intent" value="save">{label}</button></div></form>',
                1,
            )
        linked = next((case for case in CASES.values() if case.role == role), None)
        if linked and history_enabled:
            evidence = reference.tasks(role, PRACTICE_TASKS[linked.key], limit=1) if reference else []
            basis = (
                '<details><summary>Почему это упражнение</summary><p class="muted">'
                f'O*NET {PRACTICE_TASKS[linked.key]} · Рабочая задача, из которой взяли идею:</p>'
                f'<p lang="en">{escape(evidence[0]["Task"])}</p></details>' if evidence else ""
            )
            after += (
                '<section class="panel"><p class="eyebrow">СЛЕДУЮЩИЙ ШАГ</p>'
                '<h2>Попробуй навык в ситуации</h2>'
                f'<p><a href="{case_url(linked.key)}">Открыть практику: {linked.label}</a></p>{basis}</section>'
            )
        report = history_panel(profession, records)
        sections = (after + inventory if compared else inventory + after) + report
        workspace = f'<div class="stack">{sections}</div>'

    source = (f'<a href="{ESCO_URL}">ESCO 1.2.1</a>. Навыки на украинском или английском. '
              if esco else
              f'<a href="https://www.onetcenter.org/database.html">{SOURCE}</a>. Данные источника на английском. ')
    return page_shell(
        f'<ol class="stages" aria-label="Этапы сверки">{steps}</ol>'
        '<div class="eyebrow">ПРОФЕССИОНАЛЬНЫЕ НАВЫКИ</div><h1>Мой маршрут</h1>'
        '<p class="muted">Выбери профессию и сравни её навыки со своими.</p>'
        '<section class="panel chooser"><form method="get">'
        '<label for="role" class="eyebrow">01 / Целевая профессия</label><div class="selector">'
        f'<select name="role" id="role" required><option value="">Выбрать…</option>{opts}</select>'
        f'{chooser_button}</div></form>'
        + ('<p><a href="/esco">Поиск в европейском каталоге ESCO</a></p>' if reference and reference.has_source("esco") else '')
        + ('<p><a href="/digital">Цифровые навыки по уровням · DigComp</a></p>'
           if reference and reference.has_source("digcomp") else '')
        + f'</section>{workspace}<footer>Источник: {source}'
        + ('Срезы доступны в этом браузере.' if history_enabled else 'Выбор не сохраняется.')
        + '</footer>', history_enabled=history_enabled,
    )


def serve_practice(store, token, environ, method):
    if method not in {"GET", "POST"}:
        return "405 Method Not Allowed", error_page("Метод не поддерживается."), []
    try:
        query = parse_qs(environ.get("QUERY_STRING", ""), max_num_fields=8)
        case = CASES.get(query.get("case", ["support"])[0])
        if not case:
            return "404 Not Found", error_page("Ситуация не найдена."), []
        recent = store.attempts(token, case.key)
        latest = recent[-1] if recent else None
        if method == "GET":
            if "attempt" in query:
                selected = query["attempt"][0]
                latest = next((item for item in recent if str(item.id) == selected), None)
                if latest is None:
                    return "404 Not Found", error_page("Попытка не найдена."), []
            return "200 OK", page_shell(exercise_page(case, latest=latest), history_enabled=True), []
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if not 0 < length <= 16000:
            raise ValueError("Invalid practice size")
        fields = parse_qs(environ["wsgi.input"].read(length).decode("utf-8"), max_num_fields=12)
        answers, error = parse_attempt(fields)
        if error:
            page = exercise_page(case, answers=answers, error=error, latest=latest)
            return "422 Unprocessable Entity", page_shell(page, history_enabled=True), []
        profile = store.save_attempt(token, case.key, answers)
        headers = [("Location", f"{case_url(case.key)}#practice-result")]
        if profile != token:
            headers.append(("Set-Cookie", profile_cookie(profile)))
        return "303 See Other", "", headers
    except (ValueError, UnicodeError):
        return "400 Bad Request", error_page("Некорректные параметры."), []


def create_app(catalog, store=None, reference=None):
    def app(environ, start_response):
        status = "200 OK"
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO")
        token = browser_token(environ) if store else None
        extra_headers = []
        if path == "/history" and store and method == "GET":
            records = store.history(token)
            supplemental = {}
            if reference:
                for role in {item.role for item in records if item.role.startswith("esco:")}:
                    if profession := reference.esco_profession(role):
                        supplemental[role] = profession
            page = history_page({**catalog, **supplemental}, records, store.attempts(token))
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
                        status, page = "404 Not Found", error_page("Компетенция не найдена.")
                    else:
                        page = digital_page(reference, competence)
                else:
                    role = fields.get("role", [""])[0]
                    offset = int(fields.get("offset", ["0"])[0])
                    if offset < 0 or offset > 10000 or offset % 20:
                        raise ValueError("Invalid offset")
                    if role not in catalog:
                        status, page = "404 Not Found", error_page("Профессия не найдена.")
                    else:
                        page = task_page(catalog[role], reference, offset)
            except ValueError:
                status, page = "400 Bad Request", error_page("Некорректные параметры.")
        elif path != "/":
            status, page = "404 Not Found", error_page("Страница не найдена.")
        elif method not in {"GET", "POST"}:
            status, page = "405 Method Not Allowed", error_page("Метод не поддерживается.")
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
                    profession = reference.esco_profession(role)
                    if profession:
                        view = {**catalog, role: profession}
                if role and role not in view:
                    status, page = "404 Not Found", error_page("Профессия не найдена.")
                else:
                    records = store.history(token, role) if store and role else ()
                    selected = (
                        fields.get("skill", ()) if method == "POST"
                        else records[-1].skills if records else ()
                    )
                    if store and method == "POST" and fields.get("intent") == ["save"] and role:
                        allowed = {skill.key for skill in view[role].skills}
                        saved = store.save(token, role, allowed.intersection(selected))
                        extra_headers.append(("Location", "/?" + urlencode({"role": role}) + "#history-result"))
                        if saved != token:
                            extra_headers.append(("Set-Cookie", profile_cookie(saved)))
                        status, page = "303 See Other", ""
                    else:
                        page = render(view, role, selected, compared=method == "POST",
                                      history_enabled=store is not None, records=records, reference=reference)
            except (UnicodeError, ValueError):
                status, page = "400 Bad Request", error_page("Некорректные параметры.")
        body = page.encode("utf-8")
        headers = [("Content-Type", "text/html; charset=utf-8"),
                   ("Content-Length", str(len(body))), ("Cache-Control", "no-store")]
        if status.startswith("405"):
            headers.append(("Allow", "GET, POST"))
        start_response(status, headers + extra_headers)
        return [body]
    return app


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive", default=ARCHIVE)
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--progress-db", type=Path, default=Path.home() / ".local/share/genos/progress.sqlite3")
    parser.add_argument("--catalog-db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--esco-archive", type=Path)
    parser.add_argument("--import-only", action="store_true")
    args = parser.parse_args()
    if args.catalog_db.resolve() == args.progress_db.resolve():
        parser.error("Catalogue and progress databases must be distinct")
    esco = args.esco_archive or (ESCO_ARCHIVE if ESCO_ARCHIVE.is_file() else None)
    digcomp = DIGCOMP_ARCHIVE if DIGCOMP_ARCHIVE.is_file() else None
    rebuild(args.catalog_db, args.archive, esco, digcomp)
    reference = Reference(args.catalog_db)
    if args.import_only:
        from json import dumps
        print(dumps(reference.counts(), ensure_ascii=False, indent=2, sort_keys=True))
        return
    catalog = reference.onet_catalog()
    with make_server("127.0.0.1", args.port,
                     create_app(catalog, ProgressStore(args.progress_db), reference)) as server:
        print(f"GEN-OS: http://127.0.0.1:{server.server_port}/")
        server.serve_forever()


if __name__ == "__main__":
    main()
