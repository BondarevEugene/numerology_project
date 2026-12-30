"""Privacy-preserving annual card shared by the portal and Telegram.

Only the year and symbolic phase reach the image renderer. No identities,
birth years, dates or external AI calls are required.
"""
from datetime import UTC, date, datetime
from functools import lru_cache
from io import BytesIO
from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from numerology_bot.cycle import COPY, _single_digit_steps, personal_year

PUBLIC_ORIGIN = "https://numerologyportal-production.up.railway.app"
FONT = Path("/usr/share/fonts/truetype/dejavu")
LABEL = {"ru": "Мой год", "uk": "Мій рік", "en": "My year"}
MONTHS = {
    "ru": ("ЯНВ", "ФЕВ", "МАР", "АПР", "МАЙ", "ИЮН", "ИЮЛ", "АВГ", "СЕН", "ОКТ", "НОЯ", "ДЕК"),
    "uk": ("СІЧ", "ЛЮТ", "БЕР", "КВІ", "ТРА", "ЧЕР", "ЛИП", "СЕР", "ВЕР", "ЖОВ", "ЛИС", "ГРУ"),
    "en": ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"),
}
CARD_COPY = {
    "ru": ("МОЙ", "ЛИЧНОЕ ЧИСЛО ГОДА", "12 МЕСЯЦЕВ", "Вопрос к себе", "Символический образ, не прогноз.", "Рассчитай свой год"),
    "uk": ("МІЙ", "ОСОБИСТЕ ЧИСЛО РОКУ", "12 МІСЯЦІВ", "Запитання до себе", "Символічний образ, не прогноз.", "Розрахуй свій рік"),
    "en": ("MY", "PERSONAL YEAR NUMBER", "12 MONTHS", "A question for yourself", "A symbolic reflection, not a prediction.", "Calculate your year"),
}


def campaign_year(today: date | None = None) -> int:
    return max(2027, (today or datetime.now(UTC).date()).year)


def available_years(today: date | None = None) -> tuple[int, ...]:
    current = (today or datetime.now(UTC).date()).year
    return tuple(range(current, current + 3))


def phase_for(day: int, month: int, year: int) -> int:
    # 2000 admits Feb 29; the birth year is deliberately not requested.
    return personal_year(date(2000, month, day), year)[1][-1]


def months_for(phase: int) -> tuple[int, ...]:
    if type(phase) is not int or not 1 <= phase <= 9:
        raise ValueError("Invalid phase")
    return tuple(_single_digit_steps(phase + m)[-1] for m in range(1, 13))


@lru_cache(maxsize=54)
def story_card(lang: str, year: int, phase: int) -> bytes:
    if lang not in COPY or type(year) is not int or not 1900 <= year <= 2100:
        raise ValueError("Invalid card")
    months = months_for(phase)
    word = CARD_COPY[lang]
    image = Image.new("RGB", (1080, 1920), "#182128")
    draw = ImageDraw.Draw(image)

    def font(size, serif=False, bold=False):
        family = "DejaVuSerif" if serif else "DejaVuSans"
        return ImageFont.truetype(str(FONT / (family + ("-Bold" if bold else "") + ".ttf")), size)

    def centered(y, value, size, color="#f4eee2", *, serif=False, bold=False):
        draw.text((540, y), value, font=font(size, serif, bold), fill=color, anchor="mm")

    mint, gold, muted, line = "#a7d9ce", "#e3bb83", "#bac5c6", "#41565b"
    draw.rounded_rectangle((45, 45, 1035, 1875), radius=28, outline=line, width=3)
    centered(118, "◇  N U M E R O L O G Y", 29, mint, bold=True)
    draw.line((130, 175, 950, 175), fill=line, width=2)
    centered(250, f"{word[0]}  {year}", 72, gold, serif=True)
    centered(320, word[1], 27, muted, bold=True)
    cx, cy = 540, 670
    for radius in (302, 269, 192):
        draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), outline=line, width=3)
    for i in range(9):
        a = -pi/2 + i*2*pi/9
        x, y = cx+269*cos(a), cy+269*sin(a)
        selected = i+1 == phase
        draw.ellipse((x-33,y-33,x+33,y+33), fill=mint if selected else "#202c32",
                     outline=mint if selected else line, width=3)
        draw.text((x,y), str(i+1), font=font(34,bold=True),
                  fill="#182128" if selected else muted, anchor="mm")
    centered(cy-10, str(phase), 208, gold, serif=True)
    centered(cy+108, COPY[lang][5][phase-1], 34, mint, bold=True)
    centered(1030, word[2], 26, muted, bold=True)
    for i, (label, value) in enumerate(zip(MONTHS[lang], months, strict=True)):
        col, row = i % 4, i // 4
        x = 100 + col*225
        y = 1066 + row*128
        draw.rounded_rectangle((x,y,x+205,y+110),radius=13,fill="#202c32",outline=line,width=2)
        draw.text((x+102,y+25),label,font=font(22,bold=True),fill=muted,anchor="mm")
        draw.text((x+102,y+73),str(value),font=font(46,serif=True),fill=gold,anchor="mm")
    centered(1490, word[3], 28, mint, bold=True)
    face = font(36, serif=True)
    lines, current = [], ""
    for part in COPY[lang][6][phase-1].split():
        candidate = f"{current} {part}".strip()
        if current and draw.textlength(candidate, font=face) > 830:
            lines.append(current)
            current = part
        else:
            current = candidate
    lines.append(current)
    for i, value in enumerate(lines):
        centered(1555+i*48,value,36,serif=True)
    draw.line((130, 1700, 950, 1700), fill=line, width=2)
    centered(1740, word[4], 25, muted)
    centered(1790, word[5], 28, mint, bold=True)
    centered(1830, PUBLIC_ORIGIN.removeprefix("https://") + "/year", 25, muted)
    out = BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()
