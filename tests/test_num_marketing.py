"""Test the service-authenticated marketing entry point using the real app."""
import sqlite3
from datetime import datetime, timedelta

from marketing import KYIV
from test_num_commerce import OPS, WRITE, csrf, payload, purchase, register, suite, update

PATH = "/api/ops/v1/marketing"
CAMPAIGN = "num-0123456789abcdef"
CODE = f"instagram--{CAMPAIGN}"
FIELDS = {"utm_source": "instagram", "utm_campaign": CAMPAIGN}
LINK = "/register?utm_source=instagram&utm_campaign=" + CAMPAIGN
SECRET = "private-testpassword123"


def window(first, last):
    return f"{PATH}?from_day={first.isoformat()}&through_day={last.isoformat()}"


def read(client, first, last=None, token=OPS):
    return client.get(window(first, last or first), headers={"Authorization": "Bearer " + token})


def signup(client, login, *, fields=FIELDS, consent=("1",), link=LINK):
    token = csrf(client, link)
    data = {"login": login, "password": SECRET, "invite": "commerce-test-invite", "csrf": token, **fields}
    if consent:
        data["marketing_consent"] = list(consent)
    return client.post("/register", data=data)


def test_opt_in_attribution_entitlement_and_withdrawal(tmp_path):
    app = suite(tmp_path)
    owner, tagged, organic, declined, wrong, external = [app.test_client() for _ in range(6)]
    register(owner, "marketing-owner")
    html = tagged.get(LINK).text
    assert 'name="utm_source" value="instagram"' in html and 'name="utm_campaign"' in html
    assert 'name="marketing_consent" value="1"' in html
    assert 'name="marketing_consent" value="1" checked' not in html
    assert signup(tagged, "marketing-tagged").status_code == 303
    assert signup(organic, "marketing-organic", consent=()).status_code == 303
    assert signup(declined, "marketing-declined", consent=("1", "1")).status_code == 303
    assert signup(wrong, "marketing-wrong", fields={"utm_source": "instagram", "utm_campaign": "person-123"}).status_code == 303
    today = datetime.now(KYIV).date()
    snapshot = read(external, today).json
    assert snapshot["version"] == 1 and snapshot["product"] == "numerology"
    assert snapshot["coverage"] == "existing_attribution"
    assert snapshot["registration_counting_since"] == today.isoformat()
    assert snapshot["unattributed"]["registrations"] == 4
    rows = snapshot["campaigns"]
    assert rows == [{
        "code": CODE, "channel": "instagram", "offering": "portrait_pdf",
        "archived": False, "starts": 1, "actions": None, "orders": 0, "paid_orders": 0,
        "gross": [{"currency": "UAH", "minor": 0}],
    }]
    # Legitimate payment through existing signed verified callback.
    assert update(owner, 0, "paid").status_code == 303
    ref = purchase(tagged, 1).location.rsplit("/", 1)[-1]
    assert external.post("/payments/wayforpay/webhook", json=payload(ref)).status_code == 200
    duplicate = external.post("/payments/wayforpay/webhook", json=payload(ref))
    assert duplicate.status_code == 200
    assert purchase(organic, 1).status_code == 303
    response = read(external, today)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json["campaigns"][0]["orders"] == 1
    assert response.json["campaigns"][0]["paid_orders"] == 1
    assert response.json["campaigns"][0]["gross"] == [{"currency": "UAH", "minor": 19900}]
    assert response.json["unattributed"]["orders"] == 1
    assert ref not in response.text and "marketing-tagged" not in response.text
    assert "telegram_stars_not_in_portal" in response.json["note_codes"]
    # Read token only, not user/admin session, not write token.
    assert read(external, today, token=WRITE).status_code == 401
    assert owner.get(window(today, today)).status_code == 401
    assert external.get(PATH).status_code == 401
    # Attributed customer may access only their local mapping in export.
    security = "/cabinet/security"
    assert "Отозвать разрешение" in tagged.get(security).text
    assert "Отозвать разрешение" not in organic.get(security).text
    exported = tagged.post(security, data={
        "csrf": csrf(tagged, security), "action": "export", "current": SECRET, "confirm": "1",
    })
    assert exported.json["records"]["num_marketing_acquisition"][0]["code"] == CODE
    withdrawn = tagged.post(security, data={
        "csrf": csrf(tagged, security), "action": "marketing-withdraw", "current": SECRET,
    })
    assert withdrawn.status_code == 303
    result = read(external, today).json
    assert result["campaigns"][0]["starts"] == 1
    assert result["campaigns"][0]["paid_orders"] == 0
    assert result["unattributed"]["paid_orders"] == 1
    assert result["unattributed"]["orders"] == 2
    assert result["unattributed"]["gross"] == [{"currency": "UAH", "minor": 19900}]
    # Refund removes paid entitlement entirely, retains order creation.
    assert external.post("/payments/wayforpay/webhook", json=payload(ref, status="Refunded")).status_code == 200
    final = read(external, today).json
    assert final["unattributed"]["paid_orders"] == 0
    assert final["unattributed"]["gross"] == [{"currency": "UAH", "minor": 0}]
    assert final["unattributed"]["orders"] == 2


def test_dates_legacy_history_and_sandbox(tmp_path):
    app = suite(tmp_path, sandbox=True)
    owner, tagged, external = [app.test_client() for _ in range(3)]
    register(owner, "sandbox-owner")
    signup(tagged, "sandbox-tagged")
    today = datetime.now(KYIV).date()
    start = today - timedelta(days=89)
    assert read(external, start, today).status_code == 200
    assert read(external, start - timedelta(days=1), today).status_code == 400
    assert read(external, today, today + timedelta(days=1)).status_code == 400
    assert read(external, today, today - timedelta(days=1)).status_code == 400
    assert external.get(window(today, today) + "&through_day=" + today.isoformat(),
                        headers={"Authorization": "Bearer " + OPS}).status_code == 400
    assert external.get(PATH + "?from_day=2026-02-31&through_day=2026-03-01",
                        headers={"Authorization": "Bearer " + OPS}).status_code == 400
    # Legacy account had no timestamp; not fabricated or backfilled.
    prior = today - timedelta(days=1)
    historical = read(external, prior).json
    assert "registration_history_partial" in historical["note_codes"]
    assert historical["unattributed"]["registrations"] is None
    assert historical["campaigns"][0]["starts"] == 0
    assert update(owner, 0, "sandbox").status_code == 303
    ref = purchase(tagged, 1).location.rsplit("/", 1)[-1]
    assert external.post("/payments/wayforpay/webhook", json=payload(ref)).status_code == 200
    result = read(external, today).json
    assert result["campaigns"][0]["orders"] == 0
    assert result["campaigns"][0]["paid_orders"] == 0
    assert result["campaigns"][0]["gross"][0]["minor"] == 0
    with sqlite3.connect(tmp_path / "commerce.sqlite") as conn:
        conn.execute("INSERT INTO account(login,password_hash) VALUES('legacy','not-a-password')")
        assert conn.execute("SELECT SUM(registrations) FROM num_marketing_registration_daily").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM num_marketing_acquisition").fetchone()[0] == 1


def test_invalid_and_duplicate_campaign_fields_are_ignored(tmp_path):
    app = suite(tmp_path)
    owner, client, external = (app.test_client() for _ in range(3))
    register(owner, "marketing-owner")
    html = client.get(LINK + "&utm_source=google").text
    assert 'name="marketing_consent"' not in html
    assert signup(client, "marketing-dup", fields={
        "utm_source": ["instagram", "google"], "utm_campaign": CAMPAIGN,
    }).status_code == 303
    report = read(external, datetime.now(KYIV).date()).json
    assert report["coverage"] == "existing_attribution"
    assert report["campaigns"] == [] and "no_tagged_campaigns_yet" in report["note_codes"]
    # Logged-in user cannot change their original acquisition on another URL.
    assert client.get(LINK).status_code == 303
    app.config["NUMEROLOGY_ADMIN_API_TOKEN"] = ""
    assert read(external, datetime.now(KYIV).date()).status_code == 404


def test_kyiv_day_boundaries_not_fixed_24_hours(tmp_path):
    app = suite(tmp_path)
    owner, tagged, external = [app.test_client() for _ in range(3)]
    register(owner, "marketing-owner")
    signup(tagged, "marketing-tagged")
    assert update(owner, 0, "paid").status_code == 303
    ref = purchase(tagged, 1).location.rsplit("/", 1)[-1]
    assert external.post("/payments/wayforpay/webhook", json=payload(ref)).status_code == 200
    # Kyiv moved forward from 03:00 to 04:00 on 29 March 2026.
    # A fixed 24-hour date calculation would improperly include 30 March 00:30.
    moment = datetime(2026, 3, 29, tzinfo=KYIV)
    late = int((moment + timedelta(hours=23, minutes=59)).timestamp())
    next_day = int((moment + timedelta(days=1, minutes=30)).timestamp())
    with sqlite3.connect(tmp_path / "commerce.sqlite") as conn:
        conn.execute("UPDATE num_marketing_acquisition SET consent_at=?", (int(moment.timestamp()),))
        conn.execute("UPDATE num_commerce_order SET created=?,paid_at=? WHERE reference=?", (late, next_day, ref))
    first = read(external, moment.date()).json["campaigns"][0]
    second = read(external, moment.date() + timedelta(days=1)).json["campaigns"][0]
    assert first["orders"] == 1 and first["paid_orders"] == 0
    assert second["orders"] == 0 and second["paid_orders"] == 1


def test_capacity_and_failed_signup_do_not_change_access_or_counts(tmp_path, monkeypatch):
    import marketing

    monkeypatch.setattr(marketing, "CAMPAIGN_CAP", 1)
    app = suite(tmp_path)
    owner, first, duplicate, overflow, external = [app.test_client() for _ in range(5)]
    register(owner, "marketing-owner")
    assert signup(first, "marketing-first").status_code == 303
    assert signup(duplicate, "marketing-first").status_code == 400
    assert signup(overflow, "marketing-overflow", fields={
        "utm_source": "google", "utm_campaign": "num-fedcba9876543210",
    }).status_code == 303
    report = read(external, datetime.now(KYIV).date()).json
    assert "campaign_capacity_full_new_codes_unattributed" in report["note_codes"]
    assert report["campaigns"][0]["starts"] == 1
    assert report["unattributed"]["registrations"] == 2
    assert len(report["campaigns"]) == 1


def test_current_day_future_receipts_excluded(tmp_path):
    app = suite(tmp_path)
    owner, tagged, external = [app.test_client() for _ in range(3)]
    register(owner, "future-owner")
    signup(tagged, "future-tagged")
    assert update(owner, 0, "paid").status_code == 303
    ref = purchase(tagged, 1).location.rsplit("/", 1)[-1]
    assert external.post("/payments/wayforpay/webhook", json=payload(ref)).status_code == 200
    now = datetime.now(KYIV)
    future = int(now.timestamp()) + 30
    with sqlite3.connect(tmp_path / "commerce.sqlite") as conn:
        conn.execute("UPDATE num_commerce_order SET created=?,paid_at=? WHERE reference=?", (future, future, ref))
    report = read(external, now.date()).json["campaigns"][0]
    assert report["orders"] == 0 and report["paid_orders"] == 0
    assert report["gross"] == [{"currency": "UAH", "minor": 0}]
