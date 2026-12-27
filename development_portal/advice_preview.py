"""Owner/editor-only preview of a not-yet-published daily advice catalogue."""
from datetime import date, datetime, UTC
import os
import json

from flask import abort, redirect, render_template, request, url_for
from numerology_admin import admin_role, can_edit_knowledge
from advice_open_sources import SourcePreview, ONET_DOC, ONET_LICENSE, ESCO_DOC, WIKI_DOC, FDC_DOC
from numerology_bot.daily_advice import (
    DOMAIN_LABELS, DOMAINS, PATH, load_draft, pool, preview_daily,
)


def register(app, db):
    sources = app.config.get("ADVICE_SOURCE_PREVIEW") or SourcePreview()
    @app.get("/admin/advice-preview")
    def advice_preview():
        if not can_edit_knowledge(db):
            abort(404)
        try:
            number=int(request.args.get("number","8"))
            if not 1<=number<=9:
                raise ValueError
            day=date.fromisoformat(request.args.get("day",datetime.now(UTC).date().isoformat()))
            if not 2000<=day.year<=2100:
                raise ValueError
        except (ValueError,TypeError):
            abort(400)
        profile=json.loads(PATH.read_text(encoding="utf-8"))["profiles"][str(number)]
        cards=pool(number)
        groups=[(key,DOMAIN_LABELS[key],[card for card in cards if card.domain==key]) for key in DOMAINS]
        return render_template("advice_preview.html",number=number,day=day,profile=profile,
                               groups=groups,today_card=preview_daily(number,day),
                               total=len(load_draft()),cycle=len(cards),labels=DOMAIN_LABELS,
                               can_manage_delivery=admin_role(db)=="owner")


    @app.route("/admin/advice-sources",methods=["GET","POST"])
    def advice_sources_page():
        if not can_edit_knowledge(db):
            abort(404)
        try:
            number=int(request.args.get("number","8"))
            if not 1<=number<=9:
                raise ValueError
        except (ValueError,TypeError):
            abort(400)
        # Fixed public source queries only; no user birth date, email or other private data.
        if request.method=="POST":
            if request.form.get("action")!="refresh":
                abort(400)
            sources.refresh(number,food_key=os.getenv("NUMEROLOGY_FDC_API_KEY"))
            return redirect(url_for("advice_sources_page",number=number),303)
        data=sources.overview(number,datetime.now(UTC).date())
        return render_template("advice_sources.html",number=number,data=data,
                               food_enabled=bool(os.getenv("NUMEROLOGY_FDC_API_KEY")),
                               onet_doc=ONET_DOC,onet_license=ONET_LICENSE,
                               esco_doc=ESCO_DOC,wiki_doc=WIKI_DOC,fdc_doc=FDC_DOC)
