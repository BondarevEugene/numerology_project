"""Owner/editor-only preview of a not-yet-published daily advice catalogue."""
from datetime import date, datetime, UTC
import json

from flask import abort, render_template, request
from numerology_admin import admin_role, can_edit_knowledge
from numerology_bot.daily_advice import (
    DOMAIN_LABELS, DOMAINS, PATH, load_draft, pool, preview_daily,
)


def register(app, db):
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
