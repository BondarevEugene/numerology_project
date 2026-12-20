"""Reusable compare-and-report practice on approved fictional inputs."""

from dataclasses import dataclass
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode

from . import learning
from .i18n import current_locale, tr
from .progress import profile_cookie

PATH = "/work-practice"
PREFIX = "work-practice:"
LABELS = json.loads(Path(__file__).with_name("activity_labels.json").read_text(encoding="utf-8"))
SKILL = "onet:skill:2.A.2.a"  # Critical Thinking; this practice is not a qualification.


@dataclass(frozen=True)
class Scenario:
    role: str
    task: str
    title: str
    context: str
    rows: tuple
    skill: str = SKILL

    @property
    def discrepancies(self):
        return {key for key, _, expected, observed in self.rows if expected != observed}


def load_cases(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not 1 <= len(data) <= 500:
        raise ValueError("Invalid practice catalogue")
    result, seen = {}, set()
    for key, item in data.items():
        if (not re.fullmatch(r"[a-z0-9-]{1,48}", key) or not isinstance(item, dict)
                or set(item) != {"role", "task", "title", "context", "rows"}
                or any(not isinstance(item[f], str) or not 1 <= len(item[f].strip()) <= 350
                       for f in ("role", "task", "title", "context"))
                or not re.fullmatch(r"[0-9]{2}-[0-9]{4}\.[0-9]{2}", item["role"])
                or not re.fullmatch(r"[0-9]{1,10}", item["task"])):
            raise ValueError("Invalid practice scenario")
        rows = item["rows"]
        if (not isinstance(rows, list) or not 2 <= len(rows) <= 6
                or any(not isinstance(r, list) or len(r) != 4
                       or any(not isinstance(v, str) or not 1 <= len(v.strip()) <= 90 for v in r)
                       or not re.fullmatch(r"[a-z0-9-]{1,16}", r[0]) for r in rows)
                or len({r[0] for r in rows}) != len(rows)
                or not 0 < sum(r[2] != r[3] for r in rows) < len(rows)):
            raise ValueError("Invalid practice comparison")
        pair = item["role"], item["task"]
        if pair in seen:
            raise ValueError("Duplicate practice binding")
        seen.add(pair)
        result[key] = Scenario(*pair, item["title"], item["context"], tuple(tuple(r) for r in rows))
    return result


CASES = load_cases(Path(__file__).with_name("work_practice.json"))
BY_TASK = {(case.role, case.task): key for key, case in CASES.items()}


def link(key):
    return PATH + "?" + urlencode({"case": key})


def link_for_task(role, task):
    key = BY_TASK.get((role, task))
    if not key:
        return ""
    return f'<p><a class="work-practice-link" href="{link(key)}">{tr("Попробовать сверку")}</a></p>'


def skill_resources(role, skill):
    key = next((k for k, case in CASES.items() if case.role == role and case.skill == skill), None)
    if not key:
        return ""
    return (
        '<div class="work-related">'
        + learning.panel(key, heading="Материалы по этому навыку")
        + f'<p><a class="work-practice-link" href="{link(key)}">{tr("Попробовать сверку")}</a></p></div>'
    )


def activities_markup(ids, names):
    if not ids:
        return ""
    locale = current_locale()
    def label(name):
        translation = LABELS.get(name, {}).get(locale)
        return f'<li lang="{locale if translation else "en"}">{escape(translation or name)}</li>'
    labels = "".join(label(names[k]) for k in ids if k in names)
    return (f'<details class="work-activity"><summary>{tr("Виды работы по O*NET")}</summary>'
            f'<ul>{labels}</ul></details>') if labels else ""


def journal(attempts):
    rows = []
    for attempt in reversed(attempts):
        key = attempt.case.removeprefix(PREFIX)
        if attempt.case.startswith(PREFIX) and key in CASES:
            href = link(key) + "&amp;attempt=" + str(attempt.id)
            rows.append(f'<li><a href="{href}">{tr(CASES[key].title)}</a> · {escape(attempt.date[:10])}</li>')
    return f'<section class="panel"><h2>{tr("Результаты рабочих сверок")}</h2><ul>{"".join(rows)}</ul></section>' if rows else ""


def submit(case, fields):
    choices = fields.get("row", [])
    action = fields.get("action", [""])
    if set(fields) - {"row", "action"} or len(choices) != len(set(choices)) or len(action) != 1:
        raise ValueError("Invalid work-practice fields")
    valid = {key for key, *_ in case.rows}
    if not set(choices) <= valid:
        raise ValueError("Unknown comparison row")
    action = action[0].strip()
    if len(action) < 8 or len(action) > 600:
        return choices, action, "Опиши следующее действие: от 8 до 600 символов."
    if set(choices) != case.discrepancies:
        return choices, action, "Не все строки сверены верно. Проверь каждую пару: совпадения не отмечай."
    return choices, action, ""


def render(key, *, saved=None, chosen=(), action="", error=""):
    case = CASES[key]
    saved_rows = (
        ", ".join(f"{tr(label)} ({escape(expected)} → {escape(observed)})"
                  for id_, label, expected, observed in case.rows if id_ in saved.answers[:-1])
        if saved else ""
    )
    check = (
        '<section class="panel work-report" id="work-result">'
        f'<h2>{tr("Сверка сохранена")}</h2><p>{tr("Расхождения определены верно.")}</p>'
        f'<p>{saved_rows}</p>'
        f'<p><strong>{tr("Твоё следующее действие:")}</strong> {escape(saved.answers[-1])}</p>'
        f'<p class="muted">{tr("Проверены только строки таблицы. Твой текст не оценивается, навык не отмечается освоенным.")}</p>'
        '<p><a href="/history">' + tr("Открыть журнал") + '</a></p></section>'
        if saved else ""
    )
    rows = "".join(
        f'<tr><th scope="row"><label><input type="checkbox" name="row" value="{id_}"'
        f'{" checked" if id_ in chosen else ""}> {tr(label)}</label></th>'
        f'<td>{escape(want)}</td><td>{escape(actual)}</td></tr>' for id_, label, want, actual in case.rows
    )
    training = learning.panel(key, heading="Материалы по этому навыку")
    return (
        '<section class="panel work-report"><p class="eyebrow">GEN–OS / PRACTICE</p>'
        f'<h1>{tr(case.title)}</h1><p>{tr(case.context)}</p>'
        f'<p><a href="https://www.onetonline.org/search/task/compare/{case.role}?d={case.task}">'
        f'{tr("Рабочая задача из O*NET")}</a> · {tr("Учебные данные вымышлены.")}</p></section>'
        + check
        + f'<form class="panel work-report" method="post" action="{link(key)}">'
        + (f'<p role="alert" class="error">{tr(error)}</p>' if error else "")
        + f'<table class="work-comparison"><caption>{tr("Отметь строки с расхождениями")}</caption>'
        f'<thead><tr><th scope="col">{tr("Строка")}</th><th scope="col">{tr("Ожидание")}</th>'
        f'<th scope="col">{tr("Факт")}</th></tr></thead><tbody>{rows}</tbody></table>'
        f'<label for="work-action">{tr("Что проверишь или кому сообщишь дальше?")}</label>'
        f'<textarea id="work-action" name="action" rows="3" minlength="8" maxlength="600" required>{escape(action)}</textarea>'
        f'<button>{tr("Проверить и сохранить")}</button></form>{training}'
    )


def serve(store, token, environ, method):
    values = parse_qs(environ.get("QUERY_STRING", "")[:2048], max_num_fields=4)
    key = values.get("case", [""])[0]
    case = CASES.get(key) if values.get("case") == [key] else None
    if not case:
        return "404 Not Found", f'<p>{tr("Ситуация не найдена.")}</p>', []
    saved_key = PREFIX + key
    if method == "GET":
        attempts = store.attempts(token, saved_key)
        requested = values.get("attempt", [None])[0]
        saved = next((a for a in attempts if str(a.id) == requested), None) if requested else (attempts[-1] if attempts else None)
        if requested and not saved:
            return "404 Not Found", f'<p>{tr("Попытка не найдена.")}</p>', []
        return "200 OK", render(key, saved=saved), []
    if method != "POST":
        return "405 Method Not Allowed", f'<p>{tr("Метод не поддерживается.")}</p>', []
    size = int(environ.get("CONTENT_LENGTH") or "0")
    if not 0 < size <= 4096:
        raise ValueError("Invalid form size")
    data = parse_qs(environ["wsgi.input"].read(size).decode("utf-8"), max_num_fields=8, keep_blank_values=True)
    chosen, action, error = submit(case, data)
    if error:
        return "422 Unprocessable Entity", render(key, chosen=chosen, action=action, error=error), []
    profile = store.save_attempt(token, saved_key, [*sorted(chosen), action])
    headers = [("Location", link(key) + "#work-result")]
    if profile != token:
        headers.append(("Set-Cookie", profile_cookie(profile)))
    return "303 See Other", "", headers
