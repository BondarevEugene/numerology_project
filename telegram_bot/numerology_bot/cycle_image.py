"""Small equivalent to the PDF wheel for Telegram clients (no external generation)."""
from functools import lru_cache
from io import BytesIO
from math import cos, radians, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from numerology_bot.cycle import COPY, wheel_centres

FONT = Path("/usr/share/fonts/truetype/dejavu")


@lru_cache(maxsize=32)
def preview(lang: str, year: int, phase: int) -> bytes:
    art = Image.new("RGB", (720, 720), "#25211f")
    draw = ImageDraw.Draw(art)

    def text(pos, label, size, *, color="#fff6e5", font="DejaVuSans", anchor="mm"):
        face = ImageFont.truetype(str(FONT / (font + ".ttf")), size)
        draw.text(pos, label, font=face, fill=color, anchor=anchor)

    text((46, 50), "G E N E S I S", 22, color="#c1e7d2", font="DejaVuSans-Bold", anchor="lm")
    draw.line((46, 80, 674, 80), fill="#66564a", width=2)
    text((46, 121), COPY[lang][1], 38, font="DejaVuSerif", anchor="lm")

    cx, cy, outer, inner = 360, 387, 220, 150
    ring = (cx-outer, cy-outer, cx+outer, cy+outer)
    for index, centre in enumerate(wheel_centres(), 1):
        active = index == phase
        draw.pieslice(ring, -centre-18, -centre+18, fill="#246448" if active else "#38312b",
                      outline="#c1e7d2" if active else "#66564a", width=3)
    draw.ellipse((cx-inner, cy-inner, cx+inner, cy+inner), fill="#25211f")
    for index, centre in enumerate(wheel_centres(), 1):
        x = cx + 186 * cos(radians(centre))
        y = cy - 186 * sin(radians(centre))
        text((x, y), str(index), 43 if index == phase else 35, color="#fff6e5" if index == phase else "#c9bdac",
             font="DejaVuSans-Bold")
    text((cx, cy-25), str(phase), 92, color="#d7a579", font="DejaVuSerif")
    text((cx, cy+48), str(year), 28, color="#c1e7d2", font="DejaVuSans-Bold")
    text((cx, 653), COPY[lang][5][phase-1], 29, color="#c1e7d2", font="DejaVuSans-Bold")
    out = BytesIO()
    art.save(out, format="PNG", optimize=True)
    return out.getvalue()
