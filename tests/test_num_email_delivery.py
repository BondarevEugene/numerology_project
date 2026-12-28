import re
import sqlite3
from io import BytesIO

import pytest
from app import create_app
from pypdf import PdfReader


def csrf(client, path):
    return re.search(rb'name="csrf" value="([^"]+)"', client.get(path).data).group(1).decode()


def register(client, login):
    return client.post("/register", data={
        "csrf": csrf(client, "/register"), "login": login,
        "password": "synthetic-only-password", "invite": "mock-invite-0123456789",
    })


@pytest.fixture
def system(tmp_path, monkeypatch):
    from email_delivery import time

    sent = []
    clock = [2000000000.]
    monkeypatch.setattr(time, "time", lambda: clock[0])

    def transport(address, subject, body, filename, pdf):
        sent.append((address, subject, body, filename, pdf))
        return "accepted"

    path = tmp_path / "email.sqlite"
    app = create_app({
        "TESTING": True, "SUITE_ENABLED": True, "DATABASE": str(path), "SECRET_KEY": "email-suite-secret"+"x"*32,
        "PILOT_CODE": "mock-invite-0123456789", "SESSION_COOKIE_SECURE": False,
        "EMAIL_DELIVERY_ENABLED": True, "EMAIL_FROM": "noreply@example.test",
        "EMAIL_TRANSPORT": transport, "NUMEROLOGY_ADMIN_OWNER_ID": "1",
    })
    return app, sent, clock, path


def test_verified_pdf_to_own_address_only(system):
    app, sent, clock, path = system
    client, other = app.test_client(), app.test_client()
    route = "/cabinet/email"
    reading = "/cabinet/reading"
    book = "/cabinet/development-book"
    assert client.get(route).status_code == 302
    assert register(client, "email-owner").status_code == 303
    assert register(other, "other-owner").status_code == 303
    assert client.post(reading, data={"csrf": csrf(client, reading), "action": "email",
        "birth": "2000-02-17", "email_consent": "1"}).status_code == 303
    assert not sent
    assert client.post(route, data={"csrf": csrf(client, route), "action": "request",
        "address": "owner@example.test", "consent": "1"}).status_code == 303
    assert len(sent) == 1 and sent[0][0] == "owner@example.test" and sent[0][4] is None
    code = re.search(r"\b[0-9]{6}\b", sent[0][2]).group()
    assert other.post(route, data={"csrf": csrf(other, route), "action": "verify", "code": code}).status_code == 303
    assert b"owner@example.test" not in other.get(route).data
    assert client.post(route, data={"csrf": csrf(client, route), "action": "verify", "code": code}).status_code == 303
    assert b"owner@example.test" in client.get(route).data
    clock[0] += 61
    base = {"csrf": csrf(client, reading), "action": "email", "birth": "2000-02-17"}
    assert client.post(reading, data=base).status_code == 303
    assert len(sent) == 1
    assert client.post(reading, data={**base, "email_consent": "1", "to": "other@example.test"}).status_code == 303
    assert len(sent) == 2 and sent[-1][0] == "owner@example.test"
    assert len(PdfReader(BytesIO(sent[-1][4])).pages) == 22
    # A double click does not send twice.
    client.post(reading, data={**base, "email_consent": "1"})
    assert len(sent) == 2
    clock[0] += 61
    assert client.post(book, data={"csrf": csrf(client, book), "action": "email", "days": "30",
        "section": "checkins", "consent": "1", "email_consent": "1"}).status_code == 303
    assert len(sent) == 3 and sent[-1][3] == "Numerology-development-book.pdf"
    assert "PERSONAL EDITION" in PdfReader(BytesIO(sent[-1][4])).pages[0].extract_text()
    assert b"Numerology" in client.get(route).data
    with sqlite3.connect(path) as conn:
        assert conn.execute("select count(*) from num_email_challenge").fetchone()[0] == 0
        assert conn.execute("select count(*) from num_email_event where target like '%@%'").fetchone()[0] == 0
    assert client.post(route, data={"csrf": csrf(client, route), "action": "remove"}).status_code == 303
    assert b"owner@example.test" not in client.get(route).data
    assert client.post(reading, data={**base, "email_consent": "1"}).status_code == 303
    assert len(sent) == 3


def test_rejects_expired_codes_disabled_and_global_pause(system):
    app, sent, clock, _ = system
    client = app.test_client()
    route = "/cabinet/email"
    register(client, "email-owner")
    data = {"csrf": csrf(client, route), "action": "request", "address": "owner@example.test", "consent": "1"}
    assert client.post(route, data={**data, "address": "a@example.test,b@example.test"}).status_code == 400
    client.post(route, data=data)
    code = re.search(r"\b[0-9]{6}\b", sent[0][2]).group()
    clock[0] += 601
    client.post(route, data={"csrf": csrf(client, route), "action": "verify", "code": code})
    assert b"owner@example.test" not in client.get(route).data
    app.config["EMAIL_DELIVERY_ENABLED"] = False
    client.post(route, data=data)
    assert len(sent) == 1
    app.config["EMAIL_DELIVERY_ENABLED"] = True
    assert client.post("/admin/email/switch", data={"csrf": csrf(client, route), "paused": "1"}).status_code == 303
    client.post(route, data=data)
    assert len(sent) == 1
    stranger = app.test_client()
    register(stranger, "someone-else")
    assert stranger.post("/admin/email/switch", data={"csrf": csrf(stranger, "/cabinet/reading"), "paused": "0"}).status_code == 404
