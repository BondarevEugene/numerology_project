from datetime import date
from urllib.parse import urlsplit

import pytest


@pytest.fixture(scope="module")
def cabinet_app(tmp_path_factory):
    monkeypatch = pytest.MonkeyPatch()
    tmp_path = tmp_path_factory.mktemp("legacy-cabinet")
    monkeypatch.setenv("NUMEROLOGY_WEB_SECRET", "isolated-test-session-fixture-not-production")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'cabinet.sqlite3'}")
    from app import app, db
    from models import SessionArchive, User

    with app.app_context():
        app.config["TESTING"] = True
        db.create_all()
        a = User(full_name="First Person", email="first@example.test", birth_date=date(1992, 4, 2),
                 is_verified=True)
        b = User(full_name="Second Person", email="second@example.test", birth_date=date(1992, 4, 1),
                 is_verified=True)
        for user in (a, b):
            user.set_password("test-password-for-local-fixtures")
            db.session.add(user)
        db.session.flush()
        first, second = a.id, b.id
        db.session.add_all([SessionArchive(user_id=first, archetype_title="First saved entry"),
                            SessionArchive(user_id=second, archetype_title="Second saved entry")])
        db.session.commit()
    yield app, first, second
    monkeypatch.undo()


def sign_in(client, email):
    result = client.post("/login", data={"email": email, "password": "test-password-for-local-fixtures"})
    assert result.status_code == 302
    assert urlsplit(result.location).path == "/cabinet"


def test_client_cabinet_and_old_profile_urls(cabinet_app):
    app, _, _ = cabinet_app
    guest = app.test_client()
    assert urlsplit(guest.get("/cabinet").location).path == "/login"

    owner = app.test_client()
    sign_in(owner, "first@example.test")
    page = owner.get("/cabinet")
    assert page.status_code == 200
    assert page.headers["Cache-Control"] == "private, no-store"
    assert "First Person" in page.text
    assert "First saved entry" in page.text
    assert "Second saved entry" not in page.text
    assert "second@example.test" not in page.text
    assert owner.get("/v3").status_code == 200
    for old in ("/profile", "/profile_nexus"):
        assert urlsplit(owner.get(old).location).path == "/cabinet"
    for removed in ("/nexus", "/nexus_admin", "/nexus/archive", "/nexus/biorhythms",
                    "/nexus/save_session", "/admin/nexus-hub", "/admin/nexus/nodes",
                    "/admin/nexus/inspect"):
        assert owner.get(removed).status_code == 404
        assert owner.post(removed).status_code == 404

    sign_in(owner, "second@example.test")
    assert "First saved entry" not in owner.get("/cabinet").text


def test_logout_requires_form_token(cabinet_app):
    app, _, _ = cabinet_app
    client = app.test_client()
    sign_in(client, "first@example.test")
    assert client.get("/cabinet").status_code == 200
    assert client.post("/cabinet/logout", data={"csrf_token": "неверный"}).status_code == 403
    with client.session_transaction() as session:
        token = session["cabinet_logout_token"]
    assert client.post("/cabinet/logout", data={"csrf_token": token}).status_code == 303
    assert urlsplit(client.get("/cabinet").location).path == "/login"


def test_preview_save_reopen_and_isolate_result(cabinet_app):
    from models import SessionArchive

    app, owner_id, _ = cabinet_app
    owner = app.test_client()
    peer = app.test_client()
    sign_in(owner, "first@example.test")
    sign_in(peer, "second@example.test")
    path = "/cabinet/calculation"
    preview = owner.get(path)
    assert preview.status_code == 200 and "Сотрудничество" in preview.text
    assert "Сохранить в историю" in preview.text
    with app.app_context():
        assert SessionArchive.query.filter_by(user_id=owner_id, report_type="cabinet_v1").count() == 0
    assert owner.post(path, data={"note": "without token"}).status_code == 403
    with owner.session_transaction() as session:
        token = session["cabinet_logout_token"]
    assert owner.post(path, data={"csrf_token": token, "note": "x" * 1001}).status_code == 422
    saved = owner.post(path, data={
        "csrf_token": token, "note": "Личная заметка <strong>проверка</strong>",
        "birth_date": "2001-01-17",
    })
    assert saved.status_code == 303
    detail = owner.get(saved.location)
    assert detail.status_code == 200 and "Сохранённый расчёт" in detail.text
    assert "02.04.1992" in detail.text and "17.01.2001" not in detail.text
    assert "Личная заметка &lt;strong&gt;" in detail.text
    assert detail.headers["Cache-Control"] == "private, no-store"
    assert saved.location in owner.get("/cabinet").text
    assert "First saved entry" in owner.get("/cabinet").text
    assert peer.get(saved.location).status_code == 404
    assert app.test_client().get(saved.location).status_code == 302
    assert "Личная заметка" not in peer.get("/cabinet").text


def test_symbolic_day_number_not_sum_of_birth_year():
    from core.cabinet_calculation import calculate

    report = calculate(date(1988, 7, 17))
    assert report["number"] == 8
    assert len(report["matrix"]) == 9
