"""A privacy-preserving comparison of two dates, using the same day-number engine as the individual portrait.

The report is a transient view: no partner information is written to the
portal database, session, Telegram, or an external service.
"""
from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
from datetime import date
from io import BytesIO

from numerology_bot.engine import calculate

# Existing conversation prompts from telegram_bot/numerology_bot/explorer.py.
# They are deliberately independent of the numerical result.
DIALOGUE = (
    ("01", "Общение",
     "Расскажите о недавнем недопонимании. Что каждый тогда услышал, а что хотел сказать?"),
    ("02", "Близость и границы",
     "Назовите по одному привычному способу сблизиться и по одному способу попросить пространство."),
    ("03", "Совместные планы",
     "Выберите одно общее дело. Запишите, кто начнёт, что значит «готово» и когда сверитесь."),
)

_DIGITS = "123456789"
LOG = logging.getLogger(__name__)


def _display_date(value: str) -> str:
    """Redisplay only the bounded input format, rather than arbitrary POST data."""
    return value if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) else ""


def _count_symbols(matrix: dict, digit: str) -> int:
    """Count the symbol itself; an empty cell (or historical dash) counts zero."""
    return str(matrix.get(digit) or "").count(digit)


def compare_reports(first: dict, second: dict) -> dict:
    """Describe the literal two matrices, without compatibility metrics."""
    rows = []
    shared, first_only, second_only, absent = [], [], [], []
    for digit in _DIGITS:
        a = _count_symbols(first["matrix"], digit)
        b = _count_symbols(second["matrix"], digit)
        if a and b:
            shared.append(digit)
            state = "shared"
            description = "Есть в обеих" if a != b else "Одинаковая частота"
        elif a:
            first_only.append(digit)
            state, description = "first", "Только в первой"
        elif b:
            second_only.append(digit)
            state, description = "second", "Только во второй"
        else:
            absent.append(digit)
            state, description = "absent", "Нет в обеих"
        rows.append({
            "digit": digit, "first": a, "second": b,
            "state": state, "description": description,
        })
    return {
        "rows": rows, "shared": shared, "first_only": first_only,
        "second_only": second_only, "absent": absent,
    }


def _day_portrait(birth: date, rows: dict) -> dict:
    profile = calculate(birth)
    base = rows[profile.archetype]["base"]
    steps = [birth.day]
    while steps[-1] > 9:
        steps.append(sum(map(int, str(steps[-1]))))
    return {
        "number": profile.archetype,
        "birth": birth.strftime("%d.%m.%Y"),
        "day_steps": steps,
        "formula": " → ".join(map(str, steps)),
        "title": base["title"],
        "theme": base["content"]["theme"],
        "motto": base["content"]["motto"],
        "working_numbers": profile.working_numbers,
        "matrix": {digit: digit * profile.count(int(digit)) for digit in _DIGITS},
    }


def calculate_comparison(first: date, second: date, rows=None, pairs=None) -> dict:
    """One archetype per birth day; pair text is selected by unordered key."""
    if rows is None:
        from numerology_bot.knowledge_store import seed_rows

        rows = seed_rows()
    a, b = _day_portrait(first, rows), _day_portrait(second, rows)
    key = "-".join(map(str, sorted((a["number"], b["number"]))))
    return {
        "first": a, "second": b,
        "pair_key": key,
        "pair_text": pairs[key] if pairs is not None else None,
        "comparison": compare_reports(a, b),
    }


PAIR_TOPICS = (
    ("family", "Семья и близость"),
    ("friendship", "Дружба"),
    ("work", "Работа и партнёрство"),
    ("conflict", "Возможные разногласия"),
    ("agreement", "Способы договориться"),
)


def render_pair_pdf(result: dict) -> bytes:
    """Build a transient two-page printable report; do not include full dates."""
    from xml.sax.saxutils import escape

    from numerology_bot.extended_pdf import _fonts
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    _fonts()
    ink = colors.HexColor("#273039")
    soft = colors.HexColor("#444f58")
    accent = colors.HexColor("#27635c")
    styles = {
        "heading": ParagraphStyle("pair-heading", fontName="NumDisplay", fontSize=21, leading=28, textColor=ink,
                                  spaceAfter=12),
        "sub": ParagraphStyle("pair-sub", fontName="NumBold", fontSize=11.5, leading=16, textColor=accent,
                              spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("pair-body", fontName="NumBody", fontSize=10.2, leading=14.5, textColor=ink,
                               spaceAfter=7),
        "small": ParagraphStyle("pair-small", fontName="NumBody", fontSize=8.5, leading=12, textColor=soft,
                                spaceAfter=5),
    }

    def paragraph(text, style="body"):
        return Paragraph(escape(str(text)), styles[style])

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=42, rightMargin=42,
                            topMargin=42, bottomMargin=50, title="Numerology · Пространство двоих",
                            author="Numerology")

    def footer(canvas, document):
        canvas.setStrokeColor(colors.HexColor("#c4cbc9"))
        canvas.line(42, 35, A4[0] - 42, 35)
        canvas.setFillColor(soft)
        canvas.setFont("NumBody", 8)
        canvas.drawString(42, 22, "NUMEROLOGY · Символические темы для диалога")
        canvas.drawRightString(A4[0] - 42, 22, str(document.page))

    story = [paragraph("Пространство двоих", "heading"),
             paragraph("Символические образы и приглашение к разговору, не оценка совместимости.", "small")]
    for label, profile in (("Первый портрет", result["first"]), ("Второй портрет", result["second"])):
        story.extend((paragraph(f"{label} · {profile['formula']}: {profile['title']}", "sub"),
                      paragraph(profile["theme"]), paragraph(profile["motto"])))
    pair = result["pair_text"]
    if pair is not None:
        story.append(paragraph(pair["title"], "sub"))
        for key, label in PAIR_TOPICS:
            story.extend((paragraph(label, "sub"), paragraph(pair[key])))
    else:
        story.append(paragraph("Редакционный комментарий к паре пока недоступен.", "small"))
    story.extend((PageBreak(), paragraph("Две матрицы", "heading"),
                  paragraph("Числа в таблице — точные количества цифр, а не баллы способностей.", "small")))

    def table(data, widths, *, header=True):
        result_table = Table(data, colWidths=widths)
        rules = [
            ("FONTNAME", (0, 0), (-1, -1), "NumBody"),
            ("TEXTCOLOR", (0, 0), (-1, -1), ink),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("GRID", (0, 0), (-1, -1), .45, colors.HexColor("#c4cbc9")),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
        ]
        if header:
            rules.extend((("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dce8e4")),
                          ("FONTNAME", (0, 0), (-1, 0), "NumBold")))
        result_table.setStyle(TableStyle(rules))
        return result_table

    for label, profile in (("Первый портрет", result["first"]), ("Второй портрет", result["second"])):
        story.append(paragraph(label, "sub"))
        story.append(paragraph("Рабочие числа: " + " · ".join(map(str, profile["working_numbers"])), "small"))
        data = [[f"{digit}: {profile['matrix'][digit] or '—'}" for digit in line] for line in ("147", "258", "369")]
        story.append(table(data, [doc.width / 3] * 3, header=False))
    story.extend((Spacer(1, 7), paragraph("Частоты цифр 1–9", "sub")))
    comparison = result["comparison"]["rows"]
    story.append(table([["Цифра", *[r["digit"] for r in comparison]],
                        ["Первая", *[str(r["first"]) for r in comparison]],
                        ["Вторая", *[str(r["second"]) for r in comparison]]],
                       [doc.width * .19] + [doc.width * .81 / 9] * 9))
    story.append(paragraph("Три темы для разговора", "sub"))
    for _, label, question in DIALOGUE:
        story.append(paragraph(f"{label}: {question}"))
    story.append(paragraph("Свобода выбора, согласие и реальные обстоятельства важнее любых символических чисел.", "small"))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def register(app, _db):
    """Register on the existing app: its auth middleware supplies CSRF and headers."""
    from flask import abort, render_template, request, send_file

    @app.route("/pair", methods=["GET", "POST"])
    def numerology_pair():
        if not app.config["SUITE_ENABLED"]:
            abort(404)

        first_date = second_date = ""
        error = result = pair_source = None
        consent = False
        if request.method == "POST":
            from hr_v82 import parse_birth

            first_date = _display_date(request.form.get("first_date", ""))
            second_date = _display_date(request.form.get("second_date", ""))
            consent = request.form.get("consent") == "1"
            if not consent:
                error = "Подтверди, что у тебя есть согласие человека или обе даты вымышлены."
            else:
                try:
                    first = parse_birth(first_date)
                    second = parse_birth(second_date)
                except ValueError:
                    error = "Проверь обе даты: с 01.01.1900 по сегодняшний день."
                else:
                    async def editorial():
                        try:
                            rows, _ = await app.config["KNOWLEDGE_CATALOG"].get()
                        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                            from numerology_bot.knowledge_store import seed_rows

                            LOG.warning("Pair portrait knowledge unavailable; using approved embedded release")
                            rows = seed_rows()
                        patterns, source = await app.config["PATTERNS_CATALOG"].get()
                        return rows, patterns["pairs"], source

                    rows, pairs, pair_source = asyncio.run(editorial())
                    result = calculate_comparison(first, second, rows, pairs)
                    if request.form.get("action") == "pdf":
                        return send_file(BytesIO(render_pair_pdf(result)), mimetype="application/pdf",
                                         as_attachment=True, download_name="Numerology-pair.pdf",
                                         max_age=0)

        return render_template(
            "numerology_pair.html", result=result, error=error,
            first_date=first_date, second_date=second_date, consent=consent,
            today=date.today().isoformat(), dialogue=DIALOGUE, pair_topics=PAIR_TOPICS,
            pair_source=pair_source,
        ), 400 if error else 200
