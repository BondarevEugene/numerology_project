import io
import sqlite3

import pytest
from footer_cms import LEGACY_LEGAL
from legal_content import DOCS, REVISION
from pypdf import PdfReader
from werkzeug.test import Client
from werkzeug.wrappers import Response

from numerology_suite import create_app


def client(tmp_path):
    return Client(create_app({
        "TESTING": True, "SECRET_KEY": "legal-synthetic-key" + "s" * 32,
        "PILOT_CODE": "legal-fixture-invite", "DATABASE": str(tmp_path / "legal.sqlite"),
        "SESSION_COOKIE_SECURE": False, "NUMEROLOGY_ADMIN_OWNER_ID": "1",
    }), Response)


@pytest.mark.parametrize("lang", ["uk", "ru", "en"])
def test_legal_index_documents_and_pdfs(tmp_path, lang):
    guest = client(tmp_path)
    index = guest.get(f"/legal?lang={lang}")
    assert index.status_code == 200
    assert f'<html lang="{lang}">' in index.text
    assert index.headers["Content-Language"] == lang
    assert "Set-Cookie" not in index.headers
    for slug, entry in DOCS[lang].items():
        page = guest.get(f"/legal/{slug}?lang={lang}")
        assert page.status_code == 200
        assert entry["title"] in page.text
        assert REVISION in page.text
        assert f'/legal/{lang}/{slug}.pdf' in page.text
        assert "Set-Cookie" not in page.headers
        for heading, body in entry["sections"]:
            assert heading in page.text
            assert body[:30] in page.text
        download = guest.get(f"/legal/{lang}/{slug}.pdf")
        assert download.status_code == 200
        assert download.mimetype == "application/pdf"
        assert download.headers["Content-Language"] == lang
        assert "attachment" in download.headers["Content-Disposition"]
        assert "Set-Cookie" not in download.headers
        pdf = PdfReader(io.BytesIO(download.data))
        extracted = " ".join(" ".join(p.extract_text().split()) for p in pdf.pages)
        # Title, revision and headings all come from the same canonical content.
        assert entry["title"] in extracted
        assert REVISION in extracted
        for heading, body in entry["sections"]:
            assert heading in extracted
            assert " ".join(body.split()[:6]) in extracted
        assert 1 <= len(pdf.pages) <= 5


def test_legal_aliases_primary_language_and_public_coverage(tmp_path):
    guest = client(tmp_path)
    assert guest.get("/legal").headers["Content-Language"] == "uk"
    assert guest.get("/legal?lang=xx").headers["Content-Language"] == "uk"
    aliases = {"/terms": "/legal/terms?lang=uk", "/privacy": "/legal/privacy?lang=uk",
               "/offer": "/legal/payments?lang=uk", "/cookies": "/legal/cookies?lang=uk",
               "/refund": "/legal/payments?lang=uk",
               "/docs/privacy_policy.pdf": "/legal/uk/privacy.pdf",
               "/docs/user_agreement.pdf": "/legal/uk/terms.pdf"}
    for path, target in aliases.items():
        response = guest.get(path)
        assert response.status_code == 302
        assert response.headers["Location"] == target
        assert guest.get(target).status_code == 200
    assert guest.get("/legal/no-such-doc").status_code == 404
    assert guest.get("/legal/xx/terms.pdf").status_code == 404
    assert guest.post("/legal").status_code in {400, 405}
    assert "https://numerologyportal-production.up.railway.app/legal/privacy" in guest.get("/sitemap.xml").text
    for path in ("/", "/numerology/"):
        body = guest.get(path).text
        assert 'href="/legal"' in body
        assert 'href="/legal/privacy?lang=ru"' in body


@pytest.mark.parametrize("custom", [False, True])
def test_footer_upgrade_preserves_explicit_owner_settings(tmp_path, custom):
    client(tmp_path)
    with sqlite3.connect(tmp_path/"legal.sqlite") as db:
        db.execute("DELETE FROM num_legal_footer_init")
        db.execute("DELETE FROM num_footer_link WHERE section='legal'")
        db.executemany("INSERT INTO num_footer_link(section,label,href,position,visible) VALUES(?,?,?,?,?)", LEGACY_LEGAL)
        if custom:
            db.execute("UPDATE num_footer_link SET href='/my-privacy',visible=0 WHERE section='legal' AND position=10")
        before = db.execute("SELECT * FROM num_footer_link WHERE section='legal' ORDER BY id").fetchall()
    restarted = client(tmp_path)
    with sqlite3.connect(tmp_path/"legal.sqlite") as db:
        after = db.execute("SELECT * FROM num_footer_link WHERE section='legal' ORDER BY id").fetchall()
    if custom:
        assert after == before
        assert "/my-privacy" not in restarted.get("/").text
    else:
        assert len(after) == 7
        assert after[0][0] == before[0][0]
        assert 'href="/legal/privacy?lang=ru"' in restarted.get("/").text
    # The canonical directory is part of the fixed safety footer; custom CMS links stay untouched.
    assert 'href="/legal"' in restarted.get("/").text
    client(tmp_path)
    with sqlite3.connect(tmp_path/"legal.sqlite") as db:
        assert db.execute("SELECT * FROM num_footer_link WHERE section='legal' ORDER BY id").fetchall() == after
