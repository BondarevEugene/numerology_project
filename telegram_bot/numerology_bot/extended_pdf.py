"""Shared Russian Modern personality publication; only approved editorial JSON."""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from io import BytesIO
from math import atan2, cos, pi, sin
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from numerology_bot.engine import calculate, digit_root
from numerology_bot.personality_v2 import Personality
from numerology_bot.report_locale import translate

W, H = A4
X = 44
CW = W - 2 * X
INK = "#f3eee6"
SOFT = "#b5c4c9"
PAPER = "#182128"
DARK = "#101a21"
LINE = "#4e626b"
COLORS = ("#e3bf85", "#9eddd0", "#c4b5e3", "#99c5e3", "#e5a28e",
          "#dea5c0", "#9fb5e9", "#efc68a", "#b5c4df")
NOTICE = "Символическая интерпретация. Не психологическая диагностика, прогноз или оценка здоровья."
_LOCALE = ContextVar("numerology_report_locale",default="ru")


@dataclass(frozen=True, slots=True)
class ReportFacts:
    birth: date
    method: str
    number: int
    counts: tuple[int, ...]
    working: tuple[int, ...] = ()

    @classmethod
    def day(cls, birth):
        p = calculate(birth)
        return cls(birth, "day", p.archetype, p.counts, p.working_numbers)

    @classmethod
    def full_date(cls, birth, matrix):
        counts = tuple(len(matrix.get(str(i), "")) if matrix.get(str(i), "") != "-" else 0
                       for i in range(1, 10))
        return cls(birth, "full_date", digit_root(birth.day + birth.month + birth.year), counts)

    def formula(self):
        n = self.birth.day if self.method == "day" else self.birth.day + self.birth.month + self.birth.year
        parts = [f"{self.birth.day} + {self.birth.month} + {self.birth.year} = {n}"
                 if self.method == "full_date" else str(n)]
        while n > 9:
            digits = [int(v) for v in str(n)]
            n = sum(digits)
            parts.append(" + ".join(map(str, digits)) + f" = {n}")
        if n != self.number:
            raise ValueError("Inconsistent formula")
        return " → ".join(parts)


@lru_cache(maxsize=1)
def _fonts():
    directory = Path("/usr/share/fonts/truetype/dejavu")
    for alias, filename in (("NumBody", "DejaVuSans.ttf"), ("NumBold", "DejaVuSans-Bold.ttf"),
                            ("NumDisplay", "DejaVuSerif.ttf")):
        pdfmetrics.registerFont(TTFont(alias, str(directory / filename)))


def _p(c, value, x, y, width=CW, *, size=12, leading=19, font="NumBody", color=INK, bottom=70):
    style = ParagraphStyle("num", fontName=font, fontSize=size, leading=leading, textColor=HexColor(color))
    para = Paragraph(escape(translate(str(value),_LOCALE.get())).replace("\n\n", "<br/><br/>"), style)
    _, height = para.wrap(width, H)
    if y - height < bottom:
        raise ValueError("Extended page does not fit")
    para.drawOn(c, x, y - height)
    return y - height


def _box(c, x, y, w, h, color, border=None, radius=12):
    c.setFillColor(HexColor(color))
    c.setStrokeColor(HexColor(border or color))
    c.roundRect(x, y, w, h, radius, fill=1, stroke=bool(border))


def _line(c, x1, y1, x2, y2, color=LINE, width=0.8):
    c.setStrokeColor(HexColor(color))
    c.setLineWidth(width)
    c.line(x1, y1, x2, y2)


def _header(c, page, number, accent, chapter, total=10):
    c.setFillColor(HexColor(PAPER))
    c.rect(0, 0, W, H, fill=1, stroke=0)
    # Modern personal edition: a cool technical margin and paired hairlines.
    _line(c, 23, 61, 23, H-66, "#c7a477", 1.1)
    _line(c, 29, 61, 29, H-66, LINE, .55)
    _line(c, W-29, H-21, W-15, H-21, "#c7a477", .7)
    _line(c, W-15, H-21, W-15, H-35, "#c7a477", .7)
    _p(c, "NUMEROLOGY  /  PERSONAL EDITION", X, H - 27, font="NumBold", color=accent, size=9, leading=13)
    _p(c, f"ЧИСЛО {number:02d}  ·  {chapter.upper()}", X, H - 46, size=9, leading=12, color=SOFT)
    _line(c, X, H - 65, W - X, H - 65)
    _line(c, X, 52, W - X, 52)
    _p(c, NOTICE, X, 43, CW - 65, size=7.3, leading=10, color=SOFT, bottom=14)
    _p(c, f"{page:02d}/{total}", W - X - 48, 43, 48, size=8, leading=10, font="NumBold", color=accent, bottom=14)


def _heading(c, title, description, accent):
    y = _p(c, title, X, H - 91, size=27, leading=35, font="NumDisplay") - 9
    return _p(c, description, X, y, size=11.5, leading=17, color=accent, font="NumBold") - 23


def _section(c, editorial, index, y, accent):
    title, body = editorial.sections[index]
    y = _p(c, title, X, y, size=16, leading=23, font="NumBold", color=accent) - 10
    return _p(c, body, X, y, size=13.1, leading=21) - 22


def _card(c, heading, body, y, accent, h=105):
    _box(c, X, y - h, CW, h, "#202d36", LINE)
    y1 = _p(c, heading, X + 17, y - 14, CW - 34, size=11, leading=15, font="NumBold", color=accent)
    _p(c, body, X + 17, y1 - 7, CW - 34, size=12, leading=18, bottom=y - h + 12)
    return y - h - 17


def _avatar(c, cx, cy, r, n, accent):
    c.saveState()
    c.setStrokeColor(HexColor(accent))
    c.setLineWidth(0.7)
    for scale in (1, .86, .72):
        c.circle(cx, cy, r * scale, stroke=1, fill=0)
    # Shared neutral silhouette; orbital geometry distinguishes the theme, not physical features.
    # The motifs follow the nine approved neutral-avatar designs.
    if n == 1:
        for i in range(12):
            a = 2*pi*i/12
            c.line(cx+r*.84*cos(a), cy+r*.84*sin(a), cx+r*cos(a), cy+r*sin(a))
    elif n == 2:
        c.saveState()
        c.translate(cx, cy)
        for angle in (-30, 30):
            c.saveState()
            c.rotate(angle)
            c.ellipse(-r*.43, -r*.88, r*.43, r*.88, stroke=1, fill=0)
            c.restoreState()
        c.restoreState()
    elif n == 3 or n == 5:
        pts = [(cx+r*.83*cos(2*pi*i/6),cy+r*.83*sin(2*pi*i/6)) for i in range(6)]
        for i,pt in enumerate(pts):
            c.line(*pt,*pts[(i+1)%6])
            c.circle(*pt,3,stroke=1,fill=0)
    elif n == 4:
        c.saveState()
        c.translate(cx,cy)
        c.rotate(45)
        for scale in (.68,.46):
            c.rect(-r*scale,-r*scale,2*r*scale,2*r*scale,stroke=1,fill=0)
        c.restoreState()
    elif n == 6:
        c.saveState()
        c.translate(cx,cy)
        for angle in (0,60,120):
            c.saveState()
            c.rotate(angle)
            c.ellipse(-r*.47,-r*.90,r*.47,r*.90,stroke=1,fill=0)
            c.restoreState()
        c.restoreState()
    elif n == 7:
        for offset in (-.44,0,.44):
            x1,y1=cx+r*(offset-.34),cy-r*.65
            x2,y2=cx+r*(offset+.34),cy+r*.65
            c.line(x1,y1,x2,y2)
            c.line(x2,y2,x2-r*.2,y2-r*.06)
    elif n == 8:
        for i in range(6):
            a = 2*pi*i/6
            x,y=cx+r*.73*cos(a),cy+r*.73*sin(a)
            c.rect(x-r*.13,y-r*.13,r*.26,r*.26,stroke=1,fill=0)
    else:
        for scale in (.88,.69):
            pts=[(cx+r*scale*cos(pi/2+2*pi*i/5),cy+r*scale*sin(pi/2+2*pi*i/5)) for i in range(5)]
            for i,pt in enumerate(pts):
                c.line(*pt,*pts[(i+1)%5])
    c.setFillColor(HexColor("#9eddd0"))
    c.circle(cx, cy+r*.18, r*.27, stroke=1, fill=1)
    path = c.beginPath()
    path.moveTo(cx-r*.45, cy-r*.47)
    path.curveTo(cx-r*.47, cy-r*.01, cx-r*.17, cy-r*.12, cx-r*.13, cy-r*.12)
    path.lineTo(cx+r*.13, cy-r*.12)
    path.curveTo(cx+r*.17, cy-r*.12, cx+r*.47, cy-r*.01, cx+r*.45, cy-r*.47)
    path.close()
    c.drawPath(path, stroke=1, fill=1)
    c.restoreState()


def _triad(c, values, y, accent):
    w = (CW - 18) / 3
    for i, (label, value) in enumerate(zip(("СИЛА", "ТЕНЬ", "РОСТ"), values, strict=True)):
        x = X + i*(w+9)
        _box(c, x, y-94, w, 94, ("#25323b", "#382e39", "#28494c")[i], LINE, 8)
        yy = _p(c, label, x+10, y-11, w-20, font="NumBold", color=accent, size=9, leading=13) - 7
        _p(c, value, x+10, yy, w-20, font="NumBold", size=11.5, leading=16, bottom=y-87)
    return y-111


def _cycle(c, editorial, y, accent):
    centers = ((X+118, y-35), (X+205, y-174), (X+31, y-174))
    for i, (x1, y1) in enumerate(centers):
        x2, y2 = centers[(i+1) % 3]
        a = atan2(y2-y1, x2-x1)
        start = (x1+25*cos(a), y1+25*sin(a))
        end = (x2-28*cos(a), y2-28*sin(a))
        _line(c, *start, *end, accent, 2)
        _line(c, *end, end[0]-9*cos(a-.5), end[1]-9*sin(a-.5), accent, 2)
        _line(c, *end, end[0]-9*cos(a+.5), end[1]-9*sin(a+.5), accent, 2)
    for ((n, _), (x, yy)) in zip(editorial.cycle, centers, strict=True):
        c.setFillColor(HexColor("#25323b"))
        c.setStrokeColor(HexColor(accent))
        c.circle(x, yy, 24, fill=1, stroke=1)
        c.setFillColor(HexColor(accent))
        c.setFont("NumBold", 21)
        c.drawCentredString(x, yy-7, str(n))
    for i, (n, label) in enumerate(editorial.cycle):
        _p(c, f"{n}  ·  {label}", X+258, y-20-i*57, CW-258, font="NumBold",
           color=INK, size=12, leading=17, bottom=y-204)
    return y-225


def _social_appendix(c, social, number, accent, start, total):
    """Five additional editorial pages; counts and facts are separate from interpretation."""
    if social["number"] != number:
        raise ValueError("Social portrait number mismatch")

    def block(label, body, y, *, size=11.6, leading=16.5):
        y = _p(c, label, X, y, font="NumBold", size=12, leading=17, color=accent)-6
        return _p(c, body, X, y, size=size, leading=leading)-13

    def source(label, url, y):
        y = _p(c, "Источник ↗ " + label, X, y, size=9, leading=13, color=accent, font="NumBold")
        c.linkURL(url,(X,y-1,W-X,y+13),relative=0,thickness=0)
        return y-9

    def chapter(offset, title, subtitle):
        _header(c,start+offset,number,accent,"Социальный портрет",total)
        return _heading(c,title,subtitle,accent)

    y=chapter(0,"Человек в обществе","Символический образ и наблюдаемые общественные процессы")
    y=block("Социальная роль числа",social["social"],y)
    p=social["population"]
    y=block("Статистика рождения · не характеристика личности",
            f"{format(p['total'], ',').replace(',', ' ')} зарегистрированных рождений в США, 1994–2003. Доля числа {number}: "
            f"{format(100*p['counts'][number-1]/p['total'], '.2f').replace('.', ',')}%. Это частота рождения, а не распространённость черт характера.",y,size=10.5,leading=14.5)
    maximum=max(p["counts"])
    for i,count in enumerate(p["counts"],1):
        _p(c,str(i),X,y,25,size=10,leading=13,font="NumBold" if i==number else "NumBody",color=accent if i==number else SOFT,bottom=65)
        _box(c,X+26,y-11,CW-112,9,"#26353a",radius=4)
        _box(c,X+26,y-11,(CW-112)*count/maximum,9,accent if i==number else "#688783",radius=4)
        _p(c,f"{100*count/p['total']:.2f}%".replace(".",","),W-X-74,y,74,size=10,leading=13,font="NumBold" if i==number else "NumBody",bottom=65)
        y-=19
    y=_p(c,p["method"]+" Полосы масштабированы к максимальной частоте.",X,y-3,size=9,leading=13,color=SOFT)-8
    y=source("FiveThirtyEight · CDC/NCHS, таблица по датам",p["source"],y)
    y=block(social["social_stat"]["label"],social["social_stat"]["fact"],y,size=10,leading=14)
    source("Проверяемый статистический источник",social["social_stat"]["url"],y)
    c.showPage()

    y=chapter(1,"Люди и исторические примеры","Совпадение числа: факты биографии отдельно от авторского ракурса")
    for b in social["bios"]:
        birth=date.fromisoformat(b["birth"])
        y=_p(c,f"{b['name']} · {birth:%d.%m.%Y} → {number}",X,y,font="NumBold",size=15,leading=20,color=accent)-9
        y=block("Документированные события",b["fact"],y)
        y=block("Символическая параллель",b["analogy"],y)
        y=source(b["source_label"],b["url"],y)-10
        _line(c,X,y,W-X,y,LINE)
        y-=15
    for extra_source in social["sources"][4:]:
        y=source(extra_source["label"],extra_source["url"],y)
    _p(c,"Даты приведены так, как опубликованы в источниках. Примеры отобраны редакционно; нельзя переносить биографию на читателя или выводить причинную связь между датой и успехом.",X,y,size=10,leading=15,color=SOFT)
    c.showPage()

    y=chapter(2,"Проявление и реализация","Ресурсные и напряжённые реакции · реальные направления работы")
    y=block("В плюсе · как проявляется ресурс",social["plus"],y)
    y=block("В минусе · пример напряжения",social["minus"],y)
    y=_p(c,"Профессии и направления для пробы",X,y,font="NumBold",size=13,leading=18,color=accent)-9
    for i,item in enumerate(social["careers"],1):
        y=_p(c,f"{i}. {item}",X,y,size=11.4,leading=16)-10
    y=_p(c,"Это идеи для проверки интереса и компетенций, а не перечень подходящих по дате рождения профессий. Оцени реальные требования и условия.",X,y,size=10,leading=14,color=SOFT)-10
    source("O*NET · самостоятельное исследование профессиональных интересов",social["sources"][1]["url"],y)
    c.showPage()

    y=chapter(3,"Из напряжения к опоре","Практики и увлечения · почему их можно попробовать")
    y=_p(c,"Три короткие практики",X,y,font="NumBold",size=13,leading=18,color=accent)-9
    for i,item in enumerate(social["practices"],1):
        y=_p(c,f"0{i}  {item}",X,y,size=12,leading=17)-14
    y=_p(c,"Три направления увлечений",X,y,font="NumBold",size=13,leading=18,color=accent)-9
    for i,item in enumerate(social["hobbies"],1):
        y=_p(c,f"0{i}  {item}",X,y,size=12,leading=17)-14
    y=_p(c,"Это добровольные упражнения для самонаблюдения. Не лечение; при устойчивом сильном дистрессе или угрозе безопасности обратись за профессиональной или срочной помощью.",X,y,size=10,leading=14,color=SOFT)-10
    source("ВОЗ · руководство по совладанию со стрессом",social["sources"][2]["url"],y)
    c.showPage()

    y=chapter(4,"Семья и близкие отношения","Поиск взаимности · построение совместного пространства")
    y=block("Как знакомиться и выбирать партнёра",social["family_find"],y,size=12,leading=18)
    y=block("Как проявляться в семье",social["family_build"],y,size=12,leading=18)
    y=block("Обсудите вместе", "Как мы понимаем уважение? Как справедливо распределяем бытовые и финансовые обязанности? Как обозначаем личные границы и время для себя? Каким способом возвращаемся к разговору после конфликта?",y,size=11.5,leading=17)
    y=_p(c,"Дата рождения не определяет совместимость, способность любить или безопасность отношений. Не терпите насилие и принуждение ради сохранения семьи.",X,y,size=10.5,leading=15,color=SOFT)-12
    y=source("ВОЗ · социальные связи",social["sources"][3]["url"],y)
    source("OpenStax · социализация, культура и социальная среда",social["sources"][0]["url"],y)
    c.showPage()


def render_extended(facts: ReportFacts, editorial: Personality, *, observations=(), first_step=(),
                    portal_url=None, sample=False, extra_sections=(), short_description="", social=None) -> bytes:
    """Ten designed pages. All eight stored sections appear in full; no font shrinking."""
    if facts.method not in {"day", "full_date"} or facts.number != editorial.number:
        raise ValueError("Report method / editorial mismatch")
    if len(facts.counts) != 9 or any(type(n) is not int or not 0 <= n <= 32 for n in facts.counts):
        raise ValueError("Invalid digit frequency")
    formula = facts.formula()
    _fonts()
    accent = COLORS[editorial.number-1]
    out = BytesIO()
    c = Canvas(out, pagesize=A4, pageCompression=1)
    c.setTitle("Numerology · Подробный портрет")
    c.setAuthor("OmniFactory")
    c.setSubject("Редакция 2 · символическая интерпретация")
    total=15 if social else 10
    method = "День рождения" if facts.method == "day" else "Полная дата · архивный метод"

    _header(c, 1, editorial.number, accent, "Обзор", total)
    _box(c, X, 454, CW, 300, DARK, radius=18)
    _avatar(c, W-X-112, 604, 89, editorial.number, "#9eddd0")
    _p(c, "ПОДРОБНЫЙ ОТЧЁТ  /  02", X+21, 729, CW-225, size=10, leading=14, font="NumBold", color="#e3bf85")
    _p(c, "Число сознания" if facts.method == "day" else "Число полной даты", X+21, 693, CW-224,
       size=25, leading=32, font="NumDisplay", color="#f3eee6")
    _p(c, str(editorial.number), X+21, 614, 130, size=48, leading=53, font="NumDisplay", color="#e3bf85")
    _p(c, editorial.title, X+21, 549, CW-52, size=20, leading=25, font="NumBold", color="#f3eee6")
    _p(c, f"{facts.birth:%d.%m.%Y} · {method}" + (" · ПРИМЕР" if sample else ""),
       X+21, 483, CW-42, size=10, leading=14, color="#b5c4c9")
    y = _p(c, editorial.motto, X, 424, size=19, leading=28, font="NumDisplay", color=accent)-15
    y = _p(c, editorial.theme, X, y, size=13, leading=18, font="NumBold")-19
    y = _triad(c, editorial.visual[:3], y, accent)
    _p(c, "Отчёт раскрывает исходный архетип, матрицу, развитие, отношения и практические вопросы. В нём нет баллов характера, вердиктов или обещаний успеха.", X, y, size=11, leading=16)
    c.showPage()

    _header(c, 2, editorial.number, accent, "Расчёт", total)
    y = _heading(c, "Как получено число", method, accent)
    y = _card(c, "Метод и арифметика", formula, y, accent, 80)
    y = _p(c, "Частота цифр в психоматрице", X, y, size=16, leading=22, font="NumBold")-16
    max_count = max(1, *facts.counts)
    for i, count in enumerate(facts.counts, 1):
        _p(c, str(i), X, y, 28, size=11, font="NumBold", leading=15)
        _box(c, X+32, y-12, CW-74, 11, "#202d36", radius=4)
        if count:
            _box(c, X+32, y-12, (CW-74)*count/max_count, 11, accent, radius=4)
        _p(c, str(count), W-X-29, y, 28, size=10, leading=14, font="NumBold", color=accent)
        y -= 25
    y -= 9
    if facts.working:
        y = _p(c, "Рабочие числа: " + " / ".join(map(str, facts.working)), X, y, font="NumBold") - 12
    _p(c, "График показывает только количество цифр, присутствующих в используемой формуле психоматрицы. Это не измерение интеллекта, характера или способностей.", X, y, size=11, leading=16, color=SOFT)
    c.showPage()

    _header(c, 3, editorial.number, accent, "Личность", total)
    y = _heading(c, "Внутренний мир", "Мотивация · внутренние противоречия", accent)
    y = _section(c, editorial, 0, y, accent)
    y = _card(c, "Главная тема портрета", editorial.theme, y, accent, 92)
    if short_description:
        y = _p(c, "Краткая исходная редакция (справочник v1)", X, y, font="NumBold", size=12)-10
        y = _p(c, short_description, X, y, size=11.5, leading=18)-17
    y = _p(c, "Проверяй текст на собственном опыте: какие эпизоды совпадают с образом, а какие показывают совершенно другую сторону?", X, y, size=12, leading=19, color=SOFT)-20
    if y > 270:
        y = _p(c, "Три наблюдения к портрету", X, y, size=15, leading=21, font="NumBold")-12
        for heading, body in (
            ("Мотив", "Что побудило меня действовать в конкретной ситуации?"),
            ("Противоречие", "Какие две потребности столкнулись, и что я выбрал?"),
            ("Контрпример", "В какой ситуации этот образ совсем не совпал с моим поведением?"),
        ):
            y = _p(c, heading, X, y, size=11, leading=15, font="NumBold", color=accent)-3
            y = _p(c, body, X, y, size=11, leading=16)-10
    c.showPage()

    _header(c, 4, editorial.number, accent, "Сила и тень", total)
    y = _heading(c, "Две стороны проявления", "Самонаблюдение вместо ярлыков", accent)
    y = _section(c, editorial, 1, y, accent)
    y = _section(c, editorial, 2, y, accent)
    if y >= 165:
        _triad(c, editorial.visual[:3], y, accent)
    c.showPage()

    _header(c, 5, editorial.number, accent, "Отношения", total)
    y = _heading(c, "Связь с другими", "Общение · границы · конфликты", accent)
    y = _section(c, editorial, 3, y, accent)
    y = _card(c, "Что можно заметить", editorial.visual[3], y, accent, 78)
    y = _card(c, "Когда стоит остановиться", editorial.visual[4], y, accent, 78)
    y = _p(c, "Проверь своё наблюдение в реальном разговоре: что было фактом, что предположением, чего хотел каждый участник?", X, y, size=11.5, leading=18, color=SOFT)-18
    if y > 205:
        _card(c, "От факта к договорённости", "Я заметил… / Мне важно… / Как видишь это ты? / О чём нам удобно договориться? Это пример последовательности разговора, не характеристика партнёра.", y, accent, 125)
    c.showPage()

    _header(c, 6, editorial.number, accent, "Реализация", total)
    y = _heading(c, "Работа и ресурсы", "Интересы · ответственность · результат", accent)
    y = _section(c, editorial, 4, y, accent)
    for heading, value in zip(("Когда помогает", "Когда мешает", "Что попробовать"), editorial.visual[3:], strict=True):
        y = _card(c, heading, value, y, accent, 76)
    _p(c, "Решения о профессии, деньгах и здоровье принимай на основе фактов, навыков, обстоятельств и консультаций, а не числа рождения.", X, y, size=10, leading=15, color=SOFT)
    c.showPage()

    _header(c, 7, editorial.number, accent, "Цикл", total)
    y = _heading(c, "Цикл развития", "Сохранённая последовательность из справочника", accent)
    y = _cycle(c, editorial, y, accent)
    y = _section(c, editorial, 5, y, accent)
    _p(c, "Цикл — символический порядок тем для размышления, а не календарное предсказание.", X, y, size=11, leading=16, color=SOFT)
    c.showPage()

    _header(c, 8, editorial.number, accent, "Практика", total)
    y = _heading(c, "От смысла к действию", "Пример ситуации и проверка собственного опыта", accent)
    y = _section(c, editorial, 6, y, accent)
    y = _section(c, editorial, 7, y, accent)
    y = _card(c, "Первый обратимый шаг", editorial.visual[5], y, accent, 85)
    _p(c, "Вопрос не требует правильного ответа. Выбирай действие, которое безопасно и подходит к твоей реальной ситуации.", X, y, size=10.5, leading=16, color=SOFT)
    c.showPage()

    _header(c, 9, editorial.number, accent, "Наблюдения", total)
    y = _heading(c, "Наблюдать, а не судить", "Личные факты отдельно от числовой трактовки", accent)
    if extra_sections:
        for title, body in extra_sections:
            y = _p(c, title, X, y, size=12, leading=17, font="NumBold", color=accent)-5
            y = _p(c, body, X, y, size=11, leading=16)-11
    if observations:
        y = _p(c, "Добровольные ответы пользователя (самооценка, не расчёт)", X, y, font="NumBold", size=11, leading=16)-8
        for label, value in observations:
            y = _p(c, f"{label}: {value}/5", X, y, size=10, leading=14)-5
    else:
        y = _p(c, "Отметки не заполнены. Отчёт не назначает их автоматически.", X, y, size=11, leading=16, color=SOFT)-15
    if y > 220:
        _card(c, "Как проверить совпадение с опытом", "Вспомни один недавний конкретный эпизод. Что произошло? Что ты сделал? Как реагировали другие? Что можно было сделать иначе? Сравни событие с трактовкой, включая то, что с ней не совпадает.", y, accent, 125)
    c.showPage()

    _header(c, 10, editorial.number, accent, "Личный план", total)
    y = _heading(c, "Неделя осознанного действия", "Рабочий лист · добровольный эксперимент", accent)
    if first_step:
        for title, body in first_step:
            y = _p(c, title, X, y, size=10, leading=14, color=accent, font="NumBold")-4
            y = _p(c, body, X, y, size=11, leading=16)-9
    else:
        y = _card(c, "Один шаг", editorial.visual[5], y, accent, 72)
    y = _p(c, "Каждый день: что попробовал, что изменилось, что не подошло?", X, y, size=11, leading=16, font="NumBold")-8
    row_h = min(48, (y-142)/7)
    if row_h < 18:
        raise ValueError("Practice notes do not fit")
    for i in range(1, 8):
        _p(c, f"{i:02d}", X, y-3, 34, font="NumBold", color=accent, size=10, leading=14)
        _line(c, X+39, y-row_h+7, W-X, y-row_h+7)
        y -= row_h
    y -= 8
    y = _p(c, "Редакция 2 · исходный справочник Neon + согласованное расширение. Число дня рождения. Автор платформы: Yevhenii Bondariev.", X, y, size=8.5, leading=13, color=SOFT)-7
    if portal_url:
        y = _p(c, "Открыть портал Numerology", X, y, size=10, leading=14, font="NumBold", color=accent)
        c.linkURL(portal_url, (X, y-2, X+200, y+14), relative=0, thickness=0)
    c.showPage()
    if social:
        _social_appendix(c, social, editorial.number, accent, 11, total)
    c.save()
    return out.getvalue()

def _patterns_appendix(c, facts, patterns, accent, start, total):
    """Five chapters of reusable editorial text with only literal arithmetic."""
    from numerology_bot.portrait_patterns import line_reading

    def page(offset, title, subtitle):
        _header(c, start+offset, facts.number, accent, "Жизненные проявления", total)
        return _heading(c, title, subtitle, accent)

    def block(title, body, y, *, size=11.7, leading=17):
        y = _p(c,title,X,y,font="NumBold",size=12,leading=17,color=accent)-5
        return _p(c,body,X,y,size=size,leading=leading)-12

    y=page(0, "День рождения и его состав", "Один архетип · дополнительный символический ракурс")
    day=patterns["days"][str(facts.birth.day)]
    if day["number"] != facts.number:
        raise ValueError("Day pattern mismatch")
    _box(c,X,y-130,CW,130,DARK,LINE,14)
    _p(c,f"{facts.birth.day:02d}",X+24,y-22,150,font="NumDisplay",size=42,leading=49,color=accent)
    _p(c,"ДЕНЬ РОЖДЕНИЯ",X+24,y-86,160,size=9,leading=13,color=SOFT,font="NumBold")
    _p(c,"→",X+188,y-42,70,font="NumBold",size=31,leading=39,color=accent)
    _p(c,f"{facts.number:02d}",X+311,y-22,150,font="NumDisplay",size=42,leading=49,color=accent)
    _p(c,"ЧИСЛО СОЗНАНИЯ",X+311,y-86,180,size=9,leading=13,color=SOFT,font="NumBold")
    y -= 150
    y=block("Арифметика",facts.formula(),y)
    y=block(day["title"],day["body"],y)
    y=block("Вопрос для самонаблюдения",day["question"],y)
    _p(c,"День рождения может служить метафорой разных способов проявления одного архетипа. Это не отдельный расчёт личности и не установленная психологическая закономерность.",X,y,size=10.7,leading=16,color=SOFT)
    c.showPage()

    lines=line_reading(facts.counts,patterns)
    for offset, items in ((1,lines[:4]),(2,lines[4:])):
        y=page(offset,"Линии психоматрицы","Три ячейки в каждой линии · частоты, а не шкала способностей")
        for item in items:
            rail=104
            side=26
            for i,d in enumerate(item["digits"]):
                xx=X+i*(side+4)
                fill="#28494c" if facts.counts[d-1] else "#202d36"
                _box(c,xx,y-44,side,44,fill,LINE,5)
                _p(c,str(d),xx+5,y-5,side-7,size=10,leading=13,font="NumBold",color=accent,bottom=y-45)
                _p(c,f"×{facts.counts[d-1]}",xx+4,y-22,side-6,size=8.3,leading=11,bottom=y-45)
            x=X+rail
            width=CW-rail
            y=_p(c,item["title"],x,y,width,font="NumBold",size=12,leading=16,color=accent)-4
            y=_p(c,item["meaning"],x,y,width,size=10.7,leading=14.6)-4
            y=_p(c,item["reading"],x,y,width,size=10.7,leading=14.6)-4
            y=_p(c,item["question"],x,y,width,size=10.2,leading=14,color=SOFT)-10
            _line(c,X,y,W-X,y)
            y-=10
        _p(c,"Наличие цифры означает только её присутствие в вычислении. Пустая линия не говорит об отсутствии качества; вопрос остаётся приглашением к наблюдению.",X,y,size=9.5,leading=13.5,color=SOFT)
        c.showPage()

    row=patterns["roles"][str(facts.number)]
    y=page(3,"Один образ — четыре роли","Конкретные ситуации и контрпримеры")
    for item in row["roles"]:
        y=_p(c,item["role"],X,y,size=13,leading=18,font="NumBold",color=accent)-4
        y=_p(c,item["example"],X,y,size=11.3,leading=15.6)-4
        y=_p(c,"Контрпример: "+item["counterexample"],X,y,size=10.5,leading=14.4,color=SOFT)-9
        _line(c,X,y,W-X,y)
        y-=10
    c.showPage()

    y=page(4,"Карта выхода из минуса","Триггер → реакция → последствия → альтернатива")
    for idx,item in enumerate(row["shadows"],1):
        y=_p(c,f"СИТУАЦИЯ {idx:02d}",X,y,font="NumBold",size=11,leading=15,color=accent)-4
        for label,key in (("Триггер","trigger"),("Реакция","reaction"),
                          ("Последствия","consequence"),("Альтернатива","action")):
            y=_p(c,f"{label}: {item[key]}",X,y,size=10.5,leading=14.2)-3
        y=_p(c,item["question"],X,y,size=10,leading=13.6,color=SOFT)-9
        _line(c,X,y,W-X,y)
        y-=9
    c.showPage()


def _voluntary_recap(c, facts, accent, page, total, observations, first_step, portal_url):
    _header(c,page,facts.number,accent,"Личные заметки",total)
    y=_heading(c,"Мой первый шаг","Добровольная рабочая страница, не результат расчёта",accent)
    for label,value in observations:
        y=_p(c,f"{label}: {value}/5",X,y,size=10.5,leading=15)-4
    for title,body in first_step:
        y=_p(c,title,X,y,font="NumBold",size=11,leading=16,color=accent)-3
        y=_p(c,body,X,y,size=10.7,leading=15)-7
    if first_step:
        y=_p(c,"Источник практики ↗",X,y,size=10,leading=14,color=accent)
        c.linkURL("https://doi.org/10.1016/S0065-2601(06)38002-1",(X,y-2,X+180,y+14),relative=0,thickness=0)
        y-=12
    if portal_url:
        y=_p(c,"Открыть портал Numerology ↗",X,y,size=11,leading=16,font="NumBold",color=accent)
        c.linkURL(portal_url,(X,y-2,X+230,y+16),relative=0,thickness=0)
    c.showPage()


def render_deep(facts: ReportFacts, editorial: Personality, *, context_cases=(), sample=False, matrix_detail=(), social=None, patterns=None, observations=(), first_step=(), portal_url=None, pair=None, locale="ru") -> bytes:
    if locale not in {"ru","uk","en"}:
        raise ValueError("unsupported report language")
    token=_LOCALE.set(locale)
    try:
        return _render_deep(facts,editorial,context_cases=context_cases,sample=sample,
                            matrix_detail=matrix_detail,social=social,patterns=patterns,
                            observations=observations,first_step=first_step,portal_url=portal_url,pair=pair)
    finally:
        _LOCALE.reset(token)


def _render_deep(facts: ReportFacts, editorial: Personality, *, context_cases=(), sample=False, matrix_detail=(), social=None, patterns=None, observations=(), first_step=(), portal_url=None, pair=None) -> bytes:
    """Text-rich folios; one full chapter per section, with visible arithmetic."""
    if facts.method != "day" or facts.number != editorial.number:
        raise ValueError("Birth-day report mismatch")
    if len(editorial.sections) != 8 or len(context_cases) != 3:
        raise ValueError("Incomplete codex")
    if len(facts.counts) != 9 or any(type(n) is not int or not 0 <= n <= 32 for n in facts.counts):
        raise ValueError("Invalid digit frequency")
    base_total = 12 if matrix_detail else 10
    total = base_total + (5 if social else 0) + (5 if patterns else 0) + (4 if pair else 0) + bool(observations or first_step or portal_url)
    if matrix_detail and (len(matrix_detail) != 9 or tuple(x["count"] for x in matrix_detail) != facts.counts):
        raise ValueError("Matrix detail mismatch")
    _fonts()
    accent = COLORS[editorial.number-1]
    out = BytesIO()
    c = Canvas(out, pagesize=A4, pageCompression=1)
    c.setTitle("Numerology · Codex Personae")
    c.setAuthor("Yevhenii Bondariev · OmniFactory")
    c.setSubject(translate("Расширенный символический портрет — число дня рождения",_LOCALE.get()))

    _header(c, 1, editorial.number, accent, "Обзор", total)
    _box(c, X, 528, CW, 218, DARK, radius=16)
    _avatar(c, W-X-88, 637, 66, editorial.number, "#9eddd0")
    _p(c, "CODEX PERSONAE / ПОРТРЕТ", X+20, 729, CW-190, size=10, leading=14,
       font="NumBold", color="#e3bf85")
    _p(c, f"Число сознания {editorial.number}", X+20, 692, CW-192,
       size=24, leading=29, font="NumDisplay", color="#f3eee6")
    _p(c, editorial.title, X+20, 622, CW-190, size=17, leading=22,
       font="NumBold", color="#f3eee6")
    _p(c, f"{facts.birth:%d.%m.%Y} · День рождения" + (" · ПРИМЕР" if sample else ""),
       X+20, 555, CW-42, size=10, leading=13, color="#b5c4c9")
    y = _p(c, editorial.motto, X, 510, size=17, leading=24, font="NumDisplay", color=accent)-12
    y = _p(c, editorial.theme, X, y, font="NumBold", size=12, leading=17)-10
    y = _p(c, "Расчёт: " + facts.formula(), X, y, font="NumBold", size=12, leading=17,
           color=accent)-15
    y = _triad(c, editorial.visual[:3], y, accent)
    y = _p(c, "Психоматрица · количество цифр", X, y, font="NumBold", size=13, leading=17)-10
    w = (CW-8*6)/9
    for i, count in enumerate(facts.counts):
        x = X+i*(w+6)
        _box(c,x,y-45,w,45,"#202d36",LINE,5)
        _p(c,str(i+1),x+7,y-5,w-12,font="NumBold",color=accent,size=11,leading=14,bottom=y-45)
        _p(c,f"×{count}",x+7,y-20,w-12,size=10,leading=13,bottom=y-45)
        _box(c,x+7,y-40,w-14,4,"#4b6870",radius=2)
        if count:
            _box(c,x+7,y-40,(w-14)*count/max(1,*facts.counts),4,accent,radius=2)
    y -= 59
    _p(c, "Матрица показывает частоты, а не измеряет способности. Число сознания вычисляется исключительно из дня рождения.", X, y, size=10.5, leading=15, color=SOFT)
    c.showPage()

    chapters = (
        ("Внутреннее устройство", "Мотивы · внутренние противоречия · личные ориентиры"),
        ("Сила в проявлении", "Ресурсы образа · зрелое проявление · практическая проверка"),
        ("Тень и точки напряжения", "Привычные реакции · внутренние конфликты · выход из повторения"),
        ("Отношения и границы", "Близость · уважение · разговоры о сложном"),
        ("Работа и материальная реализация", "Интересы · ответственность · финансовые решения"),
        ("Цикл развития", "Символическая последовательность · практические шаги"),
        ("Жизненная ситуация", "Пример · альтернативные взгляды · действие"),
        ("Самонаблюдение", "Вопросы к себе · сверка с реальным опытом"),
    )
    for index, (heading, sub) in enumerate(chapters):
        page = index+2
        _header(c, page, editorial.number, accent, heading, total)
        y = _heading(c, heading, sub, accent)
        if index == 5:
            cycle = "  →  ".join(f"{n} · {label}" for n,label in editorial.cycle)
            y = _p(c, cycle, X, y, font="NumBold", size=11.2, leading=16, color=accent)-14
        title, body = editorial.sections[index]
        if title != translate(heading,_LOCALE.get()):
            y = _p(c,title,X,y,font="NumBold",size=12.5,leading=18,color=accent)-9
        # Text stays readable and complete; paragraph boundaries are preserved.
        y = _p(c,body,X,y,size=12,leading=18.2,bottom=64)-18
        if index == 5 and y > 175:
            cell = (CW-26)/3
            for j,(n,label) in enumerate(editorial.cycle):
                xx = X+j*(cell+13)
                _box(c,xx,y-74,cell,74,"#25323b",LINE,8)
                _p(c,str(n),xx+9,y-7,cell-18,size=15,leading=19,font="NumBold",color=accent,bottom=y-73)
                _p(c,label,xx+9,y-29,cell-18,size=9.8,leading=13,bottom=y-73)
                if j < 2:
                    _line(c,xx+cell+2,y-36,xx+cell+11,y-36,accent,1.3)
        if index in (1, 2, 3, 4, 6, 7):
            labels = {1:("Ориентир силы",0),2:("Признак напряжения",1),
                      3:("Когда помогает",3),4:("Когда мешает",4),
                      6:("Следующий шаг",5),7:("Точка роста",2)}
            label, v = labels[index]
            if y > 163:
                _card(c,label,editorial.visual[v],y,accent,78)
        c.showPage()

    _header(c, 10, editorial.number, accent, "Применение", total)
    y = _heading(c, "Портрет в жизни", "Три самостоятельных примера и личная практика", accent)
    for title, body in context_cases:
        y = _p(c,title,X,y,font="NumBold",size=13,leading=18,color=accent)-6
        y = _p(c,body,X,y,size=11.6,leading=17,bottom=64)-17
    if y > 200:
        y = _p(c,"Неделя наблюдений",X,y,font="NumBold",size=12,leading=17,color=accent)-7
        y = _p(c,"Выбери один обратимый шаг и каждый день отмечай факт, действие и результат. Не оценивай себя по числу.",X,y,size=10.8,leading=15)-10
        for i in range(1,8):
            if y < 84:
                break
            _p(c,f"{i:02d}",X,y,34,font="NumBold",size=9,leading=12,color=accent)
            _line(c,X+34,y-12,W-X,y-12)
            y -= 20
    c.showPage()
    if matrix_detail:
        for page, items in ((11, matrix_detail[:4]), (12, matrix_detail[4:])):
            _header(c, page, editorial.number, accent, "Психоматрица", total)
            sub = ("Девять ячеек · смысл, повторения и вопросы к себе"
                   if page == 11 else "Продолжение · жизненные ориентиры без оценок")
            y = _heading(c, "Расшифровка психоматрицы", sub, accent)
            # The exact 3×3 square is visible beside the comments on both pages.
            rail = 112
            side = 32
            for i, n in enumerate((1,4,7,2,5,8,3,6,9)):
                xx, yy = X+(i%3)*side, y-(i//3)*side
                count = facts.counts[n-1]
                active = any(v["number"] == n for v in items)
                _box(c, xx, yy-side+2, side-2, side-2,
                     "#28494c" if active else "#202d36", accent if active else LINE, 4)
                _p(c, str(n), xx+4, yy-3, side-8, font="NumBold", size=10,
                   leading=12, color=accent, bottom=yy-side+2)
                _p(c, f"×{count}", xx+4, yy-17, side-8, size=9, leading=11,
                   bottom=yy-side+2)
            _p(c, "Квадрат 3 × 3", X, y-104, rail-10, font="NumBold",
               size=10, leading=14, color=accent)
            side_y = _p(c, "Выделены ячейки этой страницы. × — число повторений, не баллы.",
                        X, y-125, rail-10, size=9, leading=12, color=SOFT)-12
            _p(c, "Рабочие числа: " + " · ".join(map(str, facts.working)), X, side_y,
               rail-10, size=9, leading=12, color=SOFT)
            x = X+rail
            width = CW-rail
            if page == 11:
                y = _p(c, "Цифры даты рождения и четырёх рабочих чисел считаются вместе; нули пропускаются.",
                       x, y, width, size=10, leading=13, color=SOFT)-15
            for item in items:
                num, count = item["number"], item["count"]
                y = _p(c, f"{num} ×{count}  ·  {item['title']}", x, y, width,
                       font="NumBold", size=11.7, leading=15.5, color=accent)-5
                y = _p(c, item["meaning"], x, y, width, size=10, leading=13.6)-5
                y = _p(c, item["reflection"], x, y, width, size=10, leading=13.6)-12
                _line(c, x, y+4, W-X, y+4)
                y -= 7
            if page == 12 and y > 125:
                _p(c, "Пустая ячейка не означает отсутствие способности; повторения не подтверждают особый талант. Сопоставляй вопросы с опытом.",
                   x, y, width, size=10, leading=13.6, color=SOFT)
            c.showPage()
    if social:
        _social_appendix(c, social, editorial.number, accent, base_total+1, total)
    if patterns:
        _patterns_appendix(c,facts,patterns,accent,base_total+1+(5 if social else 0),total)
    if pair:
        from numerology_bot.paired_report import render_pair_pages
        if pair["first"]["number"] != facts.number:
            raise ValueError("pair appendix primary archetype mismatch")
        render_pair_pages(c,pair,start=base_total+1+(5 if social else 0)+(5 if patterns else 0),total=total,accent=accent)
    if observations or first_step or portal_url:
        _voluntary_recap(c,facts,accent,total,total,observations,first_step,portal_url)
    c.save()
    return out.getvalue()
