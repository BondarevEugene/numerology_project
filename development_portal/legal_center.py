"""Public, read-only legal center backed by the same content as its PDF downloads."""

from functools import lru_cache
from html import escape
from io import BytesIO
from urllib.parse import urljoin

from flask import (
    abort,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from legal_content import DOCS, LANGUAGES, REVISION, SOURCE_LABELS, SOURCE_URLS, UI
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ORIGIN = "https://numerologyportal-production.up.railway.app"
PUBLIC_ENDPOINTS = {"legal_index", "legal_document", "legal_pdf", "legal_alias_terms",
                    "legal_alias_privacy", "legal_alias_cookies", "legal_alias_offer", "legal_alias_refund",
                    "legacy_privacy_pdf", "legacy_terms_pdf"}


def locale():
    value = request.args.get("lang", "uk")
    return value if value in LANGUAGES else "uk"


@lru_cache(maxsize=21)
def pdf_bytes(lang, slug):
    """Render the fixed, versioned notices without fetching external assets."""
    from numerology_bot.extended_pdf import _fonts

    _fonts()
    ui, data = UI[lang], DOCS[lang][slug]
    ink, accent, muted = map(colors.HexColor, ("#203039", "#315c59", "#455b65"))
    styles = {
        "title": ParagraphStyle("Title", fontName="NumBold", fontSize=23, leading=29,
                                textColor=ink, spaceAfter=12),
        "summary": ParagraphStyle("Summary", fontName="NumBody", fontSize=11, leading=16,
                                  textColor=muted, spaceAfter=8),
        "notice": ParagraphStyle("Notice", fontName="NumBody", fontSize=10, leading=15,
                                 textColor=ink, backColor=colors.HexColor("#e9eeed"),
                                 borderPadding=9, spaceAfter=16),
        "heading": ParagraphStyle("Heading", fontName="NumBold", fontSize=12, leading=17,
                                  textColor=accent, spaceBefore=11, spaceAfter=5,
                                  keepWithNext=True),
        "body": ParagraphStyle("Body", fontName="NumBody", fontSize=10.5, leading=15.7,
                               textColor=ink, alignment=TA_LEFT, spaceAfter=6),
        "link": ParagraphStyle("Link", fontName="NumBody", fontSize=9, leading=13,
                               textColor=accent, spaceAfter=4),
    }
    story = [
        Paragraph(escape(data["title"]), styles["title"]),
        Paragraph(escape(data["summary"]), styles["summary"]),
        Paragraph(escape(f'{ui["revision"]}: {REVISION}'), styles["summary"]),
        Paragraph(escape(ui["status"] + ". " + ui["notice"]), styles["notice"]),
    ]
    for title, body in data["sections"]:
        story.extend([Paragraph(escape(title), styles["heading"]),
                      Paragraph(escape(body), styles["body"])])
    if data["links"] or data["sources"]:
        story.append(Spacer(1, 3 * mm))
    for title, path in data["links"]:
        href = urljoin(ORIGIN, path)
        story.append(Paragraph(f'<link href="{escape(href, quote=True)}">{escape(title)}</link>',
                               styles["link"]))
    if data["sources"]:
        story.append(Paragraph(escape(ui["sources"]), styles["heading"]))
        for key in data["sources"]:
            story.append(Paragraph(
                f'<link href="{escape(SOURCE_URLS[key], quote=True)}">{escape(SOURCE_LABELS[lang][key])}</link>',
                styles["link"]))
    out = BytesIO()
    width, height = A4
    doc = SimpleDocTemplate(out, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
                            topMargin=23 * mm, bottomMargin=20 * mm,
                            title=data["title"], author="Numerology", subject=REVISION)

    def page(canvas, template):
        canvas.setStrokeColor(accent)
        canvas.setLineWidth(0.65)
        canvas.line(18 * mm, height - 16 * mm, width - 18 * mm, height - 16 * mm)
        canvas.line(18 * mm, 15 * mm, width - 18 * mm, 15 * mm)
        canvas.setFont("NumBold", 9)
        canvas.setFillColor(accent)
        canvas.drawString(18 * mm, height - 12.5 * mm, "NUMEROLOGY  /  LEGAL")
        canvas.setFont("NumBody", 8)
        canvas.setFillColor(muted)
        canvas.drawString(18 * mm, 10.5 * mm, REVISION + "  |  " + LANGUAGES[lang])
        canvas.drawRightString(width - 18 * mm, 10.5 * mm, str(template.page))

    doc.build(story, onFirstPage=page, onLaterPages=page)
    return out.getvalue()


def register(app):
    def view(slug=None):
        lang = locale()
        if slug is not None and slug not in DOCS[lang]:
            abort(404)
        response = make_response(render_template(
            "legal_center.html", lang=lang, languages=LANGUAGES, ui=UI[lang],
            docs=DOCS[lang], slug=slug, doc=DOCS[lang].get(slug),
            revision=REVISION, source_labels=SOURCE_LABELS[lang], source_urls=SOURCE_URLS,
        ))
        response.headers["Content-Language"] = lang
        return response

    @app.get("/legal")
    def legal_index():
        return view()

    @app.get("/legal/<slug>")
    def legal_document(slug):
        if slug == "offer":
            return redirect(url_for("legal_document", slug="payments", lang=locale()))
        return view(slug)

    @app.get("/legal/<lang>/<slug>.pdf")
    def legal_pdf(lang, slug):
        if lang not in LANGUAGES or slug not in DOCS[lang]:
            abort(404)
        response = send_file(BytesIO(pdf_bytes(lang, slug)), mimetype="application/pdf",
                             as_attachment=True, download_name=f"Numerology-{slug}-{lang}-{REVISION[:10]}.pdf",
                             max_age=0)
        response.headers["Content-Language"] = lang
        return response

    aliases = {
        "/terms": "terms", "/privacy": "privacy", "/cookies": "cookies",
        "/offer": "payments", "/refund": "payments",
    }
    for path, slug in aliases.items():
        app.add_url_rule(
            path, endpoint="legal_alias_" + path.strip("/"),
            view_func=lambda selected=slug: redirect(
                url_for("legal_document", slug=selected, lang=locale())), methods=["GET"],
        )

    @app.get("/docs/privacy_policy.pdf")
    def legacy_privacy_pdf():
        return redirect(url_for("legal_pdf", lang=locale(), slug="privacy"))

    @app.get("/docs/user_agreement.pdf")
    def legacy_terms_pdf():
        return redirect(url_for("legal_pdf", lang=locale(), slug="terms"))
