"""End-to-end editorial, visibility, and separation checks on synthetic accounts."""
import re
from pathlib import Path

from werkzeug.test import Client
from werkzeug.wrappers import Response

from numerology_suite import create_app


def csrf(page):
    return re.search(r'name="csrf" value="([^"]+)"', page.text)[1]


def signup(client, login):
    response = client.post("/register", data={
        "csrf": csrf(client.get("/register")), "login": login,
        "password": "only-test-password-abc", "invite": "test-only-invite-long",
    })
    assert response.status_code == 303


def suite(tmp_path):
    return create_app({
        "TESTING": True, "DATABASE": str(tmp_path / "portal.sqlite"),
        "SECRET_KEY": "hypothetical-test-key-" + "z" * 30,
        "PILOT_CODE": "test-only-invite-long", "SESSION_COOKIE_SECURE": False,
        "NUMEROLOGY_ADMIN_OWNER_ID": "1",
    })


def test_editorial_publish_rollback_and_privacy(tmp_path):
    from numerology_bot.knowledge_store import open_knowledge
    app = suite(tmp_path)
    owner = Client(app, Response)
    other = Client(app, Response)
    signup(owner, "qa_owner")
    signup(other, "qa_reader")
    path = "/admin/knowledge?number=8"
    page = owner.get(path)
    assert page.status_code == 200
    assert other.get(path).status_code == 403
    assert Path(tmp_path / "numerology-knowledge-v1.sqlite3").exists()
    row = open_knowledge(tmp_path / "numerology-knowledge-v1.sqlite3")[8]
    marker = "Синтетическая тестовая редакция: практика про распределение задач."
    values = {f"{key}_{i}": value for key in ("depth", "practice", "cases")
              for i, value in enumerate(row[key])}
    values.update({"matrix_" + k: v for k, v in row["matrix"].items()})
    values["depth_0"] = marker
    original_hash = re.search(r'name="source_hash" value="([^"]+)"', page.text)[1]
    new = {"csrf": csrf(page), "source_hash": original_hash, "revision": "0", "action": "save", **values}
    assert other.post(path, data={**new, "csrf": csrf(other.get("/cabinet"))}).status_code == 403
    assert owner.post(path, data=new).status_code == 303
    assert marker not in other.get("/learn/numbers/8").text
    page = owner.get(path)
    proof = {"csrf": csrf(page), "source_hash": original_hash, "revision": 1, "action": "publish"}
    assert owner.post(path, data=proof).status_code == 409
    assert owner.post(path, data={**proof, "confirm": "1"}).status_code == 303
    assert marker in other.get("/learn/numbers/8").text
    current = owner.get(path)
    assert owner.post(path, data=new).status_code == 409  # stale original hash
    source_hash = re.search(r'name="source_hash" value="([^"]+)"', current.text)[1]
    assert owner.post(path, data={"csrf": csrf(current), "source_hash": source_hash,
                      "revision": 0, "publication": 1, "action": "restore", "confirm": 1}).status_code == 303
    assert marker in other.get("/learn/numbers/8").text
    assert owner.post(path, data={"csrf": csrf(current), "source_hash": source_hash,
                      "revision": 1, "action": "publish", "confirm": 1}).status_code == 303
    assert marker not in other.get("/learn/numbers/8").text
    assert open_knowledge(tmp_path / "numerology-knowledge-v1.sqlite3")[8]["base"] == row["base"]


def test_index_only_public_and_feature_gate(tmp_path):
    app = suite(tmp_path)
    anon = Client(app, Response)
    for path in ["/", "/learn", "/learn/numbers/8", "/learn/matrix", "/learn/evidence",
                 "/learn/situations", "/learn/practice", "/atlas", "/articles"]:
        result = anon.get(path)
        assert result.status_code == 200, path
        assert result.headers["X-Robots-Tag"] == "index, follow", path
        assert result.headers.get("Set-Cookie") is None, path
    assert anon.get("/learn/matrix?cell=4&count=0").headers["X-Robots-Tag"] == "noindex, nofollow"
    assert anon.get("/numerology/").headers["X-Robots-Tag"] == "noindex, nofollow"
    assert anon.get("/admin").headers["X-Robots-Tag"] == "noindex, nofollow"
    xml_before = anon.get("/sitemap.xml").text
    assert "/learn/numbers/9" in xml_before and "/cabinet" not in xml_before and "/admin" not in xml_before
    owner = Client(app, Response)
    signup(owner, "qa_owner")
    token = csrf(owner.get("/admin"))
    assert owner.post("/admin/features", data={"csrf": token, "key": "public_library", "enabled": "0"}).status_code == 303
    assert anon.get("/learn").status_code == 404
    assert "/learn/" not in anon.get("/sitemap.xml").text
    assert owner.post("/admin/features", data={"csrf": token, "key": "public_library", "enabled": "1"}).status_code == 303
    assert anon.get("/learn").status_code == 200
