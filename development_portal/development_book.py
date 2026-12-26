"""On-demand private development book. No persistent PDF or network calls."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from flask import Response, abort, g, redirect, render_template, request, url_for
from numerology_bot.extended_pdf import _fonts
from personality_lab import BY_KEY, DOMAINS, today
from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor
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
from scientific_profile import INTERESTS, TRAITS, VALUES

SECTIONS = {
    "profile":"Пять черт и личные предпочтения",
    "checkins":"Оценки восьми сфер и динамика",
    "experiments":"Мои эксперименты и наблюдения",
    "decisions":"Мои собственные выводы (текст)",
}
PAPER=HexColor("#f5eedf")
INK=HexColor("#312a24")
ACCENT=HexColor("#395e59")
GOLD=HexColor("#a58b5b")
LINE=HexColor("#cec0a6")


def selected_data(conn, uid, sections, start, end):
    """Strict owner and date filters; only requested sections are read."""
    result={}
    period=(uid,start.isoformat(),end.isoformat())
    zone=ZoneInfo("Europe/Kyiv")
    begin=datetime.combine(start,datetime.min.time(),zone).astimezone(UTC).isoformat()
    finish=datetime.combine(end+timedelta(days=1),datetime.min.time(),zone).astimezone(UTC).isoformat()
    timestamp_period=(uid,begin,finish)
    def local_day(value):
        dt=datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt=dt.replace(tzinfo=UTC)
        return dt.astimezone(zone).date().isoformat()
    if "profile" in sections:
        history=[{**dict(r),"completed":local_day(r["completed"]),"score":json.loads(r["scores"])} for r in conn.execute(
            "SELECT completed,locale,version,scores FROM profile_ipip WHERE user_id=? AND julianday(completed)>=julianday(?) "
            "AND julianday(completed)<julianday(?) ORDER BY completed", timestamp_period)]
        pref = conn.execute("SELECT interests,values_json,note,updated FROM profile_preferences "
                            "WHERE user_id=? AND julianday(updated)>=julianday(?) AND julianday(updated)<julianday(?)",timestamp_period).fetchone()
        result["profile"]=(history,dict(pref) if pref else None)
    if "checkins" in sections:
        result["checkins"]=[dict(r) for r in conn.execute(
            "SELECT day,domain,value FROM personality_checkin WHERE user_id=? AND day BETWEEN ? AND ? "
            "ORDER BY day,domain",period)]
    if "experiments" in sections:
        result["experiments"]=[dict(r) for r in conn.execute(
            "SELECT domain,planned_day,step,status,observation FROM personality_experiment WHERE user_id=? "
            "AND planned_day BETWEEN ? AND ? ORDER BY planned_day,id",period)]
    if "decisions" in sections:
        result["decisions"]=[{"day":local_day(r["updated"]),"decision":r["decision"]} for r in conn.execute(
            "SELECT updated,decision FROM reflection_entry WHERE user_id=? "
            "AND status='closed' AND decision<>'' AND julianday(updated)>=julianday(?) "
            "AND julianday(updated)<julianday(?) ORDER BY updated",timestamp_period)]
    return result


def render_book(data, start, end):
    _fonts()
    out=BytesIO()
    doc=SimpleDocTemplate(out,pagesize=A4,rightMargin=48,leftMargin=48,topMargin=68,bottomMargin=58,
                          title="Numerology — личная книга развития",author="Numerology")
    body=ParagraphStyle("body",fontName="NumBody",fontSize=11,leading=17,textColor=INK,spaceAfter=9)
    title=ParagraphStyle("title",fontName="NumDisplay",fontSize=30,leading=38,textColor=INK,spaceAfter=16)
    h2=ParagraphStyle("h2",fontName="NumDisplay",fontSize=19,leading=26,textColor=ACCENT,spaceAfter=10,
                      spaceBefore=14,keepWithNext=True)
    meta=ParagraphStyle("meta",fontName="NumBody",fontSize=8.5,leading=13,textColor=ACCENT,spaceAfter=10)
    def p(text, style=body):
        return Paragraph(escape(str(text)).replace("\n","<br/>"),style)
    story=[]
    def add(text,style=body):
        story.append(p(text,style))
    def chapter(name):
        story.append(PageBreak())
        add(name,title)
    def table(rows,widths):
        tab=Table([[p(value,meta) for value in row] for row in rows],colWidths=widths,repeatRows=1,hAlign="LEFT")
        tab.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),HexColor("#e4d9c4")),
                                 ("LINEBELOW",(0,0),(-1,0),.7,GOLD),
                                 ("ROWBACKGROUNDS",(0,1),(-1,-1),[HexColor("#f0e8d8"),PAPER]),
                                 ("VALIGN",(0,0),(-1,-1),"TOP"),
                                 ("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        story.append(tab)
    def page(canvas,document):
        w,h=A4
        canvas.saveState()
        canvas.setFillColor(PAPER);canvas.rect(0,0,w,h,fill=1,stroke=0)
        canvas.setStrokeColor(GOLD)
        for inset in (20,25):
            canvas.rect(inset,inset,w-2*inset,h-2*inset,stroke=1,fill=0)
        canvas.setFont("NumBold",9);canvas.setFillColor(ACCENT)
        canvas.drawString(48,h-43,"NUMEROLOGY  /  LIBER VITAE")
        canvas.setFont("NumBody",8)
        canvas.drawString(48,38,"Личная книга · Самоотчёты, не диагноз и не прогноз")
        canvas.drawRightString(w-48,38,f"{document.page:02d}")
        canvas.restoreState()
    story.append(Spacer(1,78))
    drawing=Drawing(490,160)
    for radius in (65,50,37):
        drawing.add(Circle(245,80,radius,strokeColor=GOLD,fillColor=None,strokeWidth=.7))
    for x,y in ((245,15),(245,145),(180,80),(310,80),(199,34),(291,126),(199,126),(291,34)):
        drawing.add(Line(245,80,x,y,strokeColor=LINE,strokeWidth=.8))
        drawing.add(Circle(x,y,2.5,fillColor=ACCENT,strokeColor=None))
    drawing.add(Circle(245,80,8,fillColor=ACCENT,strokeColor=GOLD))
    story.append(drawing)
    add("Личная книга развития",title)
    add("Мой путь · Наблюдения · Собственные решения",h2)
    add(f"Период: {start:%d.%m.%Y} — {end:%d.%m.%Y}",meta)
    add("Эта книга собирает только выбранные сохранённые сведения. Она не оценивает ценность личности, не выводит психологический диагноз и не подменяет решения человека. При новой выгрузке появятся актуальные записи.")
    add("Содержание",h2)
    for key, label in SECTIONS.items():
        if key in data:
            add("◇  "+label,meta)
    if "profile" in data:
        chapter("Мой психологический профиль")
        history,pref=data["profile"]
        add("IPIP: суммы пяти шкал от 10 до 50. Не проценты, не сравнение с нормой и не измерение IQ. RU и EN не объединяются.")
        if history:
            last=history[-1]
            add(f"Последняя запись: {last['completed'][:10]} · {last['locale'].upper()}",meta)
            graph=Drawing(490,182)
            for i,(trait,_,_) in enumerate(TRAITS):
                y=155-i*31
                graph.add(String(0,y+3,trait,fontName="NumBody",fontSize=9,fillColor=INK))
                graph.add(Rect(190,y,240,12,fillColor=HexColor("#e6dcc8"),strokeColor=None))
                graph.add(Rect(190,y,240*(last["score"][i]-10)/40,12,fillColor=ACCENT,strokeColor=None))
                graph.add(String(440,y+2,str(last["score"][i])+"/50",fontName="NumBold",fontSize=9,fillColor=INK))
            story.append(graph)
            add("История завершённых измерений",h2)
            table([["Дата / язык","Э","Д","С","У","И"]]+[[r["completed"][:10]+" / "+r["locale"].upper(),*r["score"]] for r in history],
                  [185,60,60,60,60,60])
            add("Э — экстраверсия; Д — доброжелательность; С — добросовестность; У — эмоциональная устойчивость; И — интеллект/воображение. Источник: "+ "https://ipip.ori.org/New_IPIP-50-item-scale.htm",meta)
        else:
            add("Нет завершённых измерений за выбранный период.")
        add("Интересы и ценности",h2)
        if pref:
            add("Интересы: "+(", ".join(INTERESTS[k] for k in json.loads(pref["interests"])) or "не выбраны"))
            add("Ценности: "+(", ".join(VALUES[k] for k in json.loads(pref["values_json"])) or "не выбраны"))
            if pref["note"]:
                add(pref["note"])
        else:
            add("Нет сохранённых предпочтений, обновлённых в этот период.")
    if "checkins" in data:
        chapter("Восемь сфер моей жизни")
        rows=data["checkins"]
        add("Каждая точка — сохранённая самооценка 0–10, без заполнения пропусков. Динамика не доказывает причину изменения.")
        if not rows:
            add("Нет отметок за выбранный период.")
        else:
            graph=Drawing(490,448)
            span=max(1,(end-start).days)
            for i,domain in enumerate(DOMAINS):
                y=420-i*54
                series=[r for r in rows if r["domain"]==domain.key]
                graph.add(String(0,y+10,domain.label,fontName="NumBody",fontSize=9,fillColor=INK))
                graph.add(Line(184,y-23,480,y-23,strokeColor=LINE,strokeWidth=.5))
                graph.add(Line(184,y+11,480,y+11,strokeColor=LINE,strokeWidth=.5))
                for row in series:
                    x=184+296*(date.fromisoformat(row["day"])-start).days/span
                    py=y-23+34*row["value"]/10
                    graph.add(Circle(x,py,2,fillColor=ACCENT,strokeColor=None))
                text=f"{series[-1]['value']}/10 · {len(series)} отм." if series else "Нет данных"
                graph.add(String(0,y-8,text,fontName="NumBold",fontSize=8,fillColor=ACCENT))
            story.append(graph)
            add(f"Ось времени: {start:%d.%m.%Y} — {end:%d.%m.%Y}; верхняя линия — 10, нижняя — 0.",meta)
    if "experiments" in data:
        chapter("Мои эксперименты")
        add("Только мои записи и выбранные статусы, без вывода о причине изменений.")
        status={"planned":"В планах","tried":"Попробовал","skipped":"Пропустил"}
        for row in data["experiments"]:
            add(f"{row['planned_day']} · {BY_KEY[row['domain']].label} · {status[row['status']]}",h2)
            add(row["step"])
            if row["observation"]:
                add(row["observation"])
        if not data["experiments"]:
            add("Нет экспериментов в выбранные даты.")
    if "decisions" in data:
        chapter("К чему я пришёл")
        add("Только написанные мной собственные выводы. Исходные ситуации, заголовки, комментарии консультанта и черновики не включены.")
        for row in data["decisions"]:
            add(row["day"],h2)
            add(row["decision"])
        if not data["decisions"]:
            add("Нет сохранённых выводов в выбранный период.")
    doc.build(story,onFirstPage=page,onLaterPages=page)
    return out.getvalue()


def register(app, db):
    @app.route("/cabinet/development-book",methods=["GET","POST"])
    def development_book():
        if not g.user:
            return redirect(url_for("login"))
        if request.method=="POST":
            if request.form.get("consent")!="1":
                abort(400)
            sections=request.form.getlist("section")
            if not sections or len(set(sections))!=len(sections) or not set(sections)<=set(SECTIONS):
                abort(400)
            days=request.form.get("days",type=int)
            if days not in {30,90,365}:
                abort(400)
            end=today()
            start=end-timedelta(days=days-1)
            data=selected_data(db(),g.user["id"],sections,start,end)
            pdf=render_book(data,start,end)
            return Response(pdf,mimetype="application/pdf",headers={"Content-Disposition":
                            "attachment; filename=Numerology-development-book.pdf","Cache-Control":"no-store"})
        return render_template("development_book.html",sections=SECTIONS)
