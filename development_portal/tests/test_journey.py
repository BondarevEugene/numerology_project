import re
import sqlite3

import pytest

from app import create_app


@pytest.fixture()
def pilot(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "testing-only-key-not-for-live-use-abc",
        "PILOT_CODE": "test-only-invite-long",
        "SESSION_COOKIE_SECURE": False,
        "DATABASE": str(tmp_path / "pilot.sqlite3"),
    })


def token(response):
    return re.search(rb'name="csrf" value="([^"]+)"', response.data).group(1).decode()


def submit(client, path, page="/graph", **data):
    data["csrf"] = token(client.get(page))
    return client.post(path, data=data)


def register(client, login):
    response = submit(client, "/register", "/register", login=login,
                      password="test-phrase-not-live-123", invite="test-only-invite-long")
    assert response.status_code == 303
    return response


def test_end_to_end_from_portal_link_to_first_step_and_relogin(pilot):
    client = pilot.test_client()
    landing = client.get("/")
    assert "Построить мой маршрут" in landing.text
    assert client.get("/graph").location == "/login"
    register(client, "learner_one")
    graph = client.get("/graph")
    assert all(title in graph.text for title in ("Гибкие навыки", "Хобби", "Навыки заработка"))
    assert submit(client, "/tracks/craft/start").status_code == 303
    page = client.get("/graph")
    assert "0 / 3" in page.text and "Выбери навык и мини-задачу" in page.text
    assert submit(client, "/tracks/craft/steps/2").status_code == 409
    assert submit(client, "/tracks/craft/steps/1").status_code == 303
    assert submit(client, "/tracks/craft/steps/1").status_code == 409
    assert submit(client, "/tracks/craft/start").status_code == 303
    assert "1 / 3" in client.get("/graph").text
    assert submit(client, "/logout").status_code == 303
    assert client.get("/graph").location == "/login"
    assert submit(client, "/login", "/login", login="learner_one",
                  password="test-phrase-not-live-123").status_code == 303
    assert "1 / 3" in client.get("/graph").text
    assert submit(client, "/tracks/craft/steps/2").status_code == 303
    assert submit(client, "/tracks/craft/steps/3").status_code == 303
    assert "3 / 3" in client.get("/graph").text


def test_registration_invite_csrf_and_hashing(pilot):
    client = pilot.test_client()
    assert client.post("/register").status_code == 400
    assert submit(client, "/register", "/register", login="newlearner", password="password-not-live",
                  invite="incorrect-test-invite").status_code == 400
    register(client, "newlearner")
    with sqlite3.connect(pilot.config["DATABASE"]) as db:
        row = db.execute("SELECT login, password_hash FROM account").fetchone()
    assert row[0] == "newlearner" and row[1].startswith("scrypt:")
    assert "test-phrase" not in row[1]
    response = client.get("/graph")
    assert response.headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert client.post("/tracks/mind/start").status_code == 400


def test_progress_is_private_to_each_account(pilot):
    first, second = pilot.test_client(), pilot.test_client()
    register(first, "first")
    register(second, "second")
    assert submit(first, "/tracks/mind/start").status_code == 303
    assert submit(first, "/tracks/mind/steps/1").status_code == 303
    assert "1 / 3" in first.get("/graph").text
    assert "1 / 3" not in second.get("/graph").text
    assert submit(second, "/tracks/mind/steps/2").status_code == 409
    assert submit(second, "/tracks/unknown/start").status_code == 404


def test_missing_configuration_fails_closed(monkeypatch):
    monkeypatch.delenv("DEVELOPMENT_PORTAL_SECRET", raising=False)
    monkeypatch.delenv("DEVELOPMENT_PORTAL_INVITE", raising=False)
    with pytest.raises(RuntimeError, match="DEVELOPMENT_PORTAL"):
        create_app()
