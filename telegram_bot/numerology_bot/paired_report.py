"""Shared, transient pair calculation and Modern appendix."""

from __future__ import annotations

from io import BytesIO

from numerology_bot.engine import calculate

PAIR_TOPICS = (
    ("family", "Семья и близость"),
    ("friendship", "Дружба"),
    ("work", "Работа и партнёрство"),
    ("conflict", "Возможные разногласия"),
    ("agreement", "Способы договориться"),
)
DIALOGUE = (
    (
        "01",
        "Общение",
        "Расскажите о недавнем недопонимании. Что каждый услышал, а что хотел сказать?",
    ),
    (
        "02",
        "Близость и границы",
        "Назовите по одному способу сблизиться и попросить пространство.",
    ),
    (
        "03",
        "Совместные планы",
        "Выберите общее дело; что значит «готово» и когда сверитесь?",
    ),
)


def _day_portrait(birth, rows):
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
        "matrix": {str(n): str(n) * profile.count(n) for n in range(1, 10)},
    }


def compare_reports(first, second):
    result = {
        "rows": [],
        "shared": [],
        "first_only": [],
        "second_only": [],
        "absent": [],
    }
    for digit in "123456789":
        a = str(first["matrix"].get(digit) or "").count(digit)
        b = str(second["matrix"].get(digit) or "").count(digit)
        if a and b:
            group, state, label = (
                "shared",
                "shared",
                "Есть в обеих" if a != b else "Одинаковая частота",
            )
        elif a:
            group, state, label = "first_only", "first", "Только в первой"
        elif b:
            group, state, label = "second_only", "second", "Только во второй"
        else:
            group, state, label = "absent", "absent", "Нет в обеих"
        result[group].append(digit)
        result["rows"].append(
            {
                "digit": digit,
                "first": a,
                "second": b,
                "state": state,
                "description": label,
            }
        )
    return result


def calculate_comparison(first, second, rows=None, pairs=None, depth=None):
    if rows is None:
        from numerology_bot.knowledge_store import seed_rows

        rows = seed_rows()
    a, b = _day_portrait(first, rows), _day_portrait(second, rows)
    key = "-".join(map(str, sorted((a["number"], b["number"]))))
    return {
        "first": a,
        "second": b,
        "pair_key": key,
        "pair_text": pairs[key] if pairs else None,
        "pair_depth": depth[key] if depth else None,
        "comparison": compare_reports(a, b),
    }


def render_pair_pages(c, result, *, start, total, accent=None):
    """Four graphite/brass pages matching Codex Personae, omitting full dates."""
    from numerology_bot.extended_pdf import (
        COLORS,
        CW,
        DARK,
        LINE,
        SOFT,
        W,
        X,
        _box,
        _header,
        _heading,
        _line,
        _p,
    )

    a, b = result["first"], result["second"]
    accent = accent or COLORS[a["number"] - 1]
    pair = result["pair_text"]
    deep = result.get("pair_depth")
    if pair is None:
        raise ValueError("missing pair chapter")

    def page(offset, title, sub):
        _header(c, start + offset, a["number"], accent, "Пространство двоих", total)
        return _heading(c, title, sub, accent)

    def block(label, body, y, *, size=11.8, leading=17.5):
        y = _p(c, label, X, y, size=13, leading=18, font="NumBold", color=accent) - 5
        return _p(c, body, X, y, size=size, leading=leading) - 13

    def topic(key, label, y):
        y = block(label, pair[key], y)
        if deep:
            y = block(
                "Пример из жизни", deep["examples"][key], y, size=11.1, leading=15.6
            )
        return y

    y = page(
        0,
        "Пространство двоих",
        f"Числа {a['number']} и {b['number']} · единая формула дня рождения",
    )
    cell = (CW - 14) / 2
    for i, (item, label) in enumerate(((a, "Первый портрет"), (b, "Второй портрет"))):
        xx = X + i * (cell + 14)
        tone = COLORS[item["number"] - 1]
        _box(c, xx, y - 192, cell, 192, DARK, LINE, 14)
        _p(
            c,
            f"{label} · {item['formula']}",
            xx + 14,
            y - 12,
            cell - 28,
            font="NumBold",
            color=tone,
            size=10,
            leading=14,
            bottom=y - 192,
        )
        _p(
            c,
            str(item["number"]),
            xx + 14,
            y - 35,
            cell - 28,
            font="NumDisplay",
            color=tone,
            size=35,
            leading=42,
            bottom=y - 192,
        )
        z = (
            _p(
                c,
                item["title"],
                xx + 14,
                y - 80,
                cell - 28,
                font="NumBold",
                size=13,
                leading=17,
                bottom=y - 192,
            )
            - 7
        )
        z = _p(
            c,
            item["theme"],
            xx + 14,
            z,
            cell - 28,
            size=10.5,
            leading=14,
            bottom=y - 192,
        ) - 6
        _p(
            c,
            item["motto"],
            xx + 14,
            z,
            cell - 28,
            size=9.3,
            leading=12.4,
            color=SOFT,
            bottom=y - 185,
        )
    y -= 210
    y = block(
        pair["title"],
        "Две символические темы для добровольного диалога; не измерение совместимости.",
        y,
    )
    y = topic("family", "Семья и близость", y)
    _p(
        c,
        "Полные даты рождения не выводятся в парный раздел. Решения об отношениях опираются на безопасность, уважение, согласие и реальные поступки.",
        X,
        y,
        size=10,
        leading=14.5,
        color=SOFT,
    )
    c.showPage()

    y = page(
        1, "Дружба и сотрудничество", "Как договариваться о помощи, ролях и результатах"
    )
    y = topic("friendship", "Дружба", y)
    _line(c, X, y, W - X, y)
    y -= 17
    topic("work", "Работа и партнёрство", y)
    c.showPage()

    y = page(
        2, "Конфликт и диалог", "Взаимное понимание вместо определения правого числа"
    )
    y = topic("conflict", "Возможные разногласия", y)
    _line(c, X, y, W - X, y)
    y -= 17
    topic("agreement", "Способы договориться", y)
    c.showPage()

    y = page(3, "Две матрицы", "Измеряется только буквальное количество цифр")
    for i, (item, label) in enumerate(((a, "Первая матрица"), (b, "Вторая матрица"))):
        xx = X + i * (cell + 14)
        _p(c, label, xx, y, cell, font="NumBold", size=12, leading=16, color=accent)
        _p(
            c,
            "Рабочие числа: " + " · ".join(map(str, item["working_numbers"])),
            xx,
            y - 20,
            cell,
            size=9,
            leading=12,
            color=SOFT,
        )
        for j, d in enumerate("147258369"):
            x = xx + (j % 3) * (cell / 3)
            yy = y - 42 - (j // 3) * 42
            value = item["matrix"].get(d, "").count(d)
            _box(c, x, yy - 40, cell / 3 - 5, 36, "#202d36", LINE, 5)
            _p(
                c,
                f"{d}  ×{value}",
                x + 7,
                yy - 9,
                cell / 3 - 15,
                size=10,
                leading=13,
                font="NumBold",
                bottom=yy - 40,
            )
    y -= 192
    comparison = result["comparison"]
    for label, key in (
        ("В обеих", "shared"),
        ("Только в первой", "first_only"),
        ("Только во второй", "second_only"),
        ("Нет в обеих", "absent"),
    ):
        y = _p(
            c,
            f"{label}: {' · '.join(comparison[key]) or '—'}",
            X,
            y,
            size=9.5,
            leading=13,
            color=SOFT,
        ) - 3
    y -= 13
    y = (
        _p(
            c,
            "Темы для совместного разговора",
            X,
            y,
            font="NumBold",
            size=13,
            leading=18,
            color=accent,
        )
        - 10
    )
    questions = deep["questions"] if deep else [q for _, _, q in DIALOGUE]
    for i, q in enumerate(questions, 1):
        y = _p(c, f"{i:02d}  {q}", X, y, size=11.5, leading=17) - 10
    _p(
        c,
        "Цифровые совпадения не оценивают качество отношений. Свобода выбора, реальные события и уважение к границам важнее символической трактовки.",
        X,
        y,
        size=10,
        leading=15,
        color=SOFT,
    )
    c.showPage()


def render_pair_pdf(result):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas

    from numerology_bot.extended_pdf import _fonts

    _fonts()
    stream = BytesIO()
    c = Canvas(stream, pagesize=A4, pageCompression=1)
    c.setTitle("Numerology · Пространство двоих")
    c.setAuthor("Yevhenii Bondariev · OmniFactory")
    render_pair_pages(c, result, start=1, total=4)
    c.save()
    return stream.getvalue()
