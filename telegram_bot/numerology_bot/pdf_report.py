"""Two-page editorial PDF, rendered locally with embedded Cyrillic fonts."""
from functools import lru_cache
from io import BytesIO
from math import cos, pi, sin
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from numerology_bot.engine import Profile
from numerology_bot.i18n import ui
from numerology_bot.observations import LABELS
from numerology_bot.report import report_content

W, H = A4
INK = HexColor("#192B2B")
SOFT = HexColor("#496361")
PAPER = HexColor("#F4F1E8")
WHITE = HexColor("#FBF8EF")
GREEN = HexColor("#184C44")
MINT = HexColor("#BCE4CF")
BRASS = HexColor("#DAA776")
LINE = HexColor("#CCCDBB")


@lru_cache(maxsize=1)
def _fonts():
    root = Path("/usr/share/fonts/truetype/dejavu")
    for alias, name in (("Body", "DejaVuSans.ttf"), ("Bold", "DejaVuSans-Bold.ttf"),
                        ("Display", "DejaVuSerif.ttf")):
        pdfmetrics.registerFont(TTFont(alias, str(root / name)))


def _line(c, content, x, y, *, color=INK, size=10, font="Body"):
    c.setFillColor(color)
    c.setFont(font, size)
    c.drawString(x, y, content)


def _paragraph(c, content, x, top, width, *, size=11, leading=16, font="Body", color=INK, meter=None):
    style = ParagraphStyle("portrait", fontName=font, textColor=color, fontSize=size, leading=leading,
                           alignment=meter or 0, spaceBefore=0, spaceAfter=0)
    p = Paragraph(escape(str(content)), style)
    _, height = p.wrap(width, 500)
    p.drawOn(c, x, top - height)
    return top - height


def _panel(c, x, y, w, h, fill=WHITE):
    c.setFillColor(fill)
    c.roundRect(x, y, w, h, 13, fill=1, stroke=0)


def _page(c, lang, number):
    c.setFillColor(PAPER)
    c.rect(0, 0, W, H, fill=1, stroke=0)
    _line(c, "O M N I F A C T O R Y", 40, 799, color=GREEN, size=9, font="Bold")
    _line(c, "N U M E R O L O G Y   /   G E N E S I S", 318, 799, color=SOFT, size=8)
    c.setStrokeColor(LINE)
    c.line(40, 782, W - 40, 782)
    c.line(40, 54, W - 40, 54)
    _paragraph(c, ui(lang, "notice"), 40, 44, 462, size=8, leading=11, color=SOFT)
    _line(c, f"0{number} / 02", W - 98, 36, color=GREEN, size=8, font="Bold")


def _seal(c, x, y, number):
    c.setStrokeColor(BRASS)
    for radius in (24, 39, 57, 73, 83):
        c.setLineWidth(.55)
        c.circle(x, y, radius)
    for index in range(24):
        a = index * pi / 12
        r1 = 70 if index % 3 == 0 else 77
        c.line(x + r1 * cos(a), y + r1 * sin(a), x + 87 * cos(a), y + 87 * sin(a))
    for a in (0, pi / 2, pi, 3 * pi / 2):
        c.setFillColor(BRASS)
        c.circle(x + 91 * cos(a), y + 91 * sin(a), 2.2, fill=1, stroke=0)
    c.setFillColor(MINT)
    c.setFont("Display", 47)
    c.drawCentredString(x, y - 16, str(number))


def _chromosome(c, x, y):
    """Small vector mark rather than an unsupported color emoji in an embedded font."""
    c.saveState()
    c.setStrokeColor(MINT)
    c.setLineWidth(1.25)
    for shift in (0, 2.4):
        pair = c.beginPath()
        pair.moveTo(x + shift, y + 13)
        pair.curveTo(x + shift + 1, y + 7, x + shift + 9, y + 6, x + shift + 10, y)
        pair.moveTo(x + shift + 10, y + 13)
        pair.curveTo(x + shift + 9, y + 7, x + shift + 1, y + 6, x + shift, y)
        c.drawPath(pair)
    c.restoreState()


def render_pdf(profile: Profile, lang: str, observations: tuple[int, ...] = (), *, sample: bool = False) -> bytes:
    _fonts()
    doc = report_content(profile, lang)
    out = BytesIO()
    c = Canvas(out, pagesize=A4, pageCompression=1)
    c.setTitle(ui(lang, "portrait") + " · GENESIS")
    c.setAuthor("OmniFactory")
    c.setSubject("Genesis")
    _page(c, lang, 1)
    _panel(c, 40, 470, W - 80, 290, GREEN)
    _line(c, f"{ui(lang, 'signature').upper()}   /   {profile.birth:%d.%m.%Y}", 64, 728, color=MINT,
          size=10, font="Bold")
    _paragraph(c, ui(lang, "portrait"), 62, 708, 285, size=35, leading=41, color=WHITE, font="Display")
    _line(c, f"{ui(lang, 'archetype').upper()}  {profile.archetype:02d}", 64, 598, color=BRASS,
          size=10, font="Bold")
    _paragraph(c, doc["title"], 62, 576, 289, size=22, leading=28, color=WHITE, font="Display")
    _seal(c, W - 146, 608, profile.archetype)
    c.setStrokeColor(BRASS)
    c.line(64, 509, 320, 509)
    caption = ui(lang, "example").upper() if sample else "GENESIS  /  01"
    _chromosome(c, 64, 486)
    _line(c, caption, 84, 490, color=MINT, size=8, font="Bold")

    card_width = (W - 96) / 2
    for index, key in enumerate(("strength", "risk")):
        x = 40 + index * (card_width + 16)
        _panel(c, x, 346, card_width, 104)
        _line(c, ui(lang, key).upper(), x + 17, 426, color=GREEN, size=9, font="Bold")
        _paragraph(c, doc[key], x + 17, 404, card_width - 34, size=16, leading=21, font="Display")

    _panel(c, 40, 235, W - 80, 91, HexColor("#E3EEE6"))
    _line(c, ui(lang, "temperament").upper(), 58, 302, color=GREEN, size=9, font="Bold")
    _line(c, doc["temperament"], 58, 277, size=15, font="Display")
    _paragraph(c, doc["sections"][0][1], 58, 262, W - 117, size=9, leading=13, color=SOFT)
    _line(c, ui(lang, "practice").upper(), 42, 198, color=GREEN, size=9, font="Bold")
    _paragraph(c, doc["step"], 42, 180, W - 84, size=18, leading=23, font="Display")
    c.showPage()

    _page(c, lang, 2)
    _line(c, ui(lang, "reflection"), 40, 739, size=24, font="Display")
    _line(c, f"{ui(lang, 'archetype')} {profile.archetype:02d} · {doc['title']}", 42, 709, size=10, color=SOFT)
    left, right = 40, 341
    _panel(c, left, 375, 285, 313)
    top = 663
    for key, text in doc["sections"][1:]:
        _line(c, ui(lang, key).upper(), left + 16, top, color=GREEN, size=9, font="Bold")
        bottom = _paragraph(c, text, left + 16, top - 15, 249, size=11, leading=15)
        top = min(top - 64, bottom - 19)

    _panel(c, right, 375, W - right - 40, 313, HexColor("#E3EEE6"))
    _paragraph(c, ui(lang, "square"), right + 15, 670, W - right - 68, size=16, leading=20, font="Display")
    for i, group in enumerate(((1, 4, 7), (2, 5, 8), (3, 6, 9))):
        for j, n in enumerate(group):
            x, y = right + 15 + j * 62, 582 - 55 * i
            _panel(c, x, y, 55, 46)
            _line(c, f"{n:02d}", x + 6, y + 32, size=8, color=SOFT)
            count = profile.count(n)
            _paragraph(c, str(n) * count or "-", x + 2, y + 27, 51, size=10,
                       leading=11, font="Bold", color=GREEN, meter=TA_CENTER)
    _line(c, ui(lang, "numbers"), right + 16, 430, size=8, color=SOFT)
    _line(c, " / ".join(str(n) for n in profile.working_numbers), right + 16, 409, size=13, font="Display")

    _panel(c, 40, 216, W - 80, 138)
    _line(c, ui(lang, "risk").upper(), 57, 328, size=9, font="Bold", color=GREEN)
    y = 310
    for thought in doc["growth"]:
        y = _paragraph(c, thought, 57, y, W - 114, size=10, leading=14, color=SOFT) - 5

    labels = LABELS[lang]
    _panel(c, 40, 77, W - 80, 120, GREEN)
    _line(c, labels["title"].upper(), 56, 175, color=MINT, size=9, font="Bold")
    if len(observations) == 3:
        _line(c, labels["pdf"], 56, 157, color=WHITE, size=9)
        for i, (name, value) in enumerate(zip(labels["short"], observations, strict=True)):
            x = 57 + 164 * i
            _paragraph(c, name, x, 140, 145, color=WHITE, size=9, leading=12)
            _line(c, f"{value} / 5", x, 110, color=MINT, font="Display", size=17)
        _paragraph(c, labels["done"], 57, 97, W - 114, size=7, color=WHITE, leading=9)
    else:
        _paragraph(c, labels["none"], 57, 153, W - 115, size=11, leading=16, color=WHITE)
    c.showPage()
    c.save()
    return out.getvalue()
