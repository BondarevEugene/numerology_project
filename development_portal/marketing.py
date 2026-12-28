"""Private aggregate web acquisition and verified entitlement-payment reporting."""
import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from flask import abort, jsonify, request

from commerce import bearer

KYIV = ZoneInfo("Europe/Kyiv")
CHANNELS = frozenset({"instagram", "facebook", "telegram", "google", "other",
                      "threads", "email", "partner"})
CAMPAIGN_CAP = 100
SLUG = re.compile(r"num-[0-9a-f]{16}", re.ASCII)
SCHEMA = """
CREATE TABLE IF NOT EXISTS num_marketing_registration_daily (
    day TEXT PRIMARY KEY,
    registrations INTEGER NOT NULL CHECK(registrations >= 0)
);
CREATE TABLE IF NOT EXISTS num_marketing_registration_epoch (
    id INTEGER PRIMARY KEY CHECK(id=1),
    active_from INTEGER NOT NULL
);
INSERT OR IGNORE INTO num_marketing_registration_epoch
    VALUES (1, CAST(strftime('%s','now') AS INTEGER));
CREATE TABLE IF NOT EXISTS num_marketing_campaign (
    code TEXT PRIMARY KEY, channel TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS num_marketing_campaign_daily (
    day TEXT NOT NULL, code TEXT NOT NULL REFERENCES num_marketing_campaign(code),
    registrations INTEGER NOT NULL CHECK(registrations >= 0),
    PRIMARY KEY(day,code)
);
CREATE TABLE IF NOT EXISTS num_marketing_acquisition (
    user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
    code TEXT NOT NULL REFERENCES num_marketing_campaign(code),
    consent_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS num_marketing_order_created
    ON num_commerce_order(created) WHERE sandbox=0;
CREATE INDEX IF NOT EXISTS num_marketing_order_paid
    ON num_commerce_order(paid_at) WHERE sandbox=0;
"""

# Fixed machine-readable reasons, never arbitrary database strings.
NOTES = (
    "registrations_portal_signup_events_only",
    "campaign_starts_opt_in_signups",
    "campaign_actions_not_measured",
    "first_registration_campaign_only",
    "campaign_codes_not_independent_ad_verification",
    "orders_created_non_test",
    "paid_orders_by_payment_date",
    "verified_current_entitlements_only",
    "refunds_duplicates_excluded",
    "telegram_stars_not_in_portal",
    "withdrawn_mapping_sales_unattributed",
)


def signup_campaign(fields):
    """Only opaque campaign codes, never descriptive text or ad/user IDs."""
    if any(len(fields.getlist(key)) != 1 for key in ("utm_source", "utm_campaign")):
        return None
    channel, slug = fields["utm_source"], fields["utm_campaign"]
    if channel not in CHANNELS or not SLUG.fullmatch(slug):
        return None
    return {"source": channel, "slug": slug, "code": f"{channel}--{slug}"}


def record_registration(conn, uid, campaign=None, *, now=None):
    """Increment once on successful signup, inside the account transaction.

    Daily totals carry no identity. Associate an account only if the registrant
    explicitly opted in. Existing accounts/logins never change attribution.
    """
    current = now or datetime.now(UTC)
    day = current.astimezone(KYIV).date().isoformat()
    conn.execute(
        "INSERT INTO num_marketing_registration_daily(day,registrations) VALUES(?,1) "
        "ON CONFLICT(day) DO UPDATE SET registrations=registrations+1",
        (day,),
    )
    if campaign is None:
        return
    # The account insert already holds the SQLite write lock. Unknown codes
    # cannot exceed the bounded registry or prevent a valid signup.
    code = campaign["code"]
    if not conn.execute("SELECT 1 FROM num_marketing_campaign WHERE code=?", (code,)).fetchone():
        if conn.execute("SELECT COUNT(*) FROM num_marketing_campaign").fetchone()[0] >= CAMPAIGN_CAP:
            return
        conn.execute("INSERT INTO num_marketing_campaign VALUES(?,?)", (code, campaign["source"]))
    conn.execute(
        "INSERT INTO num_marketing_acquisition VALUES(?,?,?)", (uid, code, int(current.timestamp()))
    )
    conn.execute(
        "INSERT INTO num_marketing_campaign_daily(day,code,registrations) VALUES(?,?,1) "
        "ON CONFLICT(day,code) DO UPDATE SET registrations=registrations+1",
        (day, code),
    )


def parse_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Invalid date")
    return date.fromisoformat(value)


def period(args, now):
    if set(args) != {"from_day", "through_day"} or any(
        len(args.getlist(key)) != 1 for key in args
    ):
        abort(400, description="Provide from_day and through_day exactly once")
    try:
        first, last = (parse_day(args[key]) for key in ("from_day", "through_day"))
        if not 0 <= (last - first).days < 90 or last > now.astimezone(KYIV).date():
            raise ValueError("Invalid period")
        start = int(datetime.combine(first, time.min, KYIV).timestamp())
        end = int(datetime.combine(last + timedelta(days=1), time.min, KYIV).timestamp())
        # Integer ledger timestamps represent completed event seconds. Include
        # the current second, never a timestamp after the report clock.
        end = min(end, int(now.timestamp()) + 1)
    except (ValueError, OverflowError, OSError):
        abort(400, description="Select at most 90 inclusive Kyiv dates, ending today or earlier")
    return first, last, start, end


PAID_FILTER = (
    "o.sandbox=0 AND o.state='approved' AND o.provider_status='Approved' "
    "AND o.reason_code='1100' AND o.paid_at>=? AND o.paid_at<? "
    "AND EXISTS (SELECT 1 FROM num_commerce_entitlement e "
    "WHERE e.reference=o.reference AND e.user_id=o.user_id)"
)


def aggregate(conn, first, last, start, end, now):
    # Caller opens a read transaction so registration and payment snapshots
    # reconcile even if checkout, refund or consent withdrawal is concurrent.
    days = (first.isoformat(), last.isoformat())
    registration_total = conn.execute(
        "SELECT COALESCE(SUM(registrations),0) FROM num_marketing_registration_daily WHERE day BETWEEN ? AND ?",
        days,
    ).fetchone()[0]
    since = conn.execute("SELECT active_from FROM num_marketing_registration_epoch WHERE id=1").fetchone()[0]
    registrations = {
        row["code"]: row["n"] for row in conn.execute(
            "SELECT code,SUM(registrations) n FROM num_marketing_campaign_daily WHERE day BETWEEN ? AND ? GROUP BY code",
            days,
        )
    }
    orders = {
        row["code"]: row["n"] for row in conn.execute(
            "SELECT a.code,COUNT(*) n FROM num_commerce_order o "
            "LEFT JOIN num_marketing_acquisition a ON a.user_id=o.user_id AND o.created>=a.consent_at "
            "WHERE o.sandbox=0 AND o.created>=? AND o.created<? GROUP BY a.code",
            (start, end),
        )
    }
    payments = {
        row["code"]: (row["n"], row["minor"]) for row in conn.execute(
            "SELECT a.code,COUNT(*) n,COALESCE(SUM(o.amount_minor),0) minor FROM num_commerce_order o "
            "LEFT JOIN num_marketing_acquisition a ON a.user_id=o.user_id AND o.created>=a.consent_at "
            f"WHERE {PAID_FILTER} GROUP BY a.code",
            (start, end),
        )
    }
    campaigns = []
    for row in conn.execute("SELECT code,channel FROM num_marketing_campaign ORDER BY code"):
        code = row["code"]
        paid, amount = payments.get(code, (0, 0))
        campaigns.append({
            "code": code,
            "channel": row["channel"],
            "offering": "portrait_pdf",
            "archived": False,
            "starts": registrations.get(code, 0),
            "actions": None,
            "orders": orders.get(code, 0),
            "paid_orders": paid,
            "gross": [{"currency": "UAH", "minor": amount}],
        })
    notes = list(NOTES)
    if start < since:
        notes.append("registration_history_partial")
    if not campaigns:
        notes.append("no_tagged_campaigns_yet")
    if len(campaigns) >= CAMPAIGN_CAP:
        notes.append("campaign_capacity_full_new_codes_unattributed")
    paid, amount = payments.get(None, (0, 0))
    return {
        "version": 1,
        "product": "numerology",
        "from_day": first.isoformat(),
        "through_day": last.isoformat(),
        "generated_at": now.astimezone(UTC).isoformat(),
        "registration_counting_since": datetime.fromtimestamp(since, KYIV).date().isoformat(),
        "campaigns": campaigns,
        "coverage": "existing_attribution",
        "note_codes": notes,
        "unattributed": {
            "registrations": None if end <= since else registration_total - sum(registrations.values()),
            "orders": orders.get(None, 0),
            "paid_orders": paid,
            "gross": [{"currency": "UAH", "minor": amount}],
        },
    }


def register(app, db):
    with app.app_context():
        db().executescript(SCHEMA)

    @app.get("/api/ops/v1/marketing")
    def marketing_api_report():
        bearer(db)
        now = datetime.now(UTC)
        first, last, start, end = period(request.args, now)
        conn = db()
        with conn:
            conn.execute("BEGIN")
            result = aggregate(conn, first, last, start, end, now)
        return jsonify(result)
