"""On-demand private development book. No persistent PDF or network calls."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from math import cos, pi, sin
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from flask import Response, abort, g, redirect, render_template, request, url_for
from numerology_bot.extended_pdf import _fonts
from personality_lab import BY_KEY, DOMAINS, today
from reportlab.graphics.shapes import (
    Circle,
    Drawing,
    Line,
    Polygon,
    PolyLine,
    Rect,
    String,
)
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from scientific_profile import INTERESTS, VALUES

SECTIONS = {
    "profile": "Пять черт и личные предпочтения",
    "checkins": "Оценки восьми сфер и динамика",
    "experiments": "Мои эксперименты и наблюдения",
    "decisions": "Мои собственные выводы (текст)",
    "change_route": "Мои цели и месячные обзоры (текст)",
    "journal": "Дневник: частота чувств и тем (без текста)",
    "decision_workshop": "Итоги мастерской решений (личный текст)",
}
MAX_WORKSHOP_PDF = 60
PAPER = HexColor("#f5eedf")
INK = HexColor("#312a24")
ACCENT = HexColor("#395e59")
GOLD = HexColor("#a58b5b")
LINE = HexColor("#cec0a6")


def selected_data(conn, uid, sections, start, end):
    """Strict owner and date filters; only requested sections are read."""
    result = {}
    period = (uid, start.isoformat(), end.isoformat())
    zone = ZoneInfo("Europe/Kyiv")
    begin = (
        datetime.combine(start, datetime.min.time(), zone).astimezone(UTC).isoformat()
    )
    finish = (
        datetime.combine(end + timedelta(days=1), datetime.min.time(), zone)
        .astimezone(UTC)
        .isoformat()
    )
    timestamp_period = (uid, begin, finish)

    def local_day(value):
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(zone).date().isoformat()

    if "profile" in sections:
        history = [
            {
                **dict(r),
                "completed": local_day(r["completed"]),
                "score": json.loads(r["scores"]),
            }
            for r in conn.execute(
                "SELECT completed,locale,version,scores FROM profile_ipip WHERE user_id=? AND julianday(completed)>=julianday(?) "
                "AND julianday(completed)<julianday(?) ORDER BY completed",
                timestamp_period,
            )
        ]
        pref = conn.execute(
            "SELECT interests,values_json,note,updated FROM profile_preferences "
            "WHERE user_id=? AND julianday(updated)>=julianday(?) AND julianday(updated)<julianday(?)",
            timestamp_period,
        ).fetchone()
        result["profile"] = (history, dict(pref) if pref else None)
    if "checkins" in sections:
        result["checkins"] = [
            dict(r)
            for r in conn.execute(
                "SELECT day,domain,value FROM personality_checkin WHERE user_id=? AND day BETWEEN ? AND ? "
                "ORDER BY day,domain",
                period,
            )
        ]
    if "experiments" in sections:
        result["experiments"] = [
            dict(r)
            for r in conn.execute(
                "SELECT domain,planned_day,step,status,observation FROM personality_experiment WHERE user_id=? "
                "AND planned_day BETWEEN ? AND ? ORDER BY planned_day,id",
                period,
            )
        ]
    if "decisions" in sections:
        result["decisions"] = [
            {"day": local_day(r["updated"]), "decision": r["decision"]}
            for r in conn.execute(
                "SELECT updated,decision FROM reflection_entry WHERE user_id=? "
                "AND status='closed' AND decision<>'' AND julianday(updated)>=julianday(?) "
                "AND julianday(updated)<julianday(?) ORDER BY updated",
                timestamp_period,
            )
        ]
    if "change_route" in sections:
        goals = [
            {**dict(r), "updated": local_day(r["updated"])}
            for r in conn.execute(
                "SELECT domain,title,reason,evidence,due,status,updated FROM change_goal WHERE user_id=? "
                "AND julianday(updated)>=julianday(?) AND julianday(updated)<julianday(?) ORDER BY updated",
                timestamp_period,
            )
        ]
        reviews = [
            {**dict(r), "updated": local_day(r["updated"])}
            for r in conn.execute(
                "SELECT month,noticed,learned,next_step,updated FROM change_review WHERE user_id=? "
                "AND julianday(updated)>=julianday(?) AND julianday(updated)<julianday(?) ORDER BY month",
                timestamp_period,
            )
        ]
        result["change_route"] = (goals, reviews)
    if "journal" in sections:
        from self_discovery import journal_summary
        result["journal"] = journal_summary(conn, uid, start, end)
    if "decision_workshop" in sections:
        # Only reviewed choices, never original situation text or unchosen options.
        completed = []
        current_filter = "user_id=? AND julianday(reviewed_at)>=julianday(?) AND julianday(reviewed_at)<julianday(?)"
        history_filter = ("user_id=? AND julianday(json_extract(snapshot,'$.reviewed_at'))>=julianday(?) "
                          "AND julianday(json_extract(snapshot,'$.reviewed_at'))<julianday(?)")
        total = conn.execute("SELECT COUNT(*) FROM decision_worksheet WHERE "+current_filter,
                             timestamp_period).fetchone()[0]
        total += conn.execute("SELECT COUNT(*) FROM decision_revision WHERE "+history_filter,
                              timestamp_period).fetchone()[0]
        for row in conn.execute(
            "SELECT entry_id,options,chosen,reason,outcome,lesson,reviewed_at FROM decision_worksheet "
            "WHERE "+current_filter+" ORDER BY julianday(reviewed_at) DESC,entry_id DESC LIMIT ?",
            (*timestamp_period, MAX_WORKSHOP_PDF),
        ):
            completed.append((row["entry_id"], dict(row), json.loads(row["options"])))
        for row in conn.execute(
            "SELECT entry_id,snapshot FROM decision_revision WHERE "+history_filter+
            " ORDER BY julianday(json_extract(snapshot,'$.reviewed_at')) DESC,entry_id DESC,revision DESC LIMIT ?",
            (*timestamp_period, MAX_WORKSHOP_PDF),
        ):
            past = json.loads(row["snapshot"])
            completed.append((row["entry_id"], past, past["options"]))
        completed = sorted(completed, key=lambda item: item[1]["reviewed_at"], reverse=True)[:MAX_WORKSHOP_PDF]
        result["decision_workshop"] = {
            "total": total,
            "situations": len({entry_id for entry_id, _, _ in completed}),
            "rows": [
                {"day": local_day(row["reviewed_at"]), "choice": options[row["chosen"]]["title"],
                 "reason": row["reason"], "outcome": row["outcome"], "lesson": row["lesson"]}
                for _, row, options in sorted(completed, key=lambda item: item[1]["reviewed_at"])
            ],
        }
    return result


# All graphical constructs below are a pure rendering of selected_data. No
# source lookups, derived personality classifications, or hidden date filling.
WIDTH = 486
DARK = HexColor("#263438")
DARK_EDGE = HexColor("#526764")
PALE = HexColor("#e7deca")
SOFT = HexColor("#6a5948")
WHITE = HexColor("#f8f1e3")
LIGHT_TEAL = HexColor("#b9dfcb")
LIGHT_GOLD = HexColor("#e2bc80")
COPPER = HexColor("#925f4a")
DOMAIN_COLORS = tuple(
    map(
        HexColor,
        (
            "#386663",
            "#806b45",
            "#81536a",
            "#3b6682",
            "#805f3d",
            "#536c45",
            "#695a80",
            "#a35d4e",
        ),
    )
)
TRAIT_KEYS = ("Э", "Д", "С", "У", "И")
TRAIT_SHORT = (
    "Экстраверсия",
    "Доброжелательность",
    "Добросовестность",
    "Эмоц. устойчивость",
    "Интеллект / воображение",
)
STATUS_NAMES = {"planned": "В планах", "tried": "Попробовал", "skipped": "Пропустил"}
STATUS_COLORS = {"planned": GOLD, "tried": ACCENT, "skipped": COPPER}


@dataclass(frozen=True)
class BookTheme:
    name: str
    heading_font: str
    label: str
    PAPER: Color
    INK: Color
    ACCENT: Color
    GOLD: Color
    LINE: Color
    DARK: Color
    DARK_EDGE: Color
    PANEL: Color
    SOFT: Color
    WHITE: Color
    LIGHT_TEAL: Color
    LIGHT_GOLD: Color
    COPPER: Color
    RADAR_FILL: Color
    TABLE_ALT: Color
    CHAPTER: Color
    DOMAIN_COLORS: tuple

    @property
    def STATUS_COLORS(self):
        return {
            "planned": self.CHAPTER
            if self.name == "folio"
            else self.LIGHT_GOLD
            if self.name == "atlas"
            else self.GOLD,
            "tried": self.ACCENT,
            "skipped": self.COPPER,
        }


def _theme(name, font, label, colors, domains):
    return BookTheme(
        name, font, label, *map(HexColor, colors), tuple(map(HexColor, domains))
    )


THEMES = {
    "folio": _theme(
        "folio",
        "NumDisplay",
        "LIBER VITAE",
        (
            "#f5eedf",
            "#312a24",
            "#395e59",
            "#a58b5b",
            "#cec0a6",
            "#263438",
            "#526764",
            "#f0e7d5",
            "#6a5948",
            "#f8f1e3",
            "#b9dfcb",
            "#e2bc80",
            "#925f4a",
            "#35534d",
            "#efe4ce",
            "#775c36",
        ),
        (
            "#386663",
            "#806b45",
            "#81536a",
            "#3b6682",
            "#805f3d",
            "#536c45",
            "#695a80",
            "#a35d4e",
        ),
    ),
    "atlas": _theme(
        "atlas",
        "NumBold",
        "ATLAS OBSERVATIONIS",
        (
            "#f8fcfd",
            "#17323c",
            "#236178",
            "#8b7751",
            "#bdcfd7",
            "#eaf3f7",
            "#a4c1cf",
            "#f0f6f8",
            "#4c6570",
            "#18343f",
            "#216b74",
            "#89642e",
            "#9b5542",
            "#d4e8ec",
            "#e8f1f4",
            "#315c70",
        ),
        (
            "#226b74",
            "#92702c",
            "#865579",
            "#356d95",
            "#955b30",
            "#477c5b",
            "#655995",
            "#a15247",
        ),
    ),
    "modern": _theme(
        "modern",
        "NumDisplay",
        "PERSONAL EDITION",
        (
            "#182128",
            "#f3eee6",
            "#e3bf85",
            "#c7a477",
            "#4e626b",
            "#101a21",
            "#4b6870",
            "#25323b",
            "#b5c4c9",
            "#f4f5ec",
            "#9eddd0",
            "#efc68a",
            "#e6a18a",
            "#28494c",
            "#202d36",
            "#edc88d",
        ),
        (
            "#99d8ce",
            "#e7bc7e",
            "#dea5c0",
            "#99c5e3",
            "#dfb691",
            "#aad2aa",
            "#c4b5e3",
            "#e5a28e",
        ),
    ),
}


def _text(drawing, x, y, text, *, size=9, color=INK, font="NumBody", align="start"):
    drawing.add(
        String(
            x,
            y,
            str(text),
            fontName=font,
            fontSize=size,
            fillColor=color,
            textAnchor=align,
        )
    )


def _panel(drawing, x, y, width, height, pal, *, dark=False, radius=8):
    drawing.add(
        Rect(
            x,
            y,
            width,
            height,
            rx=radius,
            ry=radius,
            fillColor=pal.DARK if dark else pal.PANEL,
            strokeColor=pal.GOLD if dark else pal.LINE,
            strokeWidth=0.65,
        )
    )


def _polar(cx, cy, radius, i, n):
    angle = pi / 2 - 2 * pi * i / n
    return cx + radius * cos(angle), cy + radius * sin(angle)


def _flat(points):
    return [v for point in points for v in point]


def _diamond(d, x, y, r, color):
    d.add(
        Polygon(
            [x - r, y, x, y + r, x + r, y, x, y - r], strokeColor=None, fillColor=color
        )
    )


def _valid_ipip(row):
    values = row.get("score")
    return (
        isinstance(values, (tuple, list))
        and len(values) == 5
        and all(type(x) is int and 10 <= x <= 50 for x in values)
        and isinstance(row.get("locale"), str)
        and isinstance(row.get("version"), str)
    )


def _compatible_pair(history):
    """Latest valid result and nearest earlier result of identical locale/version."""
    valid = [row for row in history if _valid_ipip(row)]
    if not valid:
        return None, None
    last = valid[-1]
    previous = next(
        (
            r
            for r in reversed(valid[:-1])
            if (r["locale"], r["version"]) == (last["locale"], last["version"])
        ),
        None,
    )
    return last, previous


def _date_text(value):
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return str(value)[:10]


def _cover_art(pal):
    d = Drawing(WIDTH, 188)
    _panel(d, 0, 0, WIDTH, 188, pal, dark=True, radius=9)
    cx, cy = WIDTH / 2, 94
    if pal.name == "atlas":
        for x in range(16, WIDTH, 16):
            d.add(
                Line(
                    x,
                    13,
                    x,
                    174,
                    strokeColor=pal.DARK_EDGE,
                    strokeWidth=0.23,
                    strokeDashArray=[1, 4],
                )
            )
        for y in range(16, 181, 16):
            d.add(
                Line(
                    13,
                    y,
                    WIDTH - 13,
                    y,
                    strokeColor=pal.DARK_EDGE,
                    strokeWidth=0.23,
                    strokeDashArray=[1, 4],
                )
            )
        for x in (156, 330):
            for rad in (32, 52, 69):
                d.add(
                    Circle(
                        x,
                        94,
                        rad,
                        strokeColor=pal.DARK_EDGE,
                        strokeWidth=0.65,
                        fillColor=None,
                    )
                )
            d.add(
                Line(
                    x - 75, 94, x + 75, 94, strokeColor=pal.LIGHT_TEAL, strokeWidth=0.7
                )
            )
            d.add(Line(x, 20, x, 168, strokeColor=pal.LIGHT_TEAL, strokeWidth=0.7))
        for x, n in ((156, 5), (330, 8)):
            coords = [_polar(x, 94, 59, i, n) for i in range(n)]
            d.add(
                Polygon(
                    _flat(coords),
                    strokeColor=pal.LIGHT_TEAL,
                    fillColor=None,
                    strokeWidth=1.3,
                )
            )
            for xx, yy in coords:
                _diamond(d, xx, yy, 2.6, pal.LIGHT_GOLD)
        _text(d, 16, 12, "ATLAS  /  STRUCTURA", size=8, color=pal.WHITE, font="NumBold")
        _text(
            d,
            WIDTH - 16,
            12,
            "Схема · не данные",
            size=7.6,
            color=pal.WHITE,
            align="end",
        )
        return d
    if pal.name == "modern":
        for radius in (34, 57, 79):
            d.add(
                Circle(
                    336,
                    94,
                    radius,
                    strokeColor=pal.DARK_EDGE,
                    strokeWidth=0.5,
                    fillColor=None,
                )
            )
        waves = []
        for phase, color in ((0, pal.LIGHT_GOLD), (pi, pal.LIGHT_TEAL)):
            points = [
                (26 + x * 5.8, 94 + 37 * sin(x * pi / 18 + phase)) for x in range(76)
            ]
            d.add(
                PolyLine(
                    _flat(points), strokeColor=color, strokeWidth=1.8, fillColor=None
                )
            )
            waves.append(points)
        for i in range(1, 75, 5):
            d.add(
                Line(
                    *waves[0][i],
                    *waves[1][i],
                    strokeColor=pal.DARK_EDGE,
                    strokeWidth=0.65,
                )
            )
            _diamond(d, *waves[0][i], 2, pal.LIGHT_GOLD)
        d.add(Line(25, 26, WIDTH - 25, 26, strokeColor=pal.LIGHT_GOLD, strokeWidth=0.5))
        _text(
            d,
            26,
            13,
            "NUMEROLOGY  /  PERSONAL EDITION",
            size=8,
            color=pal.LIGHT_GOLD,
            font="NumBold",
        )
        _text(
            d,
            WIDTH - 26,
            13,
            "PRIVATE · OBSERVATIONS",
            size=7.5,
            color=pal.WHITE,
            align="end",
        )
        return d
    for r in (21, 38, 60, 75, 84):
        d.add(
            Circle(
                cx,
                cy,
                r,
                strokeColor=pal.LIGHT_GOLD if r in (38, 84) else pal.DARK_EDGE,
                fillColor=None,
                strokeWidth=0.7 if r in (38, 84) else 0.5,
            )
        )
    for i in range(48):
        a, b = (
            _polar(cx, cy, 82 if i % 4 == 0 else 79, i, 48),
            _polar(cx, cy, 86, i, 48),
        )
        d.add(
            Line(
                *a,
                *b,
                strokeColor=pal.LIGHT_GOLD if i % 4 == 0 else pal.DARK_EDGE,
                strokeWidth=0.5,
            )
        )
    for n, offset in ((5, 0), (8, 1)):
        points = [_polar(cx, cy, 59 + offset * 13, i, n) for i in range(n)]
        d.add(
            Polygon(
                _flat(points),
                strokeColor=pal.LIGHT_TEAL if n == 5 else pal.LIGHT_GOLD,
                fillColor=None,
                strokeWidth=0.75,
            )
        )
        for x, y in points:
            _diamond(d, x, y, 2.5, pal.LIGHT_TEAL if n == 5 else pal.LIGHT_GOLD)
    # Decorative folio compass: never depicts a user's scores.
    for i in range(8):
        x, y = _polar(cx, cy, 75, i, 8)
        d.add(Line(cx, cy, x, y, strokeColor=pal.DARK_EDGE, strokeWidth=0.5))
    d.add(
        Circle(
            cx,
            cy,
            13,
            strokeColor=pal.LIGHT_GOLD,
            fillColor=pal.DARK_EDGE,
            strokeWidth=0.8,
        )
    )
    _diamond(d, cx, cy, 8, pal.LIGHT_GOLD)
    for x in (36, WIDTH - 36):
        direction = 1 if x == 36 else -1
        d.add(
            Line(
                x,
                94,
                x + direction * 105,
                94,
                strokeColor=pal.LIGHT_GOLD,
                strokeWidth=0.55,
            )
        )
        for shift in (-11, 11):
            d.add(
                Line(
                    x + direction * 16,
                    94 + shift,
                    x + direction * 81,
                    94 + shift,
                    strokeColor=pal.DARK_EDGE,
                    strokeWidth=0.4,
                )
            )
        _diamond(d, x, 94, 3, pal.LIGHT_GOLD)
        _diamond(d, x + direction * 105, 94, 2, pal.LIGHT_TEAL)
    _text(d, 24, 21, "LIBER VITAE", size=8, color=pal.LIGHT_TEAL, font="NumBold")
    _text(
        d,
        WIDTH - 24,
        21,
        "SELF-REPORT  /  PRIVATE",
        size=7.4,
        color=pal.LIGHT_GOLD,
        align="end",
    )
    return d


def _profile_radar(last, previous, pal):
    """True 10–50 sum scale. The centre is 10, not a percentile or zero."""
    d = Drawing(WIDTH, 245)
    _panel(d, 0, 0, WIDTH, 245, pal, dark=True)
    cx, cy, r = 119, 120, 82

    def points(row):
        return [
            _polar(cx, cy, r * (v - 10) / 40, i, 5) for i, v in enumerate(row["score"])
        ]

    current = points(last)
    d.add(Polygon(_flat(current), fillColor=pal.RADAR_FILL, strokeColor=None))
    for level in (20, 30, 40, 50):
        axes = [_polar(cx, cy, r * (level - 10) / 40, i, 5) for i in range(5)]
        d.add(
            Polygon(
                _flat(axes),
                strokeColor=pal.DARK_EDGE if level < 50 else pal.LIGHT_GOLD,
                strokeWidth=0.6,
                fillColor=None,
            )
        )
        # Labels run beside the vertical axis instead of covering the vertices.
        _text(
            d, cx + 4, cy + r * (level - 10) / 40 + 1, level, size=6.7, color=pal.WHITE
        )
    for i, label in enumerate(TRAIT_KEYS):
        x, y = _polar(cx, cy, r, i, 5)
        d.add(Line(cx, cy, x, y, strokeColor=pal.DARK_EDGE, strokeWidth=0.55))
        lx, ly = _polar(cx, cy, r + 13, i, 5)
        _text(
            d,
            lx,
            ly - 3,
            label,
            size=10,
            color=pal.WHITE,
            font="NumBold",
            align="middle",
        )
    _text(d, cx + 4, cy - 8, "10", size=6.7, color=pal.WHITE)
    if previous:
        old = points(previous)
        d.add(
            Polygon(
                _flat(old),
                fillColor=None,
                strokeColor=pal.LIGHT_GOLD,
                strokeWidth=1.6,
                strokeDashArray=[4, 3],
            )
        )
        for x, y in old:
            d.add(
                Circle(
                    x,
                    y,
                    2.4,
                    fillColor=pal.DARK,
                    strokeColor=pal.LIGHT_GOLD,
                    strokeWidth=1,
                )
            )
    d.add(
        Polygon(
            _flat(current), fillColor=None, strokeColor=pal.LIGHT_TEAL, strokeWidth=1.8
        )
    )
    for x, y in current:
        d.add(
            Circle(
                x,
                y,
                3,
                fillColor=pal.LIGHT_TEAL,
                strokeColor=pal.DARK,
                strokeWidth=0.65,
            )
        )
    d.add(Line(238, 18, 238, 227, strokeColor=pal.DARK_EDGE, strokeWidth=0.65))
    _text(d, 252, 220, "ШКАЛА  ·  СУММА", size=8, color=pal.LIGHT_GOLD, font="NumBold")
    _text(
        d,
        453,
        220,
        "Δ" if previous else "/50",
        size=9,
        color=pal.LIGHT_GOLD,
        font="NumBold",
        align="end",
    )
    for i, label in enumerate(TRAIT_SHORT):
        y = 192 - i * 35
        _text(d, 252, y, label, size=9, color=pal.WHITE)
        d.add(Rect(252, y - 14, 128, 6, fillColor=pal.DARK_EDGE, strokeColor=None))
        value = last["score"][i]
        if value > 10:
            d.add(
                Rect(
                    252,
                    y - 14,
                    128 * (value - 10) / 40,
                    6,
                    fillColor=pal.LIGHT_TEAL,
                    strokeColor=None,
                )
            )
        if previous:
            x = 252 + 128 * (previous["score"][i] - 10) / 40
            d.add(
                Line(x, y - 17, x, y - 5, strokeColor=pal.LIGHT_GOLD, strokeWidth=1.2)
            )
        _text(d, 391, y - 12, str(value), size=11, color=pal.WHITE, font="NumBold")
        if previous:
            delta = value - previous["score"][i]
            _text(
                d,
                453,
                y - 12,
                f"{delta:+d}" if delta else "0",
                size=10,
                color=pal.LIGHT_GOLD,
                font="NumBold",
                align="end",
            )
        else:
            _text(d, 453, y - 12, "/50", size=8, color=pal.WHITE, align="end")
    # Legends are keyed to actual result availability.
    d.add(Line(23, 19, 43, 19, strokeColor=pal.LIGHT_TEAL, strokeWidth=1.7))
    _text(d, 48, 16, "Последняя", size=8, color=pal.WHITE)
    if previous:
        d.add(
            Line(
                116,
                19,
                136,
                19,
                strokeColor=pal.LIGHT_GOLD,
                strokeWidth=1.5,
                strokeDashArray=[4, 3],
            )
        )
        _text(d, 141, 16, "Предыдущая", size=8, color=pal.WHITE)
    return d


def _ipip_history_plot(history, last, pal):
    compatible = [
        r
        for r in history
        if _valid_ipip(r)
        and (r["locale"], r["version"]) == (last["locale"], last["version"])
    ]
    d = Drawing(WIDTH, 178)
    _panel(d, 0, 0, WIDTH, 178, pal)
    dates = [date.fromisoformat(r["completed"][:10]) for r in compatible]
    first, end = min(dates), max(dates)
    span = (end - first).days
    x0, x1 = 172, WIDTH - 15
    colors = pal.DOMAIN_COLORS
    for i, trait in enumerate(TRAIT_SHORT):
        y = 145 - i * 28
        _text(d, 12, y + 7, trait, size=8.3, color=pal.INK)
        for yy in (y - 5, y + 11):
            d.add(Line(x0, yy, x1, yy, strokeColor=pal.LINE, strokeWidth=0.45))
        for row, day in zip(compatible, dates):
            x = x0 + (x1 - x0) * ((day - first).days / span if span else 0.5)
            yy = y - 5 + 16 * (row["score"][i] - 10) / 40
            d.add(Circle(x, yy, 2.6, fillColor=colors[i], strokeColor=None))
        _text(d, x0 - 4, y - 6, "10", size=6.5, color=pal.SOFT, align="end")
        _text(d, x0 - 4, y + 10, "50", size=6.5, color=pal.SOFT, align="end")
    _text(d, x0, 6, first.strftime("%d.%m.%Y"), size=7.1, color=pal.SOFT)
    _text(d, x1, 6, end.strftime("%d.%m.%Y"), size=7.1, color=pal.SOFT, align="end")
    return d


def _wheel_snapshot(rows):
    """One observed day only. Never combine values from different dates."""
    if not rows:
        return None, {}
    day = max(r["day"] for r in rows)
    return day, {r["domain"]: r["value"] for r in rows if r["day"] == day}


def _domain_wheel(values, pal):
    d = Drawing(WIDTH, 252)
    _panel(d, 0, 0, WIDTH, 252, pal, dark=True)
    cx, cy, r = 119, 126, 91
    measured = [
        (i, values[domain.key])
        for i, domain in enumerate(DOMAINS)
        if domain.key in values
    ]
    # A filled polygon is warranted only for all eight measured spokes.
    if len(measured) == len(DOMAINS):
        shape = [_polar(cx, cy, r * v / 10, i, 8) for i, v in measured]
        d.add(Polygon(_flat(shape), fillColor=pal.RADAR_FILL, strokeColor=None))
    for level in (2, 4, 6, 8, 10):
        d.add(
            Polygon(
                _flat([_polar(cx, cy, r * level / 10, i, 8) for i in range(8)]),
                strokeColor=pal.LIGHT_GOLD if level == 10 else pal.DARK_EDGE,
                strokeWidth=0.55,
                fillColor=None,
            )
        )
        _text(d, cx + 3, cy + r * level / 10 - 2, level, size=6.5, color=pal.WHITE)
    for i, domain in enumerate(DOMAINS):
        x, y = _polar(cx, cy, r, i, 8)
        d.add(Line(cx, cy, x, y, strokeColor=pal.DARK_EDGE, strokeWidth=0.55))
        lx, ly = _polar(cx, cy, r + 12, i, 8)
        _text(
            d,
            lx,
            ly - 3,
            f"{i + 1:02d}",
            size=7.5,
            color=pal.WHITE,
            font="NumBold",
            align="middle",
        )
    if len(measured) == len(DOMAINS):
        d.add(
            Polygon(
                _flat(shape),
                fillColor=None,
                strokeColor=pal.LIGHT_TEAL,
                strokeWidth=1.5,
            )
        )
    for i, value in measured:
        x, y = _polar(cx, cy, r * value / 10, i, 8)
        d.add(Line(cx, cy, x, y, strokeColor=pal.LIGHT_TEAL, strokeWidth=1.6))
        # Zero is an observed point at the centre, not an absent value.
        d.add(
            Circle(
                x, y, 3, strokeColor=pal.DARK, fillColor=pal.LIGHT_TEAL, strokeWidth=0.6
            )
        )
    d.add(Line(237, 16, 237, 236, strokeColor=pal.DARK_EDGE, strokeWidth=0.6))
    _text(
        d,
        250,
        231,
        "СФЕРА  ·  САМООЦЕНКА",
        size=8,
        color=pal.LIGHT_GOLD,
        font="NumBold",
    )
    for i, domain in enumerate(DOMAINS):
        y = 209 - i * 26
        _text(d, 250, y, f"{i + 1:02d}", size=7.9, color=pal.LIGHT_GOLD, font="NumBold")
        _text(d, 274, y, domain.label, size=8.6, color=pal.WHITE)
        observed = domain.key in values
        _text(
            d,
            466,
            y,
            f"{values[domain.key]}/10" if observed else "—",
            size=9,
            color=pal.LIGHT_TEAL if observed else pal.WHITE,
            font="NumBold",
            align="end",
        )
        if i < 7:
            d.add(
                Line(
                    250, y - 8, 467, y - 8, strokeColor=pal.DARK_EDGE, strokeWidth=0.45
                )
            )
    return d


def _heat_color(v):
    # Separate from a judgement of "good/bad": ordered saturation represents
    # the recorded 0–10 value. Missing has its own unfilled state.
    f = v / 10
    a, b = HexColor("#f1e6ce"), HexColor("#355e58")
    return Color(
        a.red + (b.red - a.red) * f,
        a.green + (b.green - a.green) * f,
        a.blue + (b.blue - a.blue) * f,
    )


def _contrast_ink(color):
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    luminance = (
        0.2126 * lin(color.red) + 0.7152 * lin(color.green) + 0.0722 * lin(color.blue)
    )
    return HexColor("#172522") if luminance > 0.31 else HexColor("#ffffff")


def _checkin_calendar(rows, start, latest, pal):
    """Up to 28 consecutive actual calendar dates ending at latest observation."""
    last = date.fromisoformat(latest)
    begin = max(start, last - timedelta(days=27))
    dates = [begin + timedelta(days=i) for i in range((last - begin).days + 1)]
    known = {(r["day"], r["domain"]): r["value"] for r in rows}
    d = Drawing(WIDTH, 194)
    _panel(d, 0, 0, WIDTH, 194, pal)
    x0 = 144
    step = min(17, (WIDTH - x0 - 12) / max(len(dates), 1))
    for i, day in enumerate(dates):
        if i == 0 or i == len(dates) - 1 or i % 7 == 0:
            # The final date label is right-aligned to avoid clipping the frame.
            align = "end" if i == len(dates) - 1 and i != 0 else "middle"
            x = x0 + (i + 0.5) * step
            # Avoid adjacent labels on very short tails. Every cell still
            # carries its actual value and the caption gives date endpoints.
            if i == len(dates) - 1 and i > 0 and i % 7 in (1, 2):
                continue
            _text(
                d, x, 177, day.strftime("%d.%m"), size=6.8, color=pal.SOFT, align=align
            )
    for j, domain in enumerate(DOMAINS):
        y = 157 - j * 17
        _diamond(d, 11, y + 5, 2, pal.DOMAIN_COLORS[j])
        _text(d, 18, y + 2, domain.label, size=7.5, color=pal.INK)
        for i, day in enumerate(dates):
            x = x0 + i * step
            v = known.get((day.isoformat(), domain.key))
            if v is None:
                d.add(
                    Rect(
                        x,
                        y,
                        step - 1.3,
                        14,
                        rx=1.5,
                        ry=1.5,
                        fillColor=None,
                        strokeColor=pal.LINE,
                        strokeWidth=0.45,
                    )
                )
            else:
                tone = _heat_color(v)
                d.add(
                    Rect(
                        x,
                        y,
                        step - 1.3,
                        14,
                        rx=1.5,
                        ry=1.5,
                        fillColor=tone,
                        strokeColor=pal.LINE,
                        strokeWidth=0.35,
                    )
                )
                _text(
                    d,
                    x + (step - 1.3) / 2,
                    y + 3.9,
                    v,
                    size=6.5,
                    color=_contrast_ink(tone),
                    font="NumBold",
                    align="middle",
                )
    _text(
        d,
        10,
        8,
        begin.strftime("%d.%m.%Y") + " - " + last.strftime("%d.%m.%Y"),
        size=7.2,
        color=pal.SOFT,
    )
    _text(
        d,
        WIDTH - 10,
        8,
        "Пустая ячейка = нет измерения",
        size=7.2,
        color=pal.SOFT,
        align="end",
    )
    return d


def _checkin_trends(rows, start, end, pal):
    """Eight discrete scatter plots; no connecting unmeasured times or averages."""
    d = Drawing(WIDTH, 478)
    gap = 8
    width = (WIDTH - gap) / 2
    height = 112
    span = (end - start).days
    for i, domain in enumerate(DOMAINS):
        x = (i % 2) * (width + gap)
        y = 478 - (i // 2 + 1) * height - (i // 2) * 7
        color = pal.DOMAIN_COLORS[i]
        _panel(d, x, y, width, height, pal, radius=6)
        _diamond(d, x + 12, y + height - 13, 3, color)
        _text(
            d,
            x + 22,
            y + height - 16,
            domain.label,
            size=9,
            color=pal.INK,
            font="NumBold",
        )
        series = sorted(
            (row for row in rows if row["domain"] == domain.key),
            key=lambda row: row["day"],
        )
        if not series:
            _text(d, x + 12, y + height - 31, "Нет данных", size=8, color=pal.SOFT)
        else:
            first, last = series[0], series[-1]
            change = last["value"] - first["value"]
            details = (
                f"{len(series)} отм.  ·  {first['value']} → {last['value']}  ·  Δ {change:+d}"
                if len(series) > 1
                else f"1 отм.  ·  {last['value']}/10"
            )
            _text(d, x + 12, y + height - 31, details, size=8, color=pal.SOFT)
        px0 = x + 27
        px1 = x + width - 11
        py0 = y + 22
        py1 = y + height - 42
        for value in (0, 5, 10):
            yy = py0 + (py1 - py0) * value / 10
            d.add(Line(px0, yy, px1, yy, strokeColor=pal.LINE, strokeWidth=0.48))
            _text(d, px0 - 5, yy - 2.4, value, size=6.8, color=pal.SOFT, align="end")
        for xx in (px0, (px0 + px1) / 2, px1):
            d.add(
                Line(
                    xx,
                    py0,
                    xx,
                    py1,
                    strokeColor=pal.LINE,
                    strokeWidth=0.35,
                    strokeDashArray=[2, 3],
                )
            )
        radius = 1.45 if len(series) > 70 else 2.0
        for row in series:
            sampled = date.fromisoformat(row["day"])
            factor = (sampled - start).days / span if span else 0.5
            xx = px0 + (px1 - px0) * factor
            yy = py0 + (py1 - py0) * row["value"] / 10
            d.add(Circle(xx, yy, radius, fillColor=color, strokeColor=None))
        _text(d, px0, y + 8, start.strftime("%d.%m"), size=7, color=pal.SOFT)
        _text(d, px1, y + 8, end.strftime("%d.%m"), size=7, color=pal.SOFT, align="end")
    return d


def _status_summary(rows, pal):
    counts = {k: sum(r["status"] == k for r in rows) for k in STATUS_NAMES}
    d = Drawing(WIDTH, 104)
    gap = 8
    cell = (WIDTH - 2 * gap) / 3
    for i, (key, name) in enumerate(STATUS_NAMES.items()):
        x = i * (cell + gap)
        _panel(d, x, 26, cell, 78, pal, radius=6)
        _diamond(d, x + 14, 87, 3, pal.STATUS_COLORS[key])
        _text(d, x + 23, 84, name, size=9, color=pal.INK, font="NumBold")
        _text(
            d,
            x + 13,
            44,
            counts[key],
            size=25,
            color=pal.STATUS_COLORS[key],
            font="NumDisplay",
        )
    if rows:
        x = 0
        for key, count in counts.items():
            if count:
                w = WIDTH * count / len(rows)
                d.add(
                    Rect(
                        x, 11, w, 7, fillColor=pal.STATUS_COLORS[key], strokeColor=None
                    )
                )
                x += w
    _text(d, 0, 0, f"Всего записей: {len(rows)}", size=7.5, color=pal.SOFT)
    return d


def _record_header(index, day, label, pal, *, status=None):
    d = Drawing(WIDTH, 40)
    _panel(d, 0, 0, WIDTH, 40, pal, radius=5)
    color = pal.STATUS_COLORS[status] if status else pal.ACCENT
    d.add(Rect(0, 0, 3, 40, fillColor=color, strokeColor=None))
    d.add(Circle(21, 20, 12, fillColor=None, strokeColor=color, strokeWidth=0.8))
    _text(
        d, 21, 17, f"{index:02d}", size=8, color=color, font="NumBold", align="middle"
    )
    _text(d, 43, 24, label, size=9.3, color=pal.INK, font="NumBold")
    _text(d, 43, 10, _date_text(day), size=8, color=pal.SOFT)
    if status:
        _diamond(d, WIDTH - 111, 21, 3, color)
        _text(
            d,
            WIDTH - 12,
            18,
            STATUS_NAMES[status],
            size=9,
            color=color,
            font="NumBold",
            align="end",
        )
    d.__dict__["keepWithNext"] = True
    return d


def _decision_summary(rows, pal):
    d = Drawing(WIDTH, 78)
    _panel(d, 0, 0, WIDTH, 78, pal, dark=True)
    _text(d, 14, 52, "МОИ ВЫВОДЫ", size=8, color=pal.LIGHT_GOLD, font="NumBold")
    _text(d, 13, 17, len(rows), size=28, color=pal.WHITE, font="NumDisplay")
    if rows:
        dates = [date.fromisoformat(r["day"]) for r in rows]
        first, last = min(dates), max(dates)
        total = (last - first).days
        x0, x1 = 145, WIDTH - 24
        d.add(Line(x0, 35, x1, 35, strokeColor=pal.LIGHT_GOLD, strokeWidth=0.75))
        # Multiple entries on one date share a position; count is still exact.
        for day in sorted(set(dates)):
            xx = x0 + (x1 - x0) * ((day - first).days / total if total else 0.5)
            _diamond(d, xx, 35, 2.7, pal.LIGHT_TEAL)
        if total:
            _text(d, x0, 19, first.strftime("%d.%m.%Y"), size=7.5, color=pal.WHITE)
            _text(
                d,
                x1,
                19,
                last.strftime("%d.%m.%Y"),
                size=7.5,
                color=pal.WHITE,
                align="end",
            )
        else:
            _text(
                d,
                (x0 + x1) / 2,
                19,
                first.strftime("%d.%m.%Y"),
                size=7.5,
                color=pal.WHITE,
                align="middle",
            )
        _text(d, x0, 52, "Даты собственных выводов", size=8, color=pal.LIGHT_TEAL)
    return d


def render_book(data, start, end, theme="modern", *, sample=False):
    if theme not in THEMES:
        raise ValueError("unknown book theme")
    pal = THEMES[theme]
    _fonts()
    out = BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        rightMargin=48,
        leftMargin=48,
        topMargin=67,
        bottomMargin=60,
        title="Numerology - личная книга развития",
        author="Numerology",
    )
    body = ParagraphStyle(
        "body",
        fontName="NumBody",
        fontSize=10.4,
        leading=15.3,
        textColor=pal.INK,
        spaceAfter=8,
    )
    title = ParagraphStyle(
        "title",
        fontName=pal.heading_font,
        fontSize=25,
        leading=32,
        textColor=pal.INK,
        spaceAfter=11,
    )
    cover = ParagraphStyle(
        "cover",
        parent=title,
        fontSize=33,
        leading=39,
        alignment=TA_CENTER,
        spaceAfter=8,
    )
    cover_meta = ParagraphStyle(
        "covermeta",
        fontName="NumBody",
        fontSize=9.5,
        leading=14,
        textColor=pal.ACCENT,
        spaceAfter=10,
        alignment=TA_CENTER,
    )
    h2 = ParagraphStyle(
        "h2",
        fontName=pal.heading_font,
        fontSize=17,
        leading=22,
        textColor=pal.ACCENT,
        spaceAfter=7,
        spaceBefore=11,
        keepWithNext=True,
    )
    meta = ParagraphStyle(
        "meta",
        fontName="NumBody",
        fontSize=8.3,
        leading=12,
        textColor=pal.SOFT,
        spaceAfter=7,
    )
    label = ParagraphStyle(
        "label",
        fontName="NumBold",
        fontSize=8.5,
        leading=12,
        textColor=pal.ACCENT,
        spaceBefore=4,
        spaceAfter=4,
        keepWithNext=True,
    )
    chapter_no = ParagraphStyle(
        "chapter",
        fontName="NumBold",
        fontSize=8,
        leading=12,
        textColor=pal.CHAPTER,
        spaceAfter=3,
        keepWithNext=True,
    )
    record = ParagraphStyle(
        "record", parent=body, fontSize=10, leading=14, spaceAfter=4, spaceBefore=4
    )
    cell = ParagraphStyle(
        "cell", fontName="NumBody", fontSize=8.2, leading=11.8, textColor=pal.INK
    )
    cell_head = ParagraphStyle(
        "cellhead", parent=cell, fontName="NumBold", textColor=pal.WHITE
    )

    def p(text, style=body):
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)

    story = []

    def add(text, style=body):
        story.append(p(text, style))

    def chapter(name, numeral, sub=""):
        story.append(PageBreak())
        add(f"{numeral}  /  ЛИЧНАЯ КНИГА РАЗВИТИЯ", chapter_no)
        add(name, title)
        if sub:
            add(sub, meta)

    def table(rows, widths):
        tab = Table(
            [
                [p(value, cell_head if i == 0 else cell) for value in row]
                for i, row in enumerate(rows)
            ],
            colWidths=widths,
            repeatRows=1,
            hAlign="LEFT",
        )
        tab.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), pal.DARK),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.7, pal.GOLD),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [pal.TABLE_ALT, pal.PAPER]),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.35, pal.LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(tab)

    def page(canvas, document):
        w, h = A4
        canvas.saveState()
        canvas.setFillColor(pal.PAPER)
        canvas.rect(0, 0, w, h, fill=1, stroke=0)
        if pal.name == "folio":
            for inset, col in ((19, pal.GOLD), (25, pal.LINE)):
                canvas.setStrokeColor(col)
                canvas.setLineWidth(0.55)
                canvas.rect(
                    inset, inset, w - 2 * inset, h - 2 * inset, stroke=1, fill=0
                )
            for x, y, dx, dy in (
                (25, 25, 1, 1),
                (w - 25, 25, -1, 1),
                (25, h - 25, 1, -1),
                (w - 25, h - 25, -1, -1),
            ):
                canvas.setStrokeColor(pal.GOLD)
                canvas.setLineWidth(0.72)
                canvas.line(x, y + dy * 22, x + dx * 22, y)
                canvas.circle(x + dx * 6, y + dy * 6, 2, stroke=1, fill=0)
                canvas.setStrokeColor(pal.LINE)
                canvas.line(x + dx * 15, y + dy * 7, x + dx * 7, y + dy * 15)
        elif pal.name == "atlas":
            canvas.setStrokeColor(pal.LINE)
            canvas.setLineWidth(0.5)
            canvas.rect(29, 29, w - 58, h - 58, stroke=1, fill=0)
            for x, y, dx, dy in (
                (29, 29, 1, 1),
                (w - 29, 29, -1, 1),
                (29, h - 29, 1, -1),
                (w - 29, h - 29, -1, -1),
            ):
                canvas.setStrokeColor(pal.ACCENT)
                canvas.setLineWidth(0.95)
                canvas.line(x, y, x + dx * 11, y)
                canvas.line(x, y, x, y + dy * 11)
            for y in range(89, int(h) - 76, 28):
                canvas.setStrokeColor(pal.LINE)
                canvas.setLineWidth(0.4)
                canvas.line(29, y, 34, y)
        else:
            canvas.setFillColor(pal.GOLD)
            canvas.rect(22, 60, 2, h - 120, stroke=0, fill=1)
            canvas.setStrokeColor(pal.LINE)
            canvas.setLineWidth(0.4)
            canvas.line(29, 60, 29, h - 60)
            canvas.setStrokeColor(pal.GOLD)
            canvas.setLineWidth(0.6)
            canvas.line(w - 44, h - 27, w - 28, h - 27)
            canvas.line(w - 28, h - 27, w - 28, h - 43)
        canvas.setFont("NumBold", 9)
        canvas.setFillColor(pal.ACCENT)
        canvas.drawString(48, h - 43, "NUMEROLOGY  /  " + pal.label)
        canvas.setFont("NumBody", 7.4)
        canvas.setFillColor(pal.SOFT)
        canvas.drawRightString(
            w - 48, h - 43, "ДЕМО · ВЫМЫШЛЕННЫЕ ДАННЫЕ" if sample else "ЛИЧНОЕ ИЗДАНИЕ"
        )
        canvas.setStrokeColor(pal.LINE)
        canvas.line(48, h - 54, w - 48, h - 54)
        canvas.line(48, 50, w - 48, 50)
        canvas.setFont("NumBody", 7.7)
        canvas.drawString(48, 37, "Личная книга · Самоотчёты, не диагноз и не прогноз")
        canvas.setFont("NumBold", 9)
        canvas.setFillColor(pal.ACCENT)
        canvas.drawRightString(w - 48, 37, f"{document.page:02d}")
        canvas.restoreState()

    story.append(Spacer(1, 16))
    story.append(_cover_art(pal))
    story.append(Spacer(1, 18))
    add("Личная книга\nразвития", cover)
    add("Мой путь · Наблюдения · Собственные решения", cover_meta)
    add(f"Период: {start:%d.%m.%Y} - {end:%d.%m.%Y}", cover_meta)
    add(
        "Эта книга собирает только выбранные сохранённые сведения. Она не оценивает ценность личности, не выводит психологический диагноз и не подменяет решения человека."
    )
    add("Содержание", h2)
    summaries = []
    for i, (key, label_text) in enumerate(SECTIONS.items(), 1):
        if key not in data:
            continue
        if key == "profile":
            history, pref = data[key]
            count = (
                f"Измерений: {len(history)} · предпочтения: {'да' if pref else 'нет'}"
            )
        elif key == "checkins":
            count = f"Отметок: {len(data[key])}"
        elif key == "experiments":
            count = f"Экспериментов: {len(data[key])}"
        elif key == "change_route":
            goals, reviews = data[key]
            count = f"Целей: {len(goals)} · обзоров: {len(reviews)}"
        elif key == "decision_workshop":
            count = f"Итогов: {len(data[key]['rows'])} из {data[key]['total']}"
        elif key == "journal":
            count = f"Дней с записью: {data[key]['total']}"
        else:
            count = f"Выводов: {len(data[key])}"
        summaries.append([f"{i:02d}", label_text, count])
    if summaries:
        table([["Глава", "Содержание", "Записи в периоде"]] + summaries, [55, 245, 186])
    if "profile" in data:
        chapter("Мой психологический профиль", "01")
        history, pref = data["profile"]
        add(
            "IPIP-50: суммы пяти шкал от 10 до 50. Это не проценты, не сравнение с нормой, не IQ. Сравнение только завершённых результатов одного языка и версии."
        )
        last, previous = _compatible_pair(history)
        if last:
            add(
                f"Последняя запись: {_date_text(last['completed'])} · {last['locale'].upper()} · {last['version']}",
                label,
            )
            if previous:
                add(
                    f"Предыдущая сопоставимая: {_date_text(previous['completed'])} · тот же язык и версия. Δ — разность сумм, не оценка улучшения.",
                    meta,
                )
            else:
                add(
                    "Предыдущего сопоставимого измерения в выбранном периоде нет. Показана только последняя запись.",
                    meta,
                )
            story.append(_profile_radar(last, previous, pal))
            add(
                "Э — экстраверсия; Д — доброжелательность; С — добросовестность; У — эмоциональная устойчивость; И — интеллект/воображение. Центр радара = 10, внешний контур = 50.",
                meta,
            )
        add("Интересы и ценности", h2)
        if pref:
            add(
                "Интересы: "
                + (
                    ", ".join(INTERESTS[k] for k in json.loads(pref["interests"]))
                    or "не выбраны"
                )
            )
            add(
                "Ценности: "
                + (
                    ", ".join(VALUES[k] for k in json.loads(pref["values_json"]))
                    or "не выбраны"
                )
            )
            if pref["note"]:
                add("Моя заметка", label)
                add(pref["note"])
        else:
            add("Нет сохранённых предпочтений, обновлённых в этот период.")
        if last:
            if len(history) >= 4:
                chapter("История завершённых измерений", "01 / ИСТОРИЯ")
            else:
                add("История завершённых измерений", h2)
            compatible = [
                r
                for r in history
                if _valid_ipip(r)
                and (r["locale"], r["version"]) == (last["locale"], last["version"])
            ]
            if len(compatible) >= 2:
                add(
                    f"Сопоставимые записи: {len(compatible)} · {last['locale'].upper()} · {last['version']}. Точки — только завершённые измерения; не непрерывная оценка.",
                    meta,
                )
                story.append(_ipip_history_plot(history, last, pal))
                add("Все записи (язык и версия указаны отдельно)", h2)
            table(
                [["Дата · язык · версия", "Э", "Д", "С", "У", "И"]]
                + [
                    [
                        _date_text(r["completed"])
                        + " / "
                        + r["locale"].upper()
                        + "\n"
                        + r["version"],
                        *(r["score"] if _valid_ipip(r) else ["—"] * 5),
                    ]
                    for r in history
                ],
                [201, 57, 57, 57, 57, 57],
            )
            add("Источник: https://ipip.ori.org/New_IPIP-50-item-scale.htm", meta)
        elif not history:
            add("Нет завершённых измерений за выбранный период.")
        else:
            add("Нет корректных завершённых измерений для диаграммы.")
    if "checkins" in data:
        chapter("Восемь сфер моей жизни", "02")
        rows = data["checkins"]
        add(
            "Каждая точка — сохранённая самооценка 0-10. Пропуски не заполняются, динамика не доказывает причину изменения."
        )
        if not rows:
            add("Нет отметок за выбранный период. Невнесённая оценка не равна нулю.")
        else:
            day, values = _wheel_snapshot(rows)
            add(
                f"Колесо одного дня: {_date_text(day)} · измерено {len(values)}/8 сфер",
                label,
            )
            story.append(_domain_wheel(values, pal))
            add(
                "Отметки показаны только за эту календарную дату. — означает отсутствие данных; 0/10 означает сохранённый ноль.",
                meta,
            )
            add("Календарь наблюдений", h2)
            story.append(_checkin_calendar(rows, start, day, pal))
            add(
                "До 28 календарных дней перед последней отметкой; число в ячейке — фактическая самооценка.",
                meta,
            )
            chapter("Динамика восьми сфер", "02 / ДИНАМИКА")
            add(
                f"Период: {start:%d.%m.%Y} - {end:%d.%m.%Y}. Ось каждой диаграммы: от 0 до 10; точки — только сохранённые отметки.",
                meta,
            )
            story.append(_checkin_trends(rows, start, end, pal))
            add(
                "Первая и последняя отметки относятся к каждой сфере отдельно. Δ — их разность, а не показатель успешности или тренд между пропусками.",
                meta,
            )
    if "experiments" in data:
        chapter("Мои эксперименты", "03")
        rows = data["experiments"]
        add(
            "Только мои записи и выбранные статусы. Статусы описывают действия, но не оценивают личность."
        )
        story.append(_status_summary(rows, pal))
        story.append(Spacer(1, 13))
        for i, row in enumerate(rows, 1):
            mark = len(story)
            story.append(
                _record_header(
                    i,
                    row["planned_day"],
                    BY_KEY[row["domain"]].label,
                    pal,
                    status=row["status"],
                )
            )
            add("Шаг: " + row["step"], record)
            if row["observation"]:
                add("Моё наблюдение: " + row["observation"], record)
            else:
                add("Наблюдение не записано.", meta)
            story.append(Spacer(1, 5))
            if row["step"].count("\n") + row["observation"].count("\n") <= 12:
                story[mark:] = [KeepTogether(story[mark:])]
        if not rows:
            add("Нет экспериментов в выбранные даты.")
    if "decisions" in data:
        chapter("К чему я пришёл", "04")
        rows = data["decisions"]
        add(
            "Только написанные мной собственные выводы. Исходные ситуации, заголовки, комментарии консультанта и черновики не включены."
        )
        story.append(_decision_summary(rows, pal))
        story.append(Spacer(1, 10))
        for i, row in enumerate(rows, 1):
            mark = len(story)
            story.append(_record_header(i, row["day"], "Мой вывод", pal))
            add(row["decision"], record)
            story.append(Spacer(1, 8))
            if row["decision"].count("\n") <= 12:
                story[mark:] = [KeepTogether(story[mark:])]
        if not rows:
            add("Нет сохранённых выводов в выбранный период.")
    if "change_route" in data:
        chapter("Мой маршрут изменений", "05")
        goals, reviews = data["change_route"]
        add(
            "Сохранённые цели и личные обзоры, изменённые в выбранный период. Даты относятся к последнему редактированию; это не оценка успеха."
        )
        for i, row in enumerate(goals, 1):
            story.append(
                _record_header(i, row["updated"], BY_KEY[row["domain"]].label, pal)
            )
            add(row["title"], h2)
            add(
                "Состояние: "
                + {
                    "active": "В работе",
                    "paused": "На паузе",
                    "completed": "Завершена",
                }[row["status"]],
                meta,
            )
            if row["due"]:
                add("Ориентир: " + row["due"], meta)
            if row["reason"]:
                add("Почему важно: " + row["reason"], record)
            if row["evidence"]:
                add("Мой признак результата: " + row["evidence"], record)
        if not goals:
            add("В выбранный период цели не обновлялись.")
        if reviews:
            chapter("Мои месячные обзоры", "05 / ОБЗОР")
        for i, row in enumerate(reviews, 1):
            story.append(_record_header(i, row["updated"], row["month"], pal))
            for field, title in (
                ("noticed", "Что заметил"),
                ("learned", "Чему научился"),
                ("next_step", "Что попробую дальше"),
            ):
                if row[field]:
                    add(title, label)
                    add(row[field], record)
        if not reviews:
            add("В выбранный период месячные обзоры не обновлялись.")
    if "journal" in data:
        chapter("Мой дневник наблюдений", "06")
        journal = data["journal"]
        add(f"Дней с записью: {journal['total']}. Только выбранные самим человеком темы и чувства — не диагноз. Тексты записей не включены.")
        for title, key in (("Отмеченные чувства", "moods"), ("Темы записей", "topics")):
            add(title, h2)
            if not journal["total"]:
                add("Нет записей в выбранном периоде.")
                continue
            rows = [(name, count) for name, count in journal[key] if count]
            table([["Категория", "Число записей"]] + [[name, str(count)] for name, count in rows], [330, 156])
            graph = Drawing(WIDTH, 22 * len(rows) + 8)
            for index, (name, count) in enumerate(rows):
                y = 22 * (len(rows) - index - 1) + 8
                graph.add(String(0, y+3, name, fontName="NumBody", fontSize=9, fillColor=pal.INK))
                graph.add(Rect(170, y, 260 * count / journal["total"], 11, fillColor=pal.ACCENT, strokeColor=None))
                graph.add(String(440, y+3, str(count), fontName="NumBody", fontSize=9, fillColor=pal.INK))
            story.append(graph)
    if "decision_workshop" in data:
        chapter("Мои решения и их результаты", "07")
        workshop = data["decision_workshop"]
        add("Только собственные осмысленные итоги за выбранные даты. "
            "Не включены черновики, исходные обстоятельства и невыбранные варианты.")
        table([["Ситуаций в главе", "Осмысленных итогов в главе"],
               [str(workshop["situations"]), str(len(workshop["rows"]))]], [243,243])
        if workshop["total"] > len(workshop["rows"]):
            add(f"Показаны {len(workshop['rows'])} последних итогов из {workshop['total']}. "
                "Выбери более короткий период или выгрузи полный архив личных данных.", meta)
        for i, row in enumerate(workshop["rows"], 1):
            story.append(_record_header(i, row["day"], "Мой выбор", pal))
            for key, title in (("choice","Что выбрал"),("reason","Почему"),("outcome","Что получилось"),
                               ("lesson","Что понял")):
                if row[key]:
                    add(title, label)
                    add(row[key], record)
            story.append(Spacer(1, 8))
        if not workshop["rows"]:
            add("Нет осмысленных итогов в выбранном периоде.")
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return out.getvalue()


def register(app, db):
    @app.route("/cabinet/development-book", methods=["GET", "POST"])
    def development_book():
        if not g.user:
            return redirect(url_for("login"))
        if request.method == "POST":
            if request.form.get("consent") != "1":
                abort(400)
            sections = request.form.getlist("section")
            if (
                not sections
                or len(set(sections)) != len(sections)
                or not set(sections) <= set(SECTIONS)
            ):
                abort(400)
            from numerology_admin import feature_enabled
            if "journal" in sections and not feature_enabled(db, "personality"):
                abort(404)
            if "decision_workshop" in sections and not feature_enabled(db, "reflection"):
                abort(404)
            days = request.form.get("days", type=int)
            month = request.form.get("month", "")
            if not month and days not in {30, 90, 365}:
                abort(400)
            themes = request.form.getlist("theme")
            theme = request.form.get("theme", "modern")
            if len(themes) > 1 or theme not in THEMES:
                abort(400)
            end = today()
            if month:
                from change_route import month_bounds
                try:
                    start, end = month_bounds(month, end)
                except ValueError:
                    abort(400)
            else:
                start = end - timedelta(days=days - 1)
            action = request.form.get("action", "pdf")
            if action not in {"pdf", "email"}:
                abort(400)
            if action == "email":
                from email_delivery import readiness
                ready, address = readiness(db, g.user["id"])
                if not ready or not address or request.form.get("email_consent") != "1":
                    return redirect(url_for("cabinet_email", result="required" if ready else "disabled"), code=303)
            data = selected_data(db(), g.user["id"], sections, start, end)
            pdf = render_book(data, start, end, theme=theme)
            if action == "email":
                from email_delivery import send_report
                result = send_report(db, g.user["id"], "book", pdf)
                return redirect(url_for("cabinet_email", result=result), code=303)
            return Response(
                pdf,
                mimetype="application/pdf",
                headers={
                    "Content-Disposition": "attachment; filename=Numerology-development-book.pdf",
                    "Cache-Control": "no-store",
                },
            )
        month = request.args.get("month", "")
        if month:
            from change_route import month_bounds
            try:
                month_bounds(month, today())
            except ValueError:
                abort(400)
        from numerology_admin import feature_enabled
        sections = {key: label for key, label in SECTIONS.items()
                    if (key != "journal" or feature_enabled(db, "personality"))
                    and (key != "decision_workshop" or feature_enabled(db, "reflection"))}
        return render_template("development_book.html", sections=sections, month=month)
