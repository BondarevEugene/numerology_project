"""Learning catalog: complete localized release, editorial safety and public navigation."""
import copy
import html
import json
import re
import sqlite3
from pathlib import Path

import pytest
from werkzeug.test import Client
from werkzeug.wrappers import Response

from learning_collections import (
    FIELDS, LOCALES, ROUTES, article_map, bundle, effective_catalog, search,
    sitemap_paths, validate_catalog,
)
from test_num_release_editorial import csrf, signup, suite


def test_complete_edition_and_fallback():
    items = bundle()
    assert len(items) == 10
    assert len(article_map(items)) == 100
    assert len({item["id"] for _, item in search(items, locale="ru")}) == 100
    assert len(set(sitemap_paths())) == 111
    for number in ROUTES:
        assert len(search(items, locale="ru", number=number)) == 30
    assert set.union(*(set(route) for route in ROUTES.values())) == {x["id"] for x in items}
    bad = copy.deepcopy(items)
    del bad[0]["articles"][0]["title"]["uk"]
    with pytest.raises(ValueError):
        validate_catalog(bad)
    bad = copy.deepcopy(items)
    bad[0]["articles"][0]["sources"][0]["url"] = "https://user:password@example.org"
    with pytest.raises(ValueError):
        validate_catalog(bad)
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    assert effective_catalog(lambda: db) == items
    db.execute("CREATE TABLE num_learning_live(domain,article,content)")
    db.execute("INSERT INTO num_learning_live VALUES(?,?,?)",
               (items[0]["id"], items[0]["articles"][0]["id"], "{invalid"))
    assert effective_catalog(lambda: db) == items
    db.close()


def test_all_localized_routes(tmp_path):
    app = suite(tmp_path)
    client = Client(app, Response)
    for language in LOCALES:
        for domain in bundle():
            path = "/learn/collections/" + domain["id"]
            page = client.get(path + "?lang=" + language)
            assert page.status_code == 200, path
            assert domain["title"][language] in html.unescape(page.text)
            for article in domain["articles"]:
                detail = client.get(path + "/" + article["id"] + "?lang=" + language)
                assert detail.status_code == 200, article["id"]
                assert f'<html lang="{language}">' in detail.text
                decoded = html.unescape(detail.text)
                for field in FIELDS:
                    assert article[field][language] in decoded, (article["id"], field, language)
                assert all(source["url"] in decoded for source in article["sources"])
                assert detail.headers.get("Set-Cookie") is None
    home = client.get("/learn/collections")
    assert home.status_code == 200 and home.headers.get("Set-Cookie") is None
    assert home.headers["X-Robots-Tag"] == "index, follow"
    for number in ROUTES:
        assert "/learn/collections?number=" in client.get(f"/learn/numbers/{number}").text
        page = client.get(f"/learn/collections?number={number}")
        assert page.status_code == 200
        assert page.headers["X-Robots-Tag"] == "noindex, nofollow"
        assert all("/learn/collections/" + domain["id"] in page.text for domain in bundle())
    for query, status in (("?number=0", 400), ("?lang=xx", 400), ("?number=1&number=2", 400),
                          ("?subject=unknown", 404), ("?page=999", 404)):
        assert client.get("/learn/collections" + query).status_code == status
    assert client.get("/learn/collections/unknown").status_code == 404
    assert all(path in client.get("/sitemap.xml").text for path in sitemap_paths())


def test_editorial_draft_publish_reset(tmp_path):
    app = suite(tmp_path)
    owner, reader = Client(app, Response), Client(app, Response)
    signup(owner, "learning_owner")
    signup(reader, "learning_reader")
    domain = bundle()[0]
    article = domain["articles"][0]
    suffix = "/" + domain["id"] + "/" + article["id"]
    path, public = "/admin/learning" + suffix, "/learn/collections" + suffix
    marker = "Синтетическая тестовая редакция для читателя"
    def revision(page):
        return re.search(r'name="revision" value="([^"]+)"', page.text)[1]
    page = owner.get(path)
    assert page.status_code == 200
    assert reader.get(path).status_code == 404
    values = {field: article[field]["ru"] for field in FIELDS}
    values["title"] = marker
    values["sources"] = "\n".join(x["title"] + " | " + x["url"] for x in article["sources"])
    form = {"csrf": csrf(page), "revision": revision(page), "action": "save", **values}
    assert owner.post(path, data=form).status_code == 303
    assert marker not in reader.get(public).text
    assert owner.post(path, data=form).status_code == 409
    page = owner.get(path)
    proof = {"csrf": csrf(page), "revision": revision(page), "action": "publish"}
    assert owner.post(path, data=proof).status_code == 400
    assert owner.post(path, data={**proof, "confirm": "1"}).status_code == 303
    assert marker in reader.get(public).text
    assert article["title"]["uk"] in html.unescape(reader.get(public + "?lang=uk").text)
    page = owner.get(path)
    imported = copy.deepcopy(article)
    imported["sources"][0]["url"] = "http://example.org"
    assert owner.post(path, data={"csrf": csrf(page), "revision": revision(page),
                                  "action": "import", "article_json": json.dumps(imported)}).status_code == 400
    result = json.loads(owner.get("/admin/learning/export").text)
    assert article_map(result)[(domain["id"], article["id"])]["title"]["ru"] == marker
    assert owner.post(path, data={"csrf": csrf(page), "revision": revision(page),
                                 "action": "reset", "confirm": "1"}).status_code == 303
    assert marker not in reader.get(public).text
    db = sqlite3.connect(tmp_path / "portal.sqlite")
    assert db.execute("SELECT count(*) FROM num_learning_live").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM num_learning_revision").fetchone()[0] == 3
    db.close()


def test_runtime_allowlist():
    root = Path(__file__).resolve().parents[1]
    docker = (root / "Dockerfile.numerology-suite").read_text()
    ignore = (root / "Dockerfile.numerology-suite.dockerignore").read_text()
    for name in ("learning_collections.py", "learning_collections_v1.json", "legal_center.py", "legal_content.py"):
        path = "development_portal/" + name
        assert path in docker
        assert "!" + path in ignore


def test_saved_article_is_private_and_feature_gate(tmp_path):
    app = suite(tmp_path)
    a, b = Client(app, Response), Client(app, Response)
    signup(a, "study_owner")
    signup(b, "study_reader")
    domain = bundle()[0]
    item = domain["articles"][0]
    key = f"study:{domain['id']}.{item['id']}"
    detail = f"/learn/collections/{domain['id']}/{item['id']}"
    shelf = "/cabinet/library"
    assert "Найдено: 100" in a.get("/learn/search?kind=study").text
    assert a.get(detail + "?lang=uk").status_code == 200
    data = {"csrf": csrf(a.get("/cabinet")), "item": key, "action": "save",
            "lang": "uk", "destination": "source"}
    assert a.post(shelf + "/item", data={**data, "lang": "bad"}).status_code == 400
    assert "Пока ничего не сохранено" in a.get(shelf).text
    assert a.post(shelf + "/item", data=data).headers["Location"] == detail + "?lang=uk"
    assert item["title"]["ru"] in html.unescape(a.get(shelf).text)
    assert "Пока ничего не сохранено" in b.get(shelf).text
    assert a.post(shelf + "/item", data={**data, "action": "done"}).status_code == 303
    assert "Прочитано" in a.get(shelf + "?state=done").text
    assert a.post("/admin/features", data={"csrf": csrf(a.get("/admin")), "key": "public_library",
                                          "enabled": "0"}).status_code == 303
    assert b.get(detail).status_code == 404
    assert "/learn/collections" not in b.get("/sitemap.xml").text
    assert a.post(shelf + "/item", data={**data, "action": "remove", "destination": "shelf"}).status_code == 303
