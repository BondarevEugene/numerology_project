"""Open editorial readings and fictional exercises. No personal data, dates or writes."""
from __future__ import annotations

import asyncio
import re
import sqlite3
from math import cos, pi, sin

from flask import abort, render_template, request
from numerology_bot.knowledge_store import (
    CASE_TITLES,
    matrix_reading,
    seed_rows,
)
from numerology_bot.personality_v2 import validate
from reflection_point import SOURCES
from scientific_profile import RUSSIAN, SCORING, SOURCE
from decision_lenses import decision_lenses
from situation_cases import BY_CASE, CASES
from situation_library import BY_TOPIC, TOPICS, search_cases
from learning_collections import PUBLIC_ENDPOINTS as LEARNING_ENDPOINTS
from learning_collections import register as register_learning

DIGITS = tuple(range(1, 10))
# Same cell arrangement as the existing cabinet matrix; illustrative counts
# are deliberately independent of any birth date or person's record.
MATRIX_ORDER = (1, 4, 7, 2, 5, 8, 3, 6, 9)
EXAMPLE_COUNTS = (2, 1, 0, 1, 2, 0, 3, 1, 1)
COUNT_LABELS = ("0", "1", "2", "3+")
NUMBER_MARKS = ("✧", "☾", "✿", "◇", "✳", "∞", "✦", "≋", "☉")
TOPIC_COUNTS = {topic[0]: sum(c.topic == topic[0] for c in CASES) for topic in TOPICS}
PUBLIC_ENDPOINTS = (
    "public_encyclopedia_home",
    "public_encyclopedia_number",
    "public_encyclopedia_matrix",
    "public_encyclopedia_cases",
    "public_encyclopedia_case",
    "public_encyclopedia_practice",
    "public_encyclopedia_evidence",
    *LEARNING_ENDPOINTS,
)
PAGE_SIZE = 12
# Independent verification pointers, not citations supporting numerology.
EVIDENCE_SOURCES = (
    (
        "Опросник · самоотчёт",
        "IPIP · пять факторов",
        SOURCE,
        "50 утверждений дают пять отдельных сумм ответов. Это измерение самоописания, не анализ даты рождения.",
    ),
    (
        "Методика подсчёта",
        "IPIP · правила обработки",
        SCORING,
        "Официальный ключ описывает прямые и обратные пункты и суммирование ответов. Сами суммы не являются процентилями.",
    ),
    (
        "Язык опросника",
        "IPIP · русскоязычный перевод",
        RUSSIAN,
        "Опубликованный перевод не означает автоматически подтверждённую сопоставимость с английской шкалой в каждой аудитории.",
    ),
    (
        "Карьерные интересы",
        "O*NET® Interest Profiler",
        "https://www.onetcenter.org/IP.html",
        "Инструмент исследования шести групп профессиональных интересов. Интересы не удостоверяют способности, квалификацию или пригодность.",
    ),
    (
        "Самопомощь · стресс",
        "ВОЗ · Doing What Matters in Times of Stress",
        "https://www.who.int/publications/i/item/9789240003927",
        "Практическое руководство по совладанию со стрессом; не индивидуальная диагностика и не замена необходимой помощи.",
    ),
    (
        "История искусства",
        "The Met · история карт Таро",
        "https://www.metmuseum.org/perspectives/tarot-2",
        "Музейный материал об истории карт. Историческое существование символов не подтверждает их способность предсказывать судьбу.",
    ),
)
SOURCE_LABELS = {
    "neon": "Опубликованная редакция каталога",
    "sqlite": "Локальная редакция каталога",
    "bundled": "Резервная утверждённая редакция",
}


def _get_rows(app):
    """Only use the existing editorial catalog; no request/session parameters."""
    catalog = app.config.get("KNOWLEDGE_CATALOG")
    if catalog is not None:
        try:
            rows, origin = asyncio.run(catalog.get())
            # Catalog normally validates the nine rows itself. Never publish a
            # half-filled or structurally malformed result from an adapter.
            if set(rows) != set(DIGITS):
                raise ValueError("Incomplete editorial catalog")
            for number in DIGITS:
                _article(rows, number)
            return rows, SOURCE_LABELS.get(origin, "Редакция каталога")
        except (OSError, ValueError, sqlite3.Error, TypeError, KeyError):
            # This is the exact approved, read-only bundled editorial snapshot;
            # no customer DB or external request is needed to fall back.
            pass
    return seed_rows(), SOURCE_LABELS["bundled"]


def _article(rows, number):
    row = rows[number]
    profile = validate(row["base"], number, "ru")
    if profile is None:
        raise ValueError("Invalid editorial portrait")
    sections = tuple(
        {
            "title": title,
            "body": body,
            "depth": depth,
            "practice": practice,
        }
        for (title, body), depth, practice in zip(
            profile.sections, row["depth"], row["practice"], strict=True
        )
    )
    return {
        "number": number,
        "title": profile.title,
        "theme": profile.theme,
        "motto": profile.motto,
        "mark": NUMBER_MARKS[number - 1],
        "sections": sections,
        "visual": profile.visual,
        "cases": tuple(zip(CASE_TITLES, row["cases"], strict=True)),
        "matrix": row["matrix"],
    }


def _cards(rows):
    return tuple(_article(rows, n) for n in DIGITS)


def _single(name, default=""):
    values = request.args.getlist(name)
    if len(values) > 1:
        abort(400)
    return values[0] if values else default


def _bounded_number(name, default, allowed):
    raw = _single(name, str(default))
    if not re.fullmatch(r"[0-9]{1,3}", raw):
        abort(400)
    result = int(raw)
    if result not in allowed:
        abort(404)
    return result


def _number_orbit():
    return tuple(
        (number, round(180 + 132 * cos(-pi / 2 + 2 * pi * i / 9), 2),
         round(180 + 132 * sin(-pi / 2 + 2 * pi * i / 9), 2))
        for i, number in enumerate(DIGITS)
    )


def register(app, db):
    """GET-only public education on the integrated suite, never access db()."""
    register_learning(app, db)

    def display(view, *, title, description, **context):
        if not app.config.get("SUITE_ENABLED"):
            abort(404)
        return render_template(
            "public_encyclopedia.html",
            view=view,
            page_title=title,
            description=description,
            total=len(CASES),
            topics=TOPICS,
            topic_counts=TOPIC_COUNTS,
            digits=DIGITS,
            **context,
        )

    def rows_for_public():
        if not app.config.get("SUITE_ENABLED"):
            abort(404)
        return _get_rows(app)

    @app.get("/learn")
    def public_encyclopedia_home():
        rows, origin = rows_for_public()
        cards = _cards(rows)
        return display(
            "home", title="Энциклопедия чисел и жизненных ситуаций",
            description="Открытая библиотека Numerology: девять редакционных образов, матрица, практикум, 188 вымышленных дилемм и границы метода.",
            cards=cards, orbit=_number_orbit(), origin=origin,
            total_practices=sum(len(card["sections"]) for card in cards),
        )

    @app.get("/learn/numbers/<int:number>")
    def public_encyclopedia_number(number):
        if number not in DIGITS:
            abort(404)
        rows, origin = rows_for_public()
        card = _article(rows, number)
        return display(
            "number", title=f"Число {number}: {card['title']}",
            description=f"Число {number} в редакционной символической традиции Numerology: {card['theme']}. Восемь тем и практические вопросы без расчёта по дате.",
            card=card, origin=origin,
        )

    @app.get("/learn/matrix")
    def public_encyclopedia_matrix():
        rows, origin = rows_for_public()
        number = _bounded_number("cell", 1, DIGITS)
        count = _bounded_number("count", EXAMPLE_COUNTS[number-1], range(4))
        counts = list(EXAMPLE_COUNTS)
        counts[number - 1] = count
        readings = matrix_reading(tuple(counts), rows)
        cells = tuple(
            {
                "number": n,
                "count": counts[n-1],
                "label": COUNT_LABELS[counts[n-1]],
                "raw": str(n) * counts[n-1] if counts[n-1] else "—",
                "title": readings[n-1]["title"],
            }
            for n in MATRIX_ORDER
        )
        return display(
            "matrix", title="Интерактивная психоматрица: девять ячеек",
            description="Разберите условный квадрат психоматрицы и четыре категории повторений цифры. Без даты рождения, баллов или психологического вердикта.",
            cells=cells, current=readings[number-1], count_labels=COUNT_LABELS,
            example_counts=EXAMPLE_COUNTS, origin=origin,
        )

    @app.get("/learn/situations")
    def public_encyclopedia_cases():
        topic = _single("topic") or None
        if topic and topic not in BY_TOPIC:
            abort(404)
        query = _single("q").strip()
        if len(query) > 120 or any(not ch.isprintable() for ch in query):
            abort(400)
        results = search_cases(topic, query)
        pages = max(1, (len(results) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = _bounded_number("page", 1, range(1, pages+1))
        return display(
            "cases", title="Открытая библиотека жизненных ситуаций",
            description="188 самостоятельных вымышленных дилемм: отношения, ответственность, работа, перемены и другие темы. Найдите ракурс для размышления, а не готовое решение.",
            selected=BY_TOPIC.get(topic), query=query, count=len(results),
            page=page, pages=pages, cases=results[(page-1)*PAGE_SIZE:page*PAGE_SIZE], sources=SOURCES,
        )

    @app.get("/learn/situations/<case_id>")
    def public_encyclopedia_case(case_id):
        chosen = BY_CASE.get(case_id)
        if chosen is None:
            abort(404)
        siblings = tuple(case for case in CASES if case.topic == chosen.topic)
        pos = siblings.index(chosen)
        return display(
            "case", title=chosen.title,
            description=f"Вымышленная жизненная ситуация: {chosen.title}. Две ценности, вопрос для размышления и обратимый шаг.",
            chosen=chosen, selected=BY_TOPIC[chosen.topic], source=SOURCES[chosen.source], lenses=decision_lenses(chosen),
            previous_case=siblings[pos-1] if pos else None,
            next_case=siblings[pos+1] if pos+1 < len(siblings) else None,
            position=pos+1,
        )

    @app.get("/learn/practice")
    def public_encyclopedia_practice():
        rows, origin = rows_for_public()
        number = _bounded_number("number", 1, DIGITS)
        card = _article(rows, number)
        return display(
            "practice", title="Практикум самонаблюдения",
            description="72 редакционных упражнения и самостоятельные вопросы. Выбирайте темы без привязки к дате рождения. Сохранение материала в коллекцию — только по явному выбору пользователя.",
            cards=_cards(rows), card=card, origin=origin,
            total_practices=sum(len(rows[n]["practice"]) for n in DIGITS),
        )

    @app.get("/learn/evidence")
    def public_encyclopedia_evidence():
        return display(
            "evidence", title="Источники, доказательность и границы",
            description="Чем отличаются авторские символы, арифметика, научный самоотчёт, философский ракурс и практические упражнения.",
            references=EVIDENCE_SOURCES,
        )
