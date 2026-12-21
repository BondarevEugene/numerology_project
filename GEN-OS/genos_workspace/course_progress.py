"""Self-reported, account-private learning records; never awards credits."""

import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hmac import compare_digest
from html import escape
from urllib.parse import urlencode

from .i18n import current_locale
from .progress import AccountProfile

PATH = "/progress/courses"
STATES = ("not_started", "in_progress", "completed")
MAX_COURSES = 100
MAX_LESSONS = 10_000
_TEXT = {
    "title": ("Мои курсы", "Мої курси", "My courses"),
    "intro": (
        "Записи только для тебя. Они не подтверждают прохождение у провайдера и не начисляют баллы.",
        "Записи лише для тебе. Вони не підтверджують проходження у провайдера і не нараховують бали.",
        "These are private notes, not provider verification or credits.",
    ),
    "add": ("Добавить курс", "Додати курс", "Add a course"),
    "name": ("Название курса", "Назва курсу", "Course name"),
    "state": ("Статус", "Статус", "Status"),
    "not_started": ("Не начат", "Не розпочато", "Not started"),
    "in_progress": ("В процессе", "У процесі", "In progress"),
    "completed": ("Завершён", "Завершено", "Completed"),
    "lessons": ("Всего уроков (необязательно)", "Усього уроків (необов’язково)", "Total lessons (optional)"),
    "finished": ("Уроков пройдено", "Уроків пройдено", "Lessons finished"),
    "remaining": ("Осталось", "Залишилось", "Remaining"),
    "unknown": ("Всего неизвестно", "Кількість невідома", "Total unknown"),
    "updated": ("Обновлено (UTC)", "Оновлено (UTC)", "Updated (UTC)"),
    "save": ("Сохранить", "Зберегти", "Save"),
    "edit": ("Изменить", "Змінити", "Edit"),
    "delete": ("Удалить", "Видалити", "Delete"),
    "confirm": ("Подтверждаю удаление этой записи", "Підтверджую видалення цього запису", "Confirm deletion of this record"),
    "empty": ("Курсов пока нет.", "Курсів ще немає.", "No courses yet."),
    "total": ("Всего курсов", "Усього курсів", "Total courses"),
    "limit": ("Лимит: 100 курсов.", "Ліміт: 100 курсів.", "Limit: 100 courses."),
    "invalid": (
        "Проверь название, статус и число уроков. Для завершённого курса с известным числом уроков отметь их все.",
        "Перевір назву, статус і кількість уроків. Для завершеного курсу з відомою кількістю уроків познач їх усі.",
        "Check the name, status, and lesson counts. For a completed course with a known total, mark all lessons done.",
    ),
    "origin": ("Открой форму на этом сайте.", "Відкрий форму на цьому сайті.", "Open the form on this site."),
    "login": ("Войти в GEN-OS", "Увійти в GEN-OS", "Sign in to GEN-OS"),
    "method": ("Метод не поддерживается.", "Метод не підтримується.", "Method not allowed."),
}


def _t(key):
    return escape(_TEXT[key][{"uk": 1, "en": 2}.get(current_locale(), 0)])


@contextmanager
def _db(store, profile):
    if not isinstance(profile, AccountProfile) or not profile.key:
        raise ValueError("Authenticated account required")
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS course_progress (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile TEXT NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('not_started','in_progress','completed')),
                total INTEGER CHECK(total > 0 AND total <= 10000),
                finished INTEGER NOT NULL CHECK(finished >= 0 AND finished <= 10000),
                updated_at TEXT NOT NULL,
                CHECK(total IS NULL OR finished <= total),
                CHECK(status != 'not_started' OR finished = 0),
                CHECK(status != 'completed' OR total IS NULL OR finished = total)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS course_progress_profile ON course_progress(profile, updated_at DESC, id DESC)")
        yield db


def _summary(db, profile):
    counts = dict.fromkeys(STATES, 0)
    counts.update(db.execute(
        "SELECT status, COUNT(*) FROM course_progress WHERE profile=? GROUP BY status", (profile.key,),
    ))
    return {"total": sum(counts.values()), **counts}


def _has_table(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='course_progress'").fetchone() is not None


@contextmanager
def _read_db(store, profile):
    if not isinstance(profile, AccountProfile) or not profile.key:
        raise ValueError("Authenticated account required")
    with closing(sqlite3.connect(store.path.absolute().as_uri() + "?mode=ro", uri=True)) as db:
        yield db


def read_summary(store, profile):
    """Count only the account's manually added courses by recorded status."""
    with _read_db(store, profile) as db:
        return _summary(db, profile) if _has_table(db) else dict.fromkeys(("total", *STATES), 0)


def _one(form, key):
    values = form.get(key, [])
    if not isinstance(values, list) or len(values) > 1 or any(not isinstance(v, str) for v in values):
        raise ValueError("Invalid field")
    return values[0].strip() if values else ""


def _count(value):
    if not re.fullmatch(r"[0-9]{1,5}", value) or int(value) > MAX_LESSONS:
        raise ValueError("Invalid lesson count")
    return int(value)


def _id(form):
    item = _one(form, "course")
    if not re.fullmatch(r"[1-9][0-9]{0,17}", item):
        raise ValueError("Invalid course id")
    return int(item)


def submit(store, profile, form):
    """Apply authenticated, account-scoped mutations."""
    action = _one(form, "action")
    if action == "delete":
        if _one(form, "confirm") != "yes":
            raise ValueError("Confirm deletion")
        with _db(store, profile) as db:
            db.execute("DELETE FROM course_progress WHERE id=? AND profile=?", (_id(form), profile.key))
        return
    if action not in {"add", "edit"}:
        raise ValueError("Invalid action")
    name, status, raw_total = (_one(form, key) for key in ("name", "status", "total"))
    if not name or len(name) > 120 or not name.isprintable() or status not in STATES:
        raise ValueError("Invalid course")
    total = _count(raw_total) if raw_total else None
    finished = _count(_one(form, "finished") or "0")
    if ((total is not None and not 1 <= total
         or total is not None and finished > total)
            or (status == "not_started" and finished)
            or (status == "completed" and total is not None and finished != total)):
        raise ValueError("Inconsistent lesson counts")
    timestamp = datetime.now(UTC).isoformat(timespec="seconds")
    with _db(store, profile) as db:
        if action == "add":
            db.execute("BEGIN IMMEDIATE")
            if _summary(db, profile)["total"] >= MAX_COURSES:
                raise ValueError("Course limit reached")
            db.execute("INSERT INTO course_progress(profile,name,status,total,finished,updated_at) VALUES(?,?,?,?,?,?)",
                       (profile.key, name, status, total, finished, timestamp))
        else:
            db.execute(
                "UPDATE course_progress SET name=?,status=?,total=?,finished=?,updated_at=? WHERE id=? AND profile=?",
                (name, status, total, finished, timestamp, _id(form), profile.key),
            )


def _hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(str(value))}">'


def _course_form(csrf, row=None):
    item, name, status, total, finished, _ = row or ("", "", STATES[0], None, 0, "")
    options = "".join(
        f'<option value="{state}"{" selected" if state == status else ""}>{_t(state)}</option>'
        for state in STATES
    )
    action = _hidden("action", "edit" if row else "add") + (_hidden("course", item) if row else "")
    return (
        f'<form class="start-form account-form" method="post" action="{PATH}">{csrf}{action}'
        f'<label>{_t("name")}<input name="name" maxlength="120" value="{escape(name)}" required></label>'
        f'<label>{_t("state")}<select name="status">{options}</select></label>'
        f'<label>{_t("lessons")}<input type="number" name="total" min="1" max="{MAX_LESSONS}" step="1" '
        f'value="{total if total is not None else ""}"></label>'
        f'<label>{_t("finished")}<input type="number" name="finished" min="0" max="{MAX_LESSONS}" step="1" '
        f'value="{finished}" required></label>'
        f'<button type="submit">{_t("save")}</button></form>'
    )


def _entry(csrf, row):
    item, name, status, total, finished, timestamp = row
    lesson_text = _t("unknown") if total is None else f'{_t("remaining")}: {total - finished}'
    done = str(finished) if total is None else f"{finished}/{total}"
    return (
        f'<article class="panel start-panel"><h3>{escape(name)}</h3><p><strong>{_t(status)}</strong> · '
        f'{_t("finished")}: {done} · {lesson_text}</p>'
        f'<p>{_t("updated")}: <time datetime="{escape(timestamp)}">'
        f'{escape(timestamp[:16].replace("T", " "))}</time></p>'
        f'<details><summary>{_t("edit")}</summary>{_course_form(csrf, row)}</details>'
        f'<details><summary>{_t("delete")}</summary><form class="account-form" method="post" action="{PATH}">'
        f'{csrf}{_hidden("action", "delete")}{_hidden("course", item)}'
        f'<label><input type="checkbox" name="confirm" value="yes" required> {_t("confirm")}</label>'
        f'<button type="submit">{_t("delete")}</button></form></details></article>'
    )


def render(store, profile, query="", *, csrf):
    """Render a private dashboard fragment; the caller supplies session CSRF."""
    with _read_db(store, profile) as db:
        rows = db.execute(
            "SELECT id,name,status,total,finished,updated_at FROM course_progress WHERE profile=? "
            "ORDER BY updated_at DESC,id DESC LIMIT ?", (profile.key, MAX_COURSES),
        ).fetchall() if _has_table(db) else ()
    hidden = _hidden("csrf", csrf)
    create = _course_form(hidden) if len(rows) < MAX_COURSES else f'<p>{_t("limit")}</p>'
    entries = "".join(_entry(hidden, row) for row in rows) or f'<p>{_t("empty")}</p>'
    return (
        f'<section class="panel start-panel"><h1>{_t("title")}</h1><p>{_t("intro")}</p>'
        f'<p>{_t("total")}: <strong>{len(rows)}</strong></p>'
        f'<details{" open" if not rows else ""}><summary>{_t("add")}</summary>{create}</details></section>'
        f'<div class="start-lanes">{entries}</div>'
    )


def serve(store, auth, identity, environ, method):
    """Match the authenticated /start handler's status and CSRF conventions."""
    from .start_corner import _form, _token

    language = urlencode({"lang": current_locale()})
    if not identity or not auth or not isinstance(identity.profile, AccountProfile):
        if method in {"GET", "HEAD"}:
            return "303 See Other", "", [("Location", "/account?" + language)]
        return "401 Unauthorized", _t("login"), []
    if method not in {"GET", "HEAD", "POST"}:
        return "405 Method Not Allowed", _t("method"), [("Allow", "GET, HEAD, POST")]
    if method == "POST" and environ.get("HTTP_ORIGIN") != auth.origin:
        return "403 Forbidden", _t("origin"), []
    try:
        csrf = _token(environ, auth, PATH)
        if method == "POST":
            fields = _form(environ)
            token = fields.pop("csrf", [])
            if len(token) != 1 or not token[0].isascii() or not compare_digest(token[0], csrf):
                return "403 Forbidden", _t("origin"), []
            submit(store, identity.profile, fields)
            return "303 See Other", "", [("Location", PATH + "?" + language)]
        return "200 OK", render(store, identity.profile, environ.get("QUERY_STRING", ""), csrf=csrf), []
    except (UnicodeError, ValueError):
        return "400 Bad Request", _t("invalid"), []
