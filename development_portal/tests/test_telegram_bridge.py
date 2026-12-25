import re
import sqlite3

import pytest
from test_journey import register, submit

import telegram_bridge as bridge
from app import create_app

SECRET = "bridge-token-test-" + "a" * 40
PEPPER = "different-pepper-" + "b" * 40
UID = 12345678901234


@pytest.fixture
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "testing-only-key-not-for-live-use-abc",
            "PILOT_CODE": "test-only-invite-long",
            "SESSION_COOKIE_SECURE": False,
            "DATABASE": str(tmp_path / "bridge.sqlite3"),
            "TELEGRAM_BRIDGE_TOKEN": SECRET,
            "TELEGRAM_PEPPER": PEPPER,
            "TELEGRAM_BOT_USERNAME": "test_bot",
        }
    )


def api(client, action, data, token=SECRET):
    return client.post(
        "/api/telegram/v1/" + action,
        json=data,
        headers={"Authorization": "Bearer " + token},
    )


def start(client):
    result = submit(client, "/telegram", "/telegram", action="begin")
    assert result.status_code == 200
    return re.search(r"start=pair_([A-Za-z0-9_-]{32})", result.text).group(1)


def test_pair_confirm_and_ticket_real_route(app):
    first, second, bot, guest = (app.test_client() for _ in range(4))
    register(first, "first")
    register(second, "second")
    assert submit(first, "/tracks/mind/start").status_code == 303
    assert submit(first, "/tracks/mind/steps/1").status_code == 303
    token = start(first)
    assert (
        api(bot, "claim", {"token": token, "telegram_id": UID}, "wrong").status_code
        == 403
    )
    result = api(bot, "claim", {"token": token, "telegram_id": UID})
    assert result.status_code == 200
    code = result.json["code"]
    assert (
        api(bot, "claim", {"token": token, "telegram_id": UID + 1}).status_code == 409
    )
    assert api(bot, "issue", {"telegram_id": UID}).status_code == 409
    assert (
        submit(
            second, "/telegram", "/telegram", action="confirm", code=code
        ).status_code
        == 200
    )
    assert (
        "Код не подтверждён"
        in submit(second, "/telegram", "/telegram", action="confirm", code=code).text
    )
    assert (
        submit(first, "/telegram", "/telegram", action="confirm", code=code).status_code
        == 303
    )
    assert "Telegram подключён" in first.get("/telegram").text
    token2 = start(second)
    assert api(bot, "claim", {"token": token2, "telegram_id": UID}).status_code == 409
    ticket = api(bot, "issue", {"telegram_id": UID}).json["token"]
    assert "1 / 3" not in second.get("/graph").text
    assert (
        "другой аккаунт"
        in submit(second, "/telegram/login", "/telegram/login", token=ticket).text
    )
    assert (
        submit(guest, "/telegram/login", "/telegram/login", token=ticket).status_code
        == 303
    )
    assert "1 / 3" in guest.get("/graph").text
    replay = app.test_client()
    assert (
        "истекла"
        in submit(replay, "/telegram/login", "/telegram/login", token=ticket).text
    )
    assert replay.get("/graph").status_code == 302
    fresh = api(bot, "issue", {"telegram_id": UID}).json["token"]
    assert (
        submit(
            first, "/telegram", "/telegram", action="revoke", confirm="1"
        ).status_code
        == 303
    )
    assert api(bot, "issue", {"telegram_id": UID}).status_code == 409
    assert (
        "истекла"
        in submit(replay, "/telegram/login", "/telegram/login", token=fresh).text
    )
    assert "1 / 3" in first.get("/graph").text


def test_expiry_attempt_limit_and_hash_storage(app):
    client = app.test_client()
    register(client, "first")
    with sqlite3.connect(app.config["DATABASE"]) as db:
        uid = db.execute("SELECT id FROM account").fetchone()[0]
        token = bridge.begin(db, uid, now=100)
        with pytest.raises(ValueError):
            bridge.claim(db, PEPPER, token, UID, now=400)
        code = bridge.claim(db, PEPPER, token, UID, now=101)
        wrong = "0" * 6 if code != "0" * 6 else "1" * 6
        for _ in range(5):
            assert not bridge.confirm(db, PEPPER, uid, wrong, now=102)
        assert not bridge.confirm(db, PEPPER, uid, code, now=103)
        token = bridge.begin(db, uid, now=200)
        code = bridge.claim(db, PEPPER, token, UID, now=201)
        assert bridge.confirm(db, PEPPER, uid, code, now=202)
        ticket = bridge.issue(db, PEPPER, UID, now=203)
        assert bridge.redeem(db, ticket, now=293) is None
        values = str(db.execute("SELECT * FROM telegram_link").fetchall()) + str(
            db.execute("SELECT * FROM telegram_ticket").fetchall()
        )
        assert str(UID) not in values and ticket not in values and token not in values


def test_disabled_bridge(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "x" * 48,
            "PILOT_CODE": "y" * 24,
            "DATABASE": str(tmp_path / "disabled.sqlite3"),
            "TELEGRAM_BRIDGE_TOKEN": "",
        }
    )
    client = app.test_client()
    assert client.get("/telegram").status_code == 404
    assert api(client, "issue", {"telegram_id": UID}).status_code == 404
