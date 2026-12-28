"""Privacy, publishing boundaries and deliberate reading/practice workflow."""
import sqlite3

from situation_cases import CASES
from test_num_release_editorial import csrf, signup, suite
from werkzeug.test import Client
from werkzeug.wrappers import Response


def test_search_and_no_implicit_tracking(tmp_path):
    app = suite(tmp_path)
    client = Client(app, Response)
    result = client.get("/learn/search")
    assert result.status_code == 200
    assert "Найдено: 372" in result.text  # 9 + 72 + 188 + 3 + 100
    assert result.headers["X-Robots-Tag"] == "noindex, nofollow"
    assert result.headers.get("Set-Cookie") is None
    for path, fragment in [
        ("/learn/search?kind=number&q=8", "Число 8"),
        ("/learn/search?kind=practice", "Найдено: 72"),
        ("/learn/search?kind=case&q=переезд", "Переезд"),
        ("/learn/search?kind=article&q=дневник", "Дневник вместо прогноза"),
        ("/learn/search?q=невозможное_выражение_000", "Нет совпадений"),
    ]:
        # Werkzeug permits Unicode query values and normalizes them for the WSGI test.
        result = client.get(path)
        assert result.status_code == 200, path
        assert fragment in result.text, path
    assert client.get("/learn/search?kind=invalid").status_code == 400
    assert client.get("/learn/search?q=one&q=two").status_code == 400
    assert client.get("/learn/search?page=9999").status_code == 404
    assert client.get("/cabinet/library").status_code == 302
    assert client.get("/cabinet/library/item").status_code == 405
    with sqlite3.connect(tmp_path / "portal.sqlite") as connection:
        assert connection.execute("SELECT COUNT(*) FROM num_library_save").fetchone()[0] == 0


def test_library_owner_isolation_and_manual_progress(tmp_path):
    app = suite(tmp_path)
    a, b = Client(app, Response), Client(app, Response)
    signup(a, "reader_alice")
    signup(b, "reader_bob")
    shelf = "/cabinet/library"
    path = shelf + "/item"
    key = "practice:8-2"
    token = csrf(a.get("/learn/practice?number=8"))
    assert "practice-2" in a.get("/learn/practice?number=8").text

    def post(client, action, **extra):
        return client.post(path, data={"csrf": csrf(client.get("/cabinet")), "item": key,
                                       "action": action, **extra})

    assert a.post(path, data={"item": key, "action": "save"}).status_code == 400
    assert post(a, "save", destination="source").headers["Location"] == "/learn/practice?number=8#practice-2"
    assert post(a, "save").status_code == 303
    assert post(a, "done").status_code == 303
    assert post(a, "save").status_code == 303
    assert "Попробовано" in a.get(shelf + "?state=done").text
    assert "Пока ничего не сохранено" in b.get(shelf).text
    assert post(b, "remove").status_code == 303
    assert "Попробовано" in a.get(shelf).text
    assert post(b, "reopen").status_code == 404
    assert post(a, "reopen").status_code == 303
    assert "Я попробовал" in a.get(shelf).text
    assert a.post(path, data={"csrf": token, "item": "number:999", "action": "save"}).status_code == 404
    assert post(a, "save", destination="https://example.com").status_code == 400
    assert post(a, "remove").status_code == 303
    assert "Пока ничего не сохранено" in a.get(shelf).text

    case = CASES[0]
    detail = a.get(f"/learn/situations/{case.id}")
    assert f"case:{case.id}" in detail.text
    assert "Перейти к своей ситуации" in detail.text
    assert a.get("/cabinet").text.count("Моя библиотека") == 1
    for url in ["/learn/search", "/cabinet/library"]:
        assert a.get(url).text.count("data-numerology-signature") == 1
    assert a.get(shelf).headers["Cache-Control"] == "no-store"
    assert a.get(shelf).headers["X-Robots-Tag"] == "noindex, nofollow"


def test_library_respects_publication_and_control_flag(tmp_path):
    app = suite(tmp_path)
    reader = Client(app, Response)
    signup(reader, "reader_owner")
    shelf = "/cabinet/library"
    key = "article:dnevnik-vmesto-prognoza"
    assert reader.post(shelf + "/item", data={"csrf": csrf(reader.get("/cabinet")),
                       "item": key, "action": "save"}).status_code == 303
    assert "Дневник вместо прогноза" in reader.get(shelf).text
    with sqlite3.connect(tmp_path / "portal.sqlite") as connection:
        connection.execute("UPDATE num_admin_article SET published_at=NULL WHERE slug=?", (key.split(":")[1],))
    result = reader.get(shelf)
    assert "Материал недоступен" in result.text and "Дневник вместо прогноза" not in result.text
    assert "Дневник вместо прогноза" not in reader.get("/learn/search?kind=article").text
    assert reader.post(shelf + "/item", data={"csrf": csrf(result),
                       "item": key, "action": "done"}).status_code == 404
    admin = reader.get("/admin")
    assert reader.post("/admin/features", data={"csrf": csrf(admin), "key": "public_library",
                       "enabled": "0"}).status_code == 303
    assert reader.get("/learn/search").status_code == 404
    result = reader.get(shelf)
    assert result.status_code == 200
    assert reader.post(shelf + "/item", data={"csrf": csrf(result),
                       "item": key, "action": "remove"}).status_code == 303
    assert "Пока ничего не сохранено" in reader.get(shelf).text
