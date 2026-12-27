"""Isolated Genesis HR v8.2 recovery entry point. No database or mail is used."""
import re
from datetime import date
from io import BytesIO
from pathlib import Path
from textwrap import wrap

from compatibility_logic import calculate_pair_compatibility
from content import ARCHETYPE_EXTRAS, ARCHETYPES
from data import ARCHETYPE_EXTRAS as SYMBOLS
from flask import Flask, render_template, request, send_file
from mind_logic import calculate_full_matrix_logic, sum_digits
from pythagoras.analyser import PersonalityAdvancedAnalyser
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parent
NOTICE = ("Нумерологическая интерпретация для саморефлексии. Это не психологический тест, "
          "не прогноз и не оценка здоровья, профессии или отношений.")
app = Flask(__name__, static_folder=str(ROOT / "static"), template_folder=str(ROOT / "templates"))
app.config["MAX_CONTENT_LENGTH"] = 4096
pdfmetrics.registerFont(TTFont("GenesisText", str(ROOT / "static/fonts/DejaVuSans.ttf")))


def parse_birth(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError
    birth = date.fromisoformat(value)
    if birth.year < 1900 or birth > date.today():
        raise ValueError
    return birth


def make_report(birth, partner=None, *, day_only=False):
    day, month, year = birth.day, birth.month, birth.year
    matrix, *_ = calculate_full_matrix_logic(day, month, year)
    # The legacy calculator emits a dash for an empty cell. The analyzer expects digits only.
    matrix = {k: value if value != "-" else "" for k, value in matrix.items()}
    number = str(sum_digits(day if day_only else day + month + year))
    edition = ARCHETYPES[number]
    extra = ARCHETYPE_EXTRAS.get(number, {})
    advanced = PersonalityAdvancedAnalyser(matrix).get_full_analysis()
    return {
        "birth": birth.strftime("%d.%m.%Y"),
        "number": number,
        "title": edition["title"].strip("᚛᚜ "),
        "text": edition["full_text"].strip(),
        "planet": extra.get("planet", "—"),
        "element": extra.get("element", "—"),
        "arcane": SYMBOLS.get(number, {}).get("arcane"),
        "jobs": extra.get("jobs", []),
        "vector": extra.get("description", ""),
        "matrix": matrix,
        "advanced": advanced,
        # The archived implementation returned the same 85% for every pair.
        # Recover the actual symbolic number only; never display that placeholder.
        "pair": calculate_pair_compatibility(birth, partner)["arcane"] if partner else None,
    }


def make_pdf(report, *, public=False):
    output = BytesIO()
    canvas = Canvas(output, pagesize=A4, pageCompression=1)
    canvas.setTitle("Numerology · Краткий портрет" if public else "Genesis HR v8.2 PRO")
    canvas.setAuthor("Yevhenii Bondariev" if public else "Genesis HR")
    _width, height = A4
    y = height - 50
    page_number = 0

    def page_frame():
        nonlocal page_number
        if not public:
            return
        page_number += 1
        canvas.setFillColor(HexColor("#182128"))
        canvas.rect(0, 0, _width, height, fill=1, stroke=0)
        canvas.setStrokeColor(HexColor("#4e626b"))
        canvas.line(44, 38, _width - 44, 38)
        canvas.line(44, height - 30, _width - 44, height - 30)
        canvas.setStrokeColor(HexColor("#c7a477"))
        canvas.line(27, 49, 27, height - 42)
        canvas.setFillColor(HexColor("#e3bf85"))
        canvas.setFont("GenesisText", 9)
        canvas.drawRightString(_width - 44, 23, f"{page_number:02d}")

    page_frame()

    def line(text, size=11):
        nonlocal y
        if y < 54:
            canvas.showPage()
            page_frame()
            y = height - 50
        if public:
            canvas.setFillColor(HexColor("#e3bf85" if size >= 13 else "#f3eee6"))
        else:
            canvas.setFillColorRGB(0.16, 0.13, 0.09)
        canvas.setFont("GenesisText", size)
        canvas.drawString(44, y, text)
        y -= 18

    line("NUMEROLOGY   /   SHORT EDITION" if public else "GENESIS HR   /   v8.2 PRO", 16)
    line("Нумерологический отчёт", 14)
    line(f"Дата: {report['birth']} · Архетип: {report['number']}")
    for part in wrap(NOTICE, 77):
        line(part, 10)
    y -= 10
    line("Психоматрица", 14)
    for row in ("147", "258", "369"):
        line("      |      ".join(report["matrix"][key] or "—" for key in row))
    if report["pair"] is not None:
        line(f"Символический аркан пары: {report['pair']}")
    y -= 10
    line(report["title"], 13)
    for paragraph in report["text"].splitlines():
        for part in wrap(paragraph.replace("**", "").lstrip("# "), 74) or [""]:
            line(part)
    canvas.save()
    output.seek(0)
    return output


@app.after_request
def privacy(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response


@app.get("/healthz")
def health():
    return {"status": "ok", "service": "genesis-hr-v82"}


@app.route("/", methods=["GET", "POST"])
def index():
    report = None
    error = None
    birth_value = partner_value = ""
    if request.method == "POST":
        birth_value = request.form.get("birth", "")
        partner_value = request.form.get("partner", "")
        try:
            birth = parse_birth(birth_value)
            partner = parse_birth(partner_value) if partner_value else None
        except ValueError:
            error = "Проверь обе даты: не раньше 1900 года и не позже сегодняшнего дня."
        else:
            report = make_report(birth, partner, day_only=request.script_root == "/numerology")
            if request.form.get("action") == "pdf":
                return send_file(make_pdf(report, public=request.script_root == "/numerology"), mimetype="application/pdf",
                                 as_attachment=True, download_name="Numerology-short-report.pdf" if request.script_root == "/numerology" else "genesis-hr-report.pdf")
    return render_template(
        "hr_v82.html", report=report, error=error, notice=NOTICE,
        birth=birth_value, partner=partner_value, today=date.today().isoformat(),
    ), 400 if error else 200
