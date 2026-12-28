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

from numerology_bot.paired_report import (  # noqa: F401 - public helper exports retained
    DIALOGUE,
    PAIR_TOPICS,
    calculate_comparison,
    compare_reports,
    render_pair_pdf,
)

LOG = logging.getLogger(__name__)


def _display_date(value: str) -> str:
    return value if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) else ""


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
                        except (
                            OSError,
                            sqlite3.Error,
                            ValueError,
                            KeyError,
                            TypeError,
                        ):
                            from numerology_bot.knowledge_store import seed_rows

                            LOG.warning(
                                "Pair portrait knowledge unavailable; using approved embedded release"
                            )
                            rows = seed_rows()
                        patterns, source = await app.config["PATTERNS_CATALOG"].get()
                        depth, depth_source = await app.config["PAIR_DEPTH_CATALOG"].get()
                        return rows, patterns["pairs"], depth, "neon" if source == depth_source == "neon" else "reserve"

                    rows, pairs, depth, pair_source = asyncio.run(editorial())
                    result = calculate_comparison(first, second, rows, pairs, depth)
                    if request.form.get("action") == "pdf":
                        return send_file(
                            BytesIO(render_pair_pdf(result)),
                            mimetype="application/pdf",
                            as_attachment=True,
                            download_name="Numerology-pair.pdf",
                            max_age=0,
                        )

        return render_template(
            "numerology_pair.html",
            result=result,
            error=error,
            first_date=first_date,
            second_date=second_date,
            consent=consent,
            today=date.today().isoformat(),
            dialogue=DIALOGUE,
            pair_topics=PAIR_TOPICS,
            pair_source=pair_source,
        ), 400 if error else 200
