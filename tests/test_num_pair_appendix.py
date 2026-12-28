"""Optional paired appendix is opt-in, transient, and uses the shared Modern edition."""
import json
import re
import sqlite3
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from werkzeug.test import Client
from werkzeug.wrappers import Response

from numerology_suite import create_app

ROOT = Path(__file__).resolve().parents[1]
READ = "/cabinet/reading"
BIRTH = "1992-09-14"
PARTNER = "1993-03-17"


def _csrf(client, path):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(path).text)[1]


def _register(tmp_path, **settings):
    database = tmp_path / "portal.sqlite"
    app = create_app({
        "TESTING": True,
        "DATABASE": str(database),
        "SECRET_KEY": "fixture-pair-appendix-" + "s" * 32,
        "PILOT_CODE": "fixture-pair-invite",
        "SESSION_COOKIE_SECURE": False,
        **settings,
    })
    client = Client(app, Response)
    assert client.post("/register", data={
        "csrf": _csrf(client, "/register"), "login": "pair-fixture",
        "password": "private-fixture-password-123", "invite": "fixture-pair-invite",
    }).status_code == 303
    return client, database


def _post(client, **data):
    return client.post(READ, data={"csrf": _csrf(client, READ),
                                  "birth": BIRTH, "action": "pdf", **data})


def _text(page):
    return " ".join(page.extract_text().split())


def test_optional_pair_appendix_identical_to_standalone_modern_chapters(tmp_path):
    client, database = _register(tmp_path)
    preview = _post(client, action="preview")
    assert preview.status_code == 200
    assert "partner_birth" in preview.text and "partner_consent" in preview.text
    assert "22 или 26" in preview.text

    individual = _post(client)
    assert individual.status_code == 200
    assert individual.mimetype == "application/pdf"
    single = PdfReader(BytesIO(individual.data))
    assert len(single.pages) == 22

    with_pair = _post(client, partner_birth=PARTNER, partner_consent="1")
    assert with_pair.status_code == 200
    assert with_pair.mimetype == "application/pdf"
    assert with_pair.headers.get("Cache-Control") == "no-store"
    combined = PdfReader(BytesIO(with_pair.data))
    assert len(combined.pages) == 26
    # The personal parts are retained; only the footer total is different.
    for i, (first, second) in enumerate(zip(single.pages, combined.pages[:22], strict=True), 1):
        assert _text(first).replace(f"{i:02d}/22", f"{i:02d}/26") == _text(second)
    pair_text = " ".join(_text(page) for page in combined.pages[22:])
    assert "Пространство двоих" in pair_text
    assert "14 → 5" in pair_text and "17 → 8" in pair_text
    pair = json.loads((ROOT / "telegram_bot/numerology_bot/portrait_pairs_ru.json").read_text(encoding="utf-8"))["5-8"]
    depth = json.loads((ROOT / "telegram_bot/numerology_bot/portrait_pair_depth_ru.json").read_text(encoding="utf-8"))["5-8"]
    assert " ".join(pair["title"].split()) in pair_text
    for topic in ("family", "friendship", "work", "conflict", "agreement"):
        assert " ".join(pair[topic].split()) in pair_text
        assert " ".join(depth["examples"][topic].split()) in pair_text
    for question in depth["questions"]:
        assert " ".join(question.split()) in pair_text
    for i, page in enumerate(combined.pages[22:], 23):
        assert f"{i:02d}/26" in page.extract_text()
        assert b".094118 .129412 .156863 rg" in page.get_contents().get_data()
    entire_pdf = " ".join(_text(page) for page in combined.pages)
    assert PARTNER not in entire_pdf and "17.03.1993" not in entire_pdf
    assert "14.09.1992" not in pair_text

    standalone = client.post("/pair", data={"csrf": _csrf(client, "/pair"), "action": "pdf",
                           "first_date": BIRTH, "second_date": PARTNER, "consent": "1"})
    assert standalone.status_code == 200
    alone = PdfReader(BytesIO(standalone.data))
    assert len(alone.pages) == 4
    for i, (first, second) in enumerate(zip(alone.pages, combined.pages[22:], strict=True), 1):
        assert _text(first).replace(f"{i:02d}/4", f"{i+22:02d}/26") == _text(second)

    assert PARTNER not in client.get(READ).text
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT COUNT(*) FROM numerology_reading").fetchone()[0] == 0
    assert PARTNER.encode() not in database.read_bytes()


def test_pair_consent_required_and_no_partner_persistence(tmp_path):
    client, database = _register(tmp_path)

    for fields in (
        {"partner_birth": PARTNER},
        {"partner_birth": PARTNER, "partner_consent": "0"},
        {"partner_birth": "2020-02-31", "partner_consent": "1"},
        {"partner_birth": "<script>alert(1)</script>", "partner_consent": "1"},
    ):
        result = _post(client, **fields)
        assert result.status_code == 400
        assert result.mimetype != "application/pdf"
        assert "partner_consent" in result.text
        assert "<script>alert(1)</script>" not in result.text

    # Saving the primary date must never save a second date even if injected.
    saved = _post(client, action="save", confirm="1", partner_birth=PARTNER, partner_consent="1")
    assert saved.status_code == 303
    with sqlite3.connect(database) as db:
        rows = db.execute("SELECT birth FROM numerology_reading").fetchall()
        assert rows == [(BIRTH,)]
    assert PARTNER.encode() not in database.read_bytes()
    assert PARTNER not in client.get(READ).text


def test_pair_email_needs_additional_consent(tmp_path, monkeypatch):
    class MockDepth:
        async def get(self):
            return {"5-8": {
                "examples": {key: f"Проверочный пример {key}" for key in (
                    "family", "friendship", "work", "conflict", "agreement",
                )},
                "questions": ["Первый вопрос", "Второй вопрос", "Третий вопрос"],
            }}, "sqlite"

    client, database = _register(tmp_path, PAIR_DEPTH_CATALOG=MockDepth())
    # Exercise the explicit consent gate without an external email or payment.
    monkeypatch.setattr("email_delivery.readiness", lambda *_: (True, "fixture@example.test"))
    calls = []

    def fake_send(*args):
        calls.append(args)
        return "sent"

    monkeypatch.setattr("email_delivery.send_report", fake_send)
    result = _post(client, action="email", email_consent="1", partner_birth=PARTNER, partner_consent="1")
    assert result.status_code == 400
    assert not calls
    result = _post(client, action="email", email_consent="1", partner_birth=PARTNER,
                   partner_consent="1", pair_email_consent="1")
    assert result.status_code == 303
    assert len(calls) == 1
    pdf = PdfReader(BytesIO(calls[0][-1]))
    assert len(pdf.pages) == 26
    assert "17.03.1993" not in " ".join(_text(page) for page in pdf.pages)
    assert PARTNER.encode() not in database.read_bytes()
