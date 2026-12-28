"""Versioned, public learning library and explicit local editorial overrides.

Number routes are reading suggestions, never inferred from a person's date or
used to score ability. The bundled edition is readable even if the optional
local editorial database cannot be read. No network fetches or personal logs.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from copy import deepcopy
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from flask import Response, abort, g, redirect, render_template, request, url_for

from numerology_admin import _audit, _write, admin_role

EDITION = "1 · 2026-12-28"
BUNDLE = Path(__file__).with_name("learning_collections_v1.json")
LOCALES = ("ru", "uk", "en")
DOMAIN_IDS = (
    "psychology", "behavior", "neuroscience", "economics", "finance", "productivity",
    "business", "technology", "critical-thinking", "philosophy",
)
# Editorial guide inspired by the catalog's symbolic themes, not a psychometric
# model. A visitor can choose, switch or clear a number; every topic remains open.
ROUTES = {
    1: ("business", "critical-thinking", "productivity"),
    2: ("psychology", "behavior", "philosophy"),
    3: ("productivity", "technology", "critical-thinking"),
    4: ("critical-thinking", "technology", "business"),
    5: ("philosophy", "economics", "critical-thinking"),
    6: ("behavior", "psychology", "neuroscience"),
    7: ("productivity", "neuroscience", "critical-thinking"),
    8: ("finance", "economics", "business"),
    9: ("philosophy", "behavior", "technology"),
}
SYMBOLS = {
    "psychology": "◎", "behavior": "◇", "neuroscience": "✳",
    "economics": "≋", "finance": "⅍", "productivity": "✦",
    "business": "◈", "technology": "▦", "critical-thinking": "⟐", "philosophy": "☉",
}
FIELDS = ("title", "explanation", "example", "exercise", "caution")
FIELD_LIMITS = {"title": 150, "explanation": 1300, "example": 900,
                "exercise": 900, "caution": 900}
PUBLIC_ENDPOINTS = ("learning_home", "learning_collection", "learning_article")
ROLES = {"owner", "admin", "editor"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PAGE_SIZE = 12
SCHEMA = """
CREATE TABLE IF NOT EXISTS num_learning_live (
    domain TEXT NOT NULL, article TEXT NOT NULL, content TEXT NOT NULL,
    actor INTEGER NOT NULL, updated TEXT NOT NULL, PRIMARY KEY(domain, article)
);
CREATE TABLE IF NOT EXISTS num_learning_draft (
    domain TEXT NOT NULL, article TEXT NOT NULL, content TEXT NOT NULL,
    actor INTEGER NOT NULL, updated TEXT NOT NULL, PRIMARY KEY(domain, article)
);
CREATE TABLE IF NOT EXISTS num_learning_revision (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, article TEXT NOT NULL,
    event TEXT NOT NULL, before_content TEXT NOT NULL, after_content TEXT NOT NULL,
    actor INTEGER NOT NULL, updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS num_learning_revision_article
ON num_learning_revision(domain, article, id);
"""


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("invalid text length")
    if any(not char.isprintable() and char not in "\n\t" for char in value):
        raise ValueError("invalid text characters")
    return value.strip()


def _translations(value, limit):
    if not isinstance(value, dict) or set(value) != set(LOCALES):
        raise ValueError("three complete locales required")
    return {lang: _text(value[lang], limit) for lang in LOCALES}


def _identifier(value):
    if not isinstance(value, str) or len(value) > 64 or not SLUG.fullmatch(value):
        raise ValueError("invalid stable identifier")
    return value


def _source(value):
    if not isinstance(value, dict) or set(value) != {"title", "url"}:
        raise ValueError("invalid source fields")
    title = _text(value["title"], 240)
    link = _text(value["url"], 800)
    if any(c.isspace() for c in link) or "\\" in link:
        raise ValueError("invalid source URL")
    parts = urlsplit(link)
    if (parts.scheme != "https" or not parts.hostname or "." not in parts.hostname
            or parts.username or parts.password or parts.port not in (None, 443)):
        raise ValueError("HTTPS publisher URL required")
    return {"title": title, "url": link}


def validate_article(value, *, article_id=None):
    if not isinstance(value, dict) or set(value) != {"id", *FIELDS, "sources"}:
        raise ValueError("invalid article structure")
    identifier = _identifier(value["id"])
    if article_id is not None and identifier != article_id:
        raise ValueError("article identifier cannot change")
    sources = value["sources"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= 4:
        raise ValueError("one to four reference links required")
    references = [_source(item) for item in sources]
    if len({item["url"] for item in references}) != len(references):
        raise ValueError("duplicate reference links")
    return {"id": identifier, **{
        field: _translations(value[field], FIELD_LIMITS[field]) for field in FIELDS
    }, "sources": references}


def validate_catalog(value):
    if not isinstance(value, list) or len(value) != len(DOMAIN_IDS):
        raise ValueError("ten collections required")
    result = {}
    for domain in value:
        if not isinstance(domain, dict) or set(domain) != {"id", "title", "summary", "articles"}:
            raise ValueError("invalid collection structure")
        identifier = _identifier(domain["id"])
        if identifier not in DOMAIN_IDS or identifier in result:
            raise ValueError("unknown or duplicate collection")
        articles = domain["articles"]
        if not isinstance(articles, list) or len(articles) != 10:
            raise ValueError("ten articles per collection required")
        normalized = [validate_article(item) for item in articles]
        if len({item["id"] for item in normalized}) != 10:
            raise ValueError("duplicate article identifiers")
        result[identifier] = {
            "id": identifier,
            "title": _translations(domain["title"], 150),
            "summary": _translations(domain["summary"], 600),
            "articles": normalized,
        }
    if set(result) != set(DOMAIN_IDS):
        raise ValueError("incomplete catalog")
    return tuple(result[key] for key in DOMAIN_IDS)


@lru_cache(maxsize=1)
def bundle():
    """Validated exact editorial edition. It is never mutated by a request."""
    return validate_catalog(json.loads(BUNDLE.read_text(encoding="utf-8")))


def article_map(catalog):
    return {(domain["id"], article["id"]): article
            for domain in catalog for article in domain["articles"]}


def sitemap_paths():
    return ["/learn/collections"] + [
        path
        for domain in bundle()
        for path in [
            f"/learn/collections/{domain['id']}",
            *(f"/learn/collections/{domain['id']}/{item['id']}"
              for item in domain["articles"]),
        ]
    ]


def effective_catalog(db):
    """Use published local rows only; invalid/unavailable overrides use the bundle.

    Importantly the fallback doesn't read a user-specific field or call Neon.
    Each editor operation validates all languages before publication.
    """
    catalog = deepcopy(bundle())
    try:
        rows = db().execute("SELECT domain,article,content FROM num_learning_live").fetchall()
    except (sqlite3.Error, OSError):
        return catalog
    replacements = {}
    for row in rows:
        try:
            key = (row["domain"], row["article"])
            replacements[key] = validate_article(json.loads(row["content"]), article_id=key[1])
        except (ValueError, TypeError, KeyError):
            continue
    for domain in catalog:
        domain["articles"] = [replacements.get((domain["id"], item["id"]), item)
                              for item in domain["articles"]]
    return catalog


def _single(name, default=""):
    values = request.args.getlist(name)
    if len(values) > 1:
        abort(400)
    return values[0] if values else default


def _locale():
    value = _single("lang", "ru")
    if value not in LOCALES:
        abort(400)
    return value


def _number():
    raw = _single("number")
    if not raw:
        return None
    if not re.fullmatch("[1-9]", raw):
        abort(400)
    return int(raw)


def _query():
    value = _single("q").strip()
    if len(value) > 120 or any(not char.isprintable() for char in value):
        abort(400)
    return value


def _normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold().replace("ё", "е")))


def search(catalog, *, locale, number=None, subject="", query=""):
    tokens = _normalize(query).split()
    output = []
    for domain in catalog:
        if subject and domain["id"] != subject:
            continue
        if number and domain["id"] not in ROUTES[number]:
            continue
        for article in domain["articles"]:
            title = _normalize(article["title"][locale])
            text = _normalize(" ".join(
                [domain["title"][locale], domain["summary"][locale]]
                + [article[field][locale] for field in FIELDS[1:]]
            ))
            if all(term in title or term in text for term in tokens):
                rank = sum(3 * (term in title) + (term in text) for term in tokens)
                output.append((-rank, domain, article))
    # Python sort is stable; keep curated collection order on equal relevance.
    output.sort(key=lambda row: row[0])
    return [(domain, article) for _, domain, article in output]


def _existing(catalog, domain_id, article_id=None):
    chosen = next((domain for domain in catalog if domain["id"] == domain_id), None)
    if chosen is None:
        abort(404)
    if article_id is None:
        return chosen
    item = next((article for article in chosen["articles"] if article["id"] == article_id), None)
    if item is None:
        abort(404)
    return chosen, item


def _page(total):
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    raw = _single("page", "1")
    if not re.fullmatch(r"[1-9][0-9]{0,3}", raw):
        abort(400)
    page = int(raw)
    if page > pages:
        abort(404)
    return page, pages


def _stored(connection, table, domain, article):
    row = connection.execute(f"SELECT content FROM {table} WHERE domain=? AND article=?",
                             (domain, article)).fetchone()
    if not row:
        return None
    return validate_article(json.loads(row[0]), article_id=article)


def _revision(original, live, draft):
    return _digest([original, live, draft])


def _stamp():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _upsert(connection, table, domain, article, value, actor):
    connection.execute(
        f"INSERT INTO {table} (domain,article,content,actor,updated) VALUES (?,?,?,?,?) "
        "ON CONFLICT(domain,article) DO UPDATE SET content=excluded.content,actor=excluded.actor,"
        "updated=excluded.updated",
        (domain, article, _canonical(value), actor, _stamp()),
    )


def _history(connection, domain, article, event, before, after, actor):
    connection.execute(
        "INSERT INTO num_learning_revision(domain,article,event,before_content,after_content,actor,updated) "
        "VALUES(?,?,?,?,?,?,?)",
        (domain, article, event, _canonical(before), _canonical(after), actor, _stamp()),
    )
    _audit(connection, actor, "learning-" + event, f"{domain}/{article}")


def _from_form(value, locale):
    result = deepcopy(value)
    for field, limit in FIELD_LIMITS.items():
        result[field][locale] = _text(request.form.get(field), limit)
    raw = request.form.get("sources", "")
    if len(raw) > 4200:
        raise ValueError("reference list too long")
    references = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        title, separator, url = line.partition("|")
        if not separator:
            raise ValueError("use Title | https://...")
        references.append({"title": title.strip(), "url": url.strip()})
    result["sources"] = references
    return validate_article(result, article_id=value["id"])


def _download(catalog):
    response = Response(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
                        mimetype="application/json")
    response.headers["Content-Disposition"] = 'attachment; filename="numerology-learning-collections.json"'
    return response


def register(app, db):
    with app.app_context(), db() as connection:
        connection.executescript(SCHEMA)
    # Validate the release artifact before serving traffic. This avoids a silent
    # partial release with just a few collections or missing translations.
    bundle()

    def render(view, *, title, description, locale, **context):
        return render_template(
            "learning_collections.html", view=view, page_title=title, description=description,
            lang=locale, copy=COPY[locale], locales=LOCALES, digits=tuple(ROUTES),
            symbols=SYMBOLS, edition=EDITION, **context,
        )

    @app.get("/learn/collections")
    def learning_home():
        locale, number, query = _locale(), _number(), _query()
        subject = _single("subject")
        if subject and subject not in DOMAIN_IDS:
            abort(404)
        catalog = effective_catalog(db)
        results = search(catalog, locale=locale, number=number, subject=subject, query=query)
        page, pages = _page(len(results))
        recommended = ROUTES[number] if number else ()
        cards = sorted(catalog, key=lambda row: (recommended.index(row["id"])
                      if row["id"] in recommended else len(recommended)))
        return render(
            "index", title=COPY[locale]["title"], description=COPY[locale]["intro"], locale=locale,
            catalog=cards, recommended=recommended, number=number, subject=subject, query=query,
            results=results[(page - 1)*PAGE_SIZE:page*PAGE_SIZE], count=len(results),
            page=page, pages=pages, filtered=bool(query or number or subject or page > 1),
        )

    @app.get("/learn/collections/<domain_id>")
    def learning_collection(domain_id):
        locale = _locale()
        catalog = effective_catalog(db)
        chosen = _existing(catalog, domain_id)
        return render("collection", title=chosen["title"][locale],
                      description=chosen["summary"][locale], locale=locale, domain=chosen,
                      catalog=catalog)

    @app.get("/learn/collections/<domain_id>/<article_id>")
    def learning_article(domain_id, article_id):
        locale = _locale()
        catalog = effective_catalog(db)
        chosen, article = _existing(catalog, domain_id, article_id)
        related = tuple(item for item in chosen["articles"] if item["id"] != article_id)[:3]
        return render(
            "article", title=article["title"][locale], description=article["explanation"][locale][:180],
            locale=locale, domain=chosen, article=article, related=related,
            save_key=f"study:{domain_id}.{article_id}",
        )

    def editor_required():
        if admin_role(db) not in ROLES:
            abort(404)

    @app.get("/admin/learning")
    def admin_learning_catalog():
        editor_required()
        connection = db()
        drafts = {(r["domain"], r["article"]) for r in connection.execute(
            "SELECT domain,article FROM num_learning_draft")}
        live = {(r["domain"], r["article"]) for r in connection.execute(
            "SELECT domain,article FROM num_learning_live")}
        return render_template("learning_editor.html", view="index", catalog=effective_catalog(db),
                               drafts=drafts, live=live, edition=EDITION)

    @app.get("/admin/learning/export")
    def learning_export():
        editor_required()
        return _download(effective_catalog(db))

    @app.route("/admin/learning/<domain_id>/<article_id>", methods=["GET", "POST"])
    def learning_editor(domain_id, article_id):
        editor_required()
        locale = _locale()
        domain, original = _existing(bundle(), domain_id, article_id)
        actor = g.user["id"]
        if request.method == "POST":
            with _write(db, ROLES) as connection:
                try:
                    live = _stored(connection, "num_learning_live", domain_id, article_id)
                    draft = _stored(connection, "num_learning_draft", domain_id, article_id)
                except (TypeError, ValueError):
                    abort(409, "Редакция повреждена. Требуется восстановление администратора.")
                if request.form.get("revision") != _revision(original, live, draft):
                    abort(409, "Редакция изменилась. Обнови страницу перед сохранением.")
                current = draft or live or original
                action = request.form.get("action")
                try:
                    if action in {"save", "import"}:
                        if action == "save":
                            edited = _from_form(current, locale)
                        else:
                            raw = request.form.get("article_json", "")
                            if len(raw) > 18_000:
                                raise ValueError("import too large")
                            edited = validate_article(json.loads(raw), article_id=article_id)
                        _upsert(connection, "num_learning_draft", domain_id, article_id, edited, actor)
                        _history(connection, domain_id, article_id, "draft", current, edited, actor)
                    elif action == "publish" and request.form.get("confirm") == "1" and draft:
                        _upsert(connection, "num_learning_live", domain_id, article_id, draft, actor)
                        connection.execute("DELETE FROM num_learning_draft WHERE domain=? AND article=?",
                                           (domain_id, article_id))
                        _history(connection, domain_id, article_id, "publish", live or original, draft, actor)
                    elif action == "discard" and request.form.get("confirm") == "1" and draft:
                        connection.execute("DELETE FROM num_learning_draft WHERE domain=? AND article=?",
                                           (domain_id, article_id))
                        _history(connection, domain_id, article_id, "discard", draft, live or original, actor)
                    elif action == "reset" and request.form.get("confirm") == "1" and live and not draft:
                        connection.execute("DELETE FROM num_learning_live WHERE domain=? AND article=?",
                                           (domain_id, article_id))
                        _history(connection, domain_id, article_id, "reset", live, original, actor)
                    else:
                        abort(400, "Сначала сохрани черновик и явно подтверди действие.")
                except (TypeError, ValueError):
                    abort(400, "Проверь обязательные поля, длину, три языка и HTTPS-источники.")
            return redirect(url_for("learning_editor", domain_id=domain_id, article_id=article_id,
                                    lang=locale), code=303)
        connection = db()
        try:
            live = _stored(connection, "num_learning_live", domain_id, article_id)
            draft = _stored(connection, "num_learning_draft", domain_id, article_id)
        except (TypeError, ValueError):
            abort(409, "Редакция повреждена. Требуется восстановление администратора.")
        current = draft or live or original
        history = connection.execute(
            "SELECT event,updated FROM num_learning_revision WHERE domain=? AND article=? "
            "ORDER BY id DESC LIMIT 20", (domain_id, article_id),
        ).fetchall()
        return render_template(
            "learning_editor.html", view="edit", domain=domain, article=current,
            live=live, draft=draft, locale=locale, locales=LOCALES, fields=FIELDS,
            limits=FIELD_LIMITS, revision=_revision(original, live, draft), history=history,
            article_json=json.dumps(current, ensure_ascii=False, indent=2), edition=EDITION,
            sources="\n".join(f"{source['title']} | {source['url']}" for source in current["sources"]),
        )


COPY = {
    "ru": {
        "title": "Библиотека знаний", "intro": "Десять направлений, сто оригинальных учебных статей. Понятные идеи, реальные примеры и небольшие упражнения для самостоятельного изучения.",
        "skip": "К содержанию", "encyclopedia": "Энциклопедия", "journal": "Журнал", "search_all": "Поиск", "cabinet": "Кабинет",
        "edition": "Редакция", "collections": "Коллекции", "articles": "Статей", "languages": "Языка",
        "notice_title": "Знания открыты каждому", "notice": "Выбор числа предлагает редакционный маршрут чтения. Он не связан с вычислением даты рождения и не определяет личность, здоровье или способности. Любую тему можно изучать независимо от числа.",
        "route": "Маршрут по числу", "all_numbers": "Все числа", "number": "Число", "subject": "Направление", "all_subjects": "Все направления",
        "search": "Ключевые слова", "placeholder": "Например: привычки, выбор, риск", "find": "Найти", "clear": "Сбросить",
        "recommended": "Редакционная подборка", "catalog": "Десять самостоятельных коллекций", "catalog_intro": "Все разделы доступны всегда. Выбранное число только выделяет подходящие для самостоятельного изучения темы.",
        "open": "Открыть коллекцию", "found": "Найдено статей", "read": "Читать статью", "empty": "Нет совпадений. Попробуй более общее слово или сбрось выбор.",
        "prev": "Назад", "next": "Далее", "all_collections": "Все коллекции", "back_collection": "К коллекции", "overview": "Обзор", "what": "Что это", "example": "Пример", "exercise": "Попробуй самостоятельно", "limits": "Границы и нюансы",
        "sources": "Источники для изучения", "sources_note": "Источники относятся к образовательным понятиям, а не к символике чисел. Ссылки ведут на внешние ресурсы.",
        "related": "Продолжить чтение", "save": "Сохранить", "saved": "В библиотеке", "done": "Отметить прочитанным", "read_label": "Прочитано",
        "reopen": "Вернуть к чтению", "remove": "Убрать", "login_save": "Войти, чтобы сохранить", "my_library": "Моя библиотека", "all_readings": "Статьи коллекции",
        "selected": "Выбранный маршрут",
    },
    "uk": {
        "title": "Бібліотека знань", "intro": "Десять напрямів, сто оригінальних навчальних статей. Зрозумілі ідеї, реальні приклади й короткі вправи для самостійного навчання.",
        "skip": "До змісту", "encyclopedia": "Енциклопедія", "journal": "Журнал", "search_all": "Пошук", "cabinet": "Кабінет",
        "edition": "Редакція", "collections": "Колекцій", "articles": "Статей", "languages": "Мови",
        "notice_title": "Знання відкриті кожному", "notice": "Вибір числа пропонує редакційний маршрут читання. Він не пов’язаний з обчисленням дати народження й не визначає особистість, здоров’я чи здібності. Будь-яку тему можна вивчати незалежно від числа.",
        "route": "Маршрут за числом", "all_numbers": "Усі числа", "number": "Число", "subject": "Напрям", "all_subjects": "Усі напрями",
        "search": "Ключові слова", "placeholder": "Наприклад: звички, вибір, ризик", "find": "Знайти", "clear": "Скинути",
        "recommended": "Редакційна добірка", "catalog": "Десять самостійних колекцій", "catalog_intro": "Усі розділи доступні завжди. Обране число лише виділяє теми для самостійного вивчення.",
        "open": "Відкрити колекцію", "found": "Знайдено статей", "read": "Читати статтю", "empty": "Немає збігів. Спробуй загальніше слово або скинь вибір.",
        "prev": "Назад", "next": "Далі", "all_collections": "Усі колекції", "back_collection": "До колекції", "overview": "Огляд", "what": "Що це", "example": "Приклад", "exercise": "Спробуй самостійно", "limits": "Межі й нюанси",
        "sources": "Джерела для вивчення", "sources_note": "Джерела стосуються навчальних понять, а не символіки чисел. Посилання ведуть на зовнішні ресурси.",
        "related": "Продовжити читання", "save": "Зберегти", "saved": "У бібліотеці", "done": "Позначити прочитаним", "read_label": "Прочитано",
        "reopen": "Повернути до читання", "remove": "Прибрати", "login_save": "Увійти, щоб зберегти", "my_library": "Моя бібліотека", "all_readings": "Статті колекції",
        "selected": "Обраний маршрут",
    },
    "en": {
        "title": "Learning library", "intro": "Ten collections and one hundred original learning articles. Clear ideas, practical examples and small exercises for independent study.",
        "skip": "Skip to content", "encyclopedia": "Encyclopedia", "journal": "Journal", "search_all": "Search", "cabinet": "Cabinet",
        "edition": "Edition", "collections": "Collections", "articles": "Articles", "languages": "Languages",
        "notice_title": "Learning is open to everyone", "notice": "Choosing a number offers an editorial reading route. It is not linked to a birth-date calculation and does not determine personality, health or ability. Every topic can be studied regardless of the number.",
        "route": "Reading route by number", "all_numbers": "All numbers", "number": "Number", "subject": "Collection", "all_subjects": "All collections",
        "search": "Keywords", "placeholder": "For example: habits, choice, risk", "find": "Find", "clear": "Reset",
        "recommended": "Editorial suggestion", "catalog": "Ten independent collections", "catalog_intro": "Every collection is always available. A selected number simply highlights some reading topics.",
        "open": "Open collection", "found": "Articles found", "read": "Read article", "empty": "No matches. Try a broader word or reset your choices.",
        "prev": "Previous", "next": "Next", "all_collections": "All collections", "back_collection": "Back to collection", "overview": "Overview", "what": "What it means", "example": "Example", "exercise": "Try it yourself", "limits": "Limits and nuances",
        "sources": "Sources for further reading", "sources_note": "Sources relate to educational concepts, not number symbolism. Links lead to external resources.",
        "related": "Keep reading", "save": "Save", "saved": "In your library", "done": "Mark as read", "read_label": "Read",
        "reopen": "Return to reading list", "remove": "Remove", "login_save": "Sign in to save", "my_library": "My library", "all_readings": "Collection articles",
        "selected": "Selected reading route",
    },
}
