"""Multi-page GENESIS portrait, built locally from the same content as Telegram."""
from functools import lru_cache
from io import BytesIO
from math import cos, radians, sin
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from numerology_bot import cta, cycle
from numerology_bot.editorial import Editorial
from numerology_bot.engine import Profile
from numerology_bot.explorer import portal_link
from numerology_bot.first_step import SOURCE_URL, FirstStep
from numerology_bot.first_step import WORDS as STEP_WORDS
from numerology_bot.i18n import ui
from numerology_bot.magazine import COPY as JOURNAL
from numerology_bot.observations import LABELS
from numerology_bot.report import report_content

W, H = A4
X = 48
CW = W - 2 * X
CHARCOAL = HexColor("#101B18")
PAPER = HexColor("#25211F")
TILE = HexColor("#38312B")
LIGHT = HexColor("#FFF6E5")
INK = HexColor("#F3E8D7")
SOFT = HexColor("#C9BDAC")
EMERALD = HexColor("#A0CFB1")
BUTTON = HexColor("#246448")
MINT = HexColor("#C1E7D2")
COPPER = HexColor("#D7A579")
FADE = HexColor("#66564A")

COPY = {
    "ru": ("Что проверить на опыте", "Где стоит сделать паузу", "Один шаг на сегодня",
           "Как понять, что помогло", "Запиши, что попробовал и что изменилось. Что повторишь завтра?",
           "Как получен архетип", "Берём только день рождения. Если в нём две цифры, складываем их до одной цифры.",
           "Пять вопросов к себе", "Дополнительные вопросы", "Расчёт и самонаблюдение"),
    "uk": ("Що перевірити на практиці", "Де варто зробити паузу", "Один крок на сьогодні",
           "Як зрозуміти, що допомогло", "Запиши, що спробував і що змінилося. Що повториш завтра?",
           "Як отримано архетип", "Беремо лише день народження. Якщо в ньому дві цифри, додаємо їх, доки не залишиться одна.",
           "П’ять запитань до себе", "Додаткові запитання", "Розрахунок і самоспостереження"),
    "en": ("What to test in practice", "Where to slow down", "One step today",
           "How to tell what helped", "Write down what you tried and what changed. What would you repeat tomorrow?",
           "How the archetype is calculated", "Use only the day of the month. Add its digits until one digit remains.",
           "Five questions for yourself", "More questions", "Calculation and self-observation"),
}


@lru_cache(maxsize=1)
def _fonts():
    root = Path("/usr/share/fonts/truetype/dejavu")
    for alias, filename in (("Body", "DejaVuSans.ttf"), ("Bold", "DejaVuSans-Bold.ttf"),
                            ("Display", "DejaVuSerif.ttf")):
        pdfmetrics.registerFont(TTFont(alias, str(root / filename)))


def _text(c, value, top, *, x=X, width=CW, size=12, leading=17, font="Body", color=INK):
    style = ParagraphStyle("portrait", fontName=font, textColor=color, fontSize=size, leading=leading)
    p = Paragraph(escape(str(value)), style)
    # Dress the existing Cyrillic serif a little narrower in display roles.
    # The canvas transform preserves selectable text and keeps the same safe wrap.
    display_scale = .95 if font == "Display" and size >= 21 else 1
    _, height = p.wrap(width, H)
    if display_scale < 1:
        c.saveState()
        c.translate(x, top - height)
        c.scale(display_scale, 1)
        p.drawOn(c, 0, 0)
        c.restoreState()
    else:
        p.drawOn(c, x, top - height)
    return top - height


def _rule(c, y, color=FADE, x=X, width=CW):
    c.setStrokeColor(color)
    c.setLineWidth(.65)
    c.line(x, y, x + width, y)


def _rect(c, x, y, width, height, color, radius=0, *, border=None):
    c.setFillColor(color)
    if border:
        c.setStrokeColor(border)
        c.setLineWidth(.75)
    c.roundRect(x, y, width, height, radius, fill=1, stroke=bool(border))


def _chromosome(c, x, y, width, height, *, face=MINT):
    """Two chromatid ribbons and muted copper joining lines; no bitmap or emoji."""
    c.saveState()
    for direction in (-1, 1):
        path = c.beginPath()
        for i in range(41):
            t = i / 40
            px = x + direction * width * sin((t - .5) * 3)
            py = y + t * height
            if i == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)
        c.setStrokeColor(face)
        c.setLineWidth(min(width / 5, 5))
        c.drawPath(path)
    c.setStrokeColor(COPPER)
    c.setLineWidth(.85)
    for i in (1, 2, 3, 6, 7, 8):
        t = i / 9
        offset = width * abs(sin((t - .5) * 3))
        py = y + t * height
        c.line(x - offset, py, x + offset, py)
    c.restoreState()


def _page(c, lang, number, total, *, notice=None):
    c.setFillColor(PAPER)
    c.rect(0, 0, W, H, fill=1, stroke=0)
    _chromosome(c, X + 7, H - 61, 5, 21, face=EMERALD)
    _text(c, "G E N E S I S", H - 39, x=X + 26, size=11, leading=16, font="Bold", color=EMERALD)
    _text(c, "O M N I F A C T O R Y", H - 39, x=W - X - 122, width=122, size=8, leading=14, color=SOFT)
    _rule(c, H - 76)
    _rule(c, 54)
    _text(c, notice or ui(lang, "notice"), 44, width=CW - 65, size=8, leading=11, color=SOFT)
    _text(c, f"{number:02d} / {total:02d}", 44, width=59, x=W - X - 51, size=8, leading=11, color=EMERALD, font="Bold")


def _label(c, value, top, *, x=X, width=CW, color=EMERALD):
    return _text(c, value.upper(), top, x=x, width=width, size=9, leading=14, font="Bold", color=color)


def _formula(profile):
    value = profile.birth.day
    steps = [str(value)]
    while value >= 10:
        digits = list(map(int, str(value)))
        value = sum(digits)
        steps.append(" + ".join(map(str, digits)) + f" = {value}")
    return " → ".join(steps)


def _cycle_page(c, profile, lang, report_year):
    year, sums = cycle.personal_year(profile.birth, report_year)
    active = sums[-1]
    tag, title, prompt, convention, notice, names, questions = cycle.COPY[lang]
    _label(c, f"{tag}  /  {year}", 737)
    _text(c, title, 700, size=30, leading=37, font="Display")

    cx, cy = W / 2, 522
    outer, inner = 119, 81
    for phase, mid in enumerate(cycle.wheel_centres(), start=1):
        start, end = mid - 18, mid + 18
        path = c.beginPath()
        path.arc(cx-outer, cy-outer, cx+outer, cy+outer, startAng=start, extent=36)
        path.arcTo(cx-inner, cy-inner, cx+inner, cy+inner, startAng=end, extent=-36)
        path.close()
        c.setFillColor(BUTTON if phase == active else TILE)
        c.setStrokeColor(MINT if phase == active else FADE)
        c.setLineWidth(1.25 if phase == active else .75)
        c.drawPath(path, fill=1, stroke=1)
        c.setFont("Bold", 19 if phase == active else 15)
        c.setFillColor(LIGHT if phase == active else SOFT)
        c.drawCentredString(cx + 100*cos(radians(mid)), cy + 100*sin(radians(mid)) - 5, str(phase))

    c.setFont("Display", 47)
    c.setFillColor(COPPER)
    c.drawCentredString(cx, cy-10, str(active))
    c.setFont("Bold", 10)
    c.setFillColor(MINT)
    c.drawCentredString(cx, cy-33, str(year))

    tile_w = (CW - 20) / 3
    for index, name in enumerate(names):
        xx, yy = X + (tile_w+10)*(index % 3), 363 - 34*(index // 3)
        chosen = index + 1 == active
        _rect(c, xx, yy, tile_w, 29, BUTTON if chosen else TILE, 4, border=MINT if chosen else FADE)
        _text(c, f"{index + 1:02d}  {name}", yy+21, x=xx+8, width=tile_w-15, size=10, leading=14,
              font="Bold" if chosen else "Body", color=LIGHT if chosen else SOFT)

    _label(c, prompt, 260)
    y = _text(c, questions[active-1], 240, size=17, leading=24, font="Display")
    _rule(c, y-16)
    equation = f"{profile.birth.day} + {profile.birth.month} + {year} = " + " → ".join(map(str, sums))
    y = _text(c, equation, y-30, size=14, leading=19, font="Bold", color=EMERALD)
    y = _text(c, convention, y-8, size=10, leading=16, color=SOFT)
    _text(c, notice, y-8, size=10, leading=15, color=MINT)


def _first_step_page(c, lang: str, first_step: FirstStep):
    words = STEP_WORDS[lang]
    _label(c, "GENESIS  /  PRACTICE", 740, color=EMERALD)
    y = _text(c, words.title, 709, size=34, leading=42, font="Display", color=LIGHT)
    _text(c, words.subtitle, y-8, size=12, color=MINT)
    lane = X + 22
    c.setStrokeColor(EMERALD)
    c.setLineWidth(1)
    c.line(lane, 369, lane, 601)
    for idx, (heading, value) in enumerate(first_step.cards(lang), 1):
        y = 601 - (idx - 1) * 77
        _rect(c, X + 48, y - 38, CW - 48, 68, CHARCOAL, 8, border=FADE)
        c.setFillColor(EMERALD if idx == 3 else TILE)
        c.setStrokeColor(EMERALD)
        c.circle(lane, y, 12, stroke=1, fill=1)
        c.setFillColor(CHARCOAL if idx == 3 else MINT)
        c.setFont("Bold", 8)
        c.drawCentredString(lane, y-3, f"{idx:02d}")
        _label(c, heading, y+20, x=X+61, width=CW-75, color=EMERALD if idx == 3 else MINT)
        _text(c, value, y+2, x=X+61, width=CW-75, size=12, leading=16)
    _rect(c, X, 183, CW, 117, TILE, 10, border=FADE)
    _label(c, words.week_title, 280, x=X+16, width=CW-32, color=COPPER)
    _text(c, words.week_prompt, 256, x=X+16, width=CW-32, size=12, leading=17)
    _rule(c, 215, x=X+16, width=CW-32)
    _rule(c, 197, x=X+16, width=CW-32)
    _text(c, words.source, 151, size=10, leading=14, color=MINT)
    c.linkURL(SOURCE_URL, (X, 123, X + CW, 155), relative=0, thickness=0)


def render_pdf(profile: Profile, lang: str, observations: tuple[int, ...] = (), *,
               sample: bool = False, portal_url: str | None = None, editorial: Editorial | None = None,
               report_year: int | None = None, first_step: FirstStep | None = None) -> bytes:
    _fonts()
    doc = report_content(profile, lang, editorial=editorial)
    words = COPY[lang]
    url = portal_link(portal_url or "")
    out = BytesIO()
    c = Canvas(out, pagesize=A4, pageCompression=1)
    c.setTitle(ui(lang, "portrait") + " · GENESIS")
    c.setAuthor("OmniFactory")
    c.setSubject("GENESIS · Numerology reflection")
    has_editorial = bool(doc["describing"])
    first_step = None if sample else first_step
    total = (5 if has_editorial else 4) + (1 if first_step else 0)
    content_total = total - (1 if first_step else 0)
    _page(c, lang, 1, total)
    _rect(c, X, 462, CW, 291, CHARCOAL, 16, border=FADE)
    _label(c, f"{ui(lang, 'signature')}  /  {profile.birth:%d.%m.%Y}", 724, x=X+24, width=315, color=MINT)
    _text(c, ui(lang, "portrait"), 683, x=X+22, width=302, size=36, leading=42, font="Display", color=LIGHT)
    _text(c, doc["title"], 582, x=X+24, width=298, size=21, leading=26, font="Display", color=LIGHT)
    _rule(c, 524, COPPER, X+24, 269)
    _label(c, ui(lang, "example") if sample else "GENESIS  /  EDITION 01", 511, x=X+24, width=280, color=MINT)
    _chromosome(c, 459, 588, 45, 117)
    c.setFont("Display", 51)
    c.setFillColor(COPPER)
    c.drawCentredString(459, 517, str(profile.archetype))
    if has_editorial:
        y = _label(c, words[0], 433)
        y = _text(c, doc["strength"], y-3, size=16, leading=22, font="Display")
        y = _label(c, words[3], y-26)
    else:
        y = _label(c, words[0], 433)
        y = _text(c, doc["strength"], y-3, size=16, leading=22, font="Display")
        y = _label(c, words[1], y-18)
        y = _text(c, doc["risk"], y-3, size=16, leading=22, font="Display")
        y -= 20
        _rule(c, y)
        y = _label(c, words[2], y-14)
        y = _text(c, doc["step"], y-4, size=15, leading=21, font="Display")
        y = _label(c, words[3], y-16)
    y = _text(c, words[4], y-3, size=11, leading=16, color=SOFT)
    y = _label(c, words[5], y-17)
    y = _text(c, _formula(profile), y-3, size=13, leading=18, color=EMERALD, font="Bold")
    _text(c, words[6], y-2, size=10, leading=14, color=SOFT)
    c.showPage()

    if has_editorial:
        _page(c, lang, 2, total)
        title = {"ru": "Портрет в деталях", "uk": "Портрет у деталях", "en": "Portrait in detail"}[lang]
        _label(c, f"{ui(lang, 'archetype')} {profile.archetype}", 734)
        y = _text(c, title, 696, size=29, leading=37, font="Display")
        y = _text(c, doc["title"], y-11, size=17, leading=23, font="Display", color=EMERALD)
        y = _text(c, doc["describing"], y-19, size=14, leading=20, color=LIGHT)
        for heading, key in ((words[0], "strength"), (words[1], "risk"), (words[2], "step")):
            _rule(c, y-16)
            y = _label(c, heading, y-29)
            y = _text(c, doc[key], y-4, size=13, leading=19)
        c.showPage()

    _page(c, lang, content_total - 2, total)
    y = _text(c, words[7], 741, size=29, leading=38, font="Display") - 22
    for i,(key, prompt) in enumerate(doc["sections"], 1):
        _label(c, f"{i:02d}", y, width=37, color=EMERALD)
        x = X + 42
        y = _text(c, ui(lang, key), y, x=x, width=CW-42, size=16, leading=21, font="Display")
        y = _text(c, prompt, y-4, x=x, width=CW-42, size=12, leading=17, color=SOFT)
        _rule(c, y-8, x=x, width=CW-42)
        y -= 24
    y = _label(c, words[8], y-3)
    for prompt in doc["growth"]:
        y = _text(c, prompt, y-4, size=11, leading=15, color=SOFT)
    c.showPage()

    _page(c, lang, content_total - 1, total)
    _cycle_page(c, profile, lang, report_year)
    c.showPage()

    if first_step is not None:
        _page(c, lang, total - 1, total, notice=JOURNAL[lang].not_assessment)
        _first_step_page(c, lang, first_step)
        c.showPage()

    _page(c, lang, total, total)
    y = _text(c, words[9], 741, size=27, leading=35, font="Display") - 22
    _label(c, ui(lang, "square"), y, x=X, width=198)
    for i, group in enumerate(((1, 4, 7), (2, 5, 8), (3, 6, 9))):
        for j,n in enumerate(group):
            xx, yy = X + j * 61, y - 65 - i * 46
            _rect(c, xx, yy, 55, 40, TILE, 5, border=FADE)
            _text(c, f"{n:02d}", yy+36, x=xx+6, width=45, size=8, leading=11, color=SOFT)
            _text(c, str(n)*profile.count(n) or "—", yy+21, x=xx+6, width=45, size=10, leading=13,
                  color=EMERALD, font="Bold")
    _label(c, ui(lang, "numbers"), y-181, x=X, width=198)
    _text(c, " / ".join(map(str, profile.working_numbers)), y-200, x=X, width=198, size=16, leading=22,
          color=EMERALD, font="Display")

    labels = LABELS[lang]
    ox, ow = X + 222, CW - 222
    o = _label(c, labels["title"], y, x=ox, width=ow)
    if len(observations) == 3:
        o = _text(c, labels["pdf"], o-6, x=ox, width=ow, size=10, leading=15, color=SOFT)
        for name,value in zip(labels["short"], observations, strict=True):
            o = _text(c, f"{name}  ·  {value} / 5", o-7, x=ox, width=ow, font="Bold", size=11, leading=15)
        _text(c, labels["done"], o-9, x=ox, width=ow, size=9, leading=13, color=SOFT)
    else:
        _text(c, labels["none"], o-7, x=ox, width=ow, size=11, leading=16, color=SOFT)
    _rect(c, X, 104, CW, 290, CHARCOAL, 16, border=FADE)
    _chromosome(c, W-X-57, 293, 23, 70)
    _label(c, "GENESIS  /  NEXT", 363, x=X+23, width=350, color=MINT)
    y = _text(c, cta.TITLE[lang], 331, x=X+23, width=CW-110, size=27, leading=35,
              font="Display", color=LIGHT)
    y = _text(c, cta.INVITE[lang] if url else cta.OFFLINE[lang], y-12, x=X+23, width=CW-53,
              size=13, leading=19, color=LIGHT)
    if url:
        _rect(c, X+23, 165, CW-46, 43, BUTTON, 6)
        _chromosome(c, X+39, 176, 5, 18)
        _text(c, cta.BUTTON[lang], 195, x=X+57, width=CW-95, size=13, leading=17, font="Bold", color=LIGHT)
        c.linkURL(url, (X+23, 165, W-X-23, 208), relative=0, thickness=0)
    _text(c, cta.SEPARATE[lang], 145, x=X+23, width=CW-46, size=10, leading=15, color=MINT)
    c.showPage()
    c.save()
    return out.getvalue()
