"""The public encyclopedia reuses approved content; no personal queries."""
import re
from html import unescape

import pytest
from app import create_app
from numerology_bot.knowledge_store import seed_rows
from public_encyclopedia import PUBLIC_ENDPOINTS, register
from situation_cases import BY_CASE, CASES
from situation_library import TOPICS


class ReadOnlyCatalog:
    def __init__(self):
        self.calls = 0

    async def get(self):
        self.calls += 1
        return seed_rows(), "neon"


@pytest.fixture()
def encyclopedia(tmp_path):
    catalog = ReadOnlyCatalog()
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "l" * 40,
        "PILOT_CODE": "test-encyclopedia-invite",
        "DATABASE": str(tmp_path / "public-learn.sqlite"),
        "SUITE_ENABLED": True,
        "SESSION_COOKIE_SECURE": False,
    })
    app.config["KNOWLEDGE_CATALOG"] = catalog
    if PUBLIC_ENDPOINTS[0] not in app.view_functions:
        def forbidden():
            raise AssertionError("The public encyclopedia must not access account DB")
        register(app, forbidden)
    return app, catalog


def text(response):
    assert response.status_code == 200
    return unescape(response.get_data(as_text=True))


def test_open_index_and_all_number_articles(encyclopedia):
    app, catalog = encyclopedia
    client = app.test_client()
    page = text(client.get("/learn"))
    assert catalog.calls == 1
    assert "/learn/matrix" in page and "/learn/situations" in page
    assert "/learn/practice" in page and "/learn/evidence" in page
    assert "/articles" in page and "188" in page and "72" in page
    assert "Регистрация" not in page and 'name="birth"' not in page
    data = seed_rows()
    for number in range(1, 10):
        assert f"/learn/numbers/{number}" in page
        article = text(client.get(f"/learn/numbers/{number}"))
        assert data[number]["base"]["title"] in article
        assert len(re.findall(r'id="theme-\d+"', article)) == 8
        for depth, practice in zip(data[number]["depth"], data[number]["practice"], strict=True):
            assert depth in article and practice in article
        assert "не результат теста" in article.lower()
        assert "не определяет, кто ты" in article
    assert catalog.calls == 10
    assert client.get("/learn/numbers/0").status_code == 404
    assert client.get("/learn/numbers/10").status_code == 404


def test_all_matrix_variants_and_practices(encyclopedia):
    app, _ = encyclopedia
    client = app.test_client()
    rows = seed_rows()
    for cell in range(1, 10):
        for count, band in enumerate(("empty", "one", "two", "many")):
            page = text(client.get(f"/learn/matrix?cell={cell}&count={count}"))
            assert rows[cell]["matrix"][band] in page
            assert rows[cell]["matrix"]["title"] in page
            assert "не психоматрица посетителя" in page
            assert 'name="birth"' not in page and 'type="date"' not in page
        practice = text(client.get(f"/learn/practice?number={cell}"))
        assert practice.count('class="pe-reading pe-practice-card"') == 8
        assert all(item in practice for item in rows[cell]["practice"])
    assert client.get("/learn/matrix?cell=10").status_code == 404
    assert client.get("/learn/matrix?cell=1&count=4").status_code == 404
    assert client.get("/learn/matrix?cell=1&cell=2").status_code == 400
    assert client.get("/learn/practice?number=xyz").status_code == 400


def test_all_fictional_cases_are_reachable_and_searchable(encyclopedia):
    app, catalog = encyclopedia
    client = app.test_client()
    case_ids = set()
    pages = (len(CASES) + 11) // 12
    for page_number in range(1, pages + 1):
        page = text(client.get(f"/learn/situations?page={page_number}"))
        case_ids.update(re.findall(r'href="/learn/situations/([^"#?]+)"', page))
    assert case_ids == set(BY_CASE)
    assert len(case_ids) == 188
    assert catalog.calls == 0
    for topic in TOPICS:
        page = text(client.get("/learn/situations", query_string={"topic": topic[0]}))
        assert topic[2] in page
        ids = set(re.findall(r'href="/learn/situations/([^"#?]+)"', page))
        assert ids and all(BY_CASE[key].topic == topic[0] for key in ids)
    chosen = CASES[0]
    page = text(client.get("/learn/situations", query_string={"q": chosen.title}))
    assert chosen.id in page
    case = text(client.get("/learn/situations/" + chosen.id))
    for item in (chosen.title, chosen.situation, chosen.tension, chosen.question, chosen.step):
        assert item in case
    assert "ВЫМЫШЛЕННАЯ ИСТОРИЯ" in case and "не является происхождением" in case
    assert client.get("/learn/situations/unknown").status_code == 404
    assert client.get("/learn/situations?topic=unknown").status_code == 404
    assert client.get("/learn/situations?page=999").status_code == 404
    assert client.get("/learn/situations?page=abc").status_code == 400
    assert client.get("/learn/situations?q=" + "x"*121).status_code == 400


def test_public_read_only_safe_html_and_sources(encyclopedia):
    app, catalog = encyclopedia
    client = app.test_client()
    query = '<script>alert("bad")</script>'
    response = client.get("/learn/situations", query_string={"q": query})
    assert response.status_code == 200
    raw = response.get_data(as_text=True)
    assert query not in raw and "&lt;script&gt;" in raw
    assert "Ничего не найдено" in raw
    evidence = text(client.get("/learn/evidence"))
    for phrase in ("не подтверждает", "Самоотчёт", "Арифметика", "не подтверждают"):
        assert phrase in evidence
    assert "ipip.ori.org" in evidence and "onetcenter.org" in evidence and "who.int" in evidence
    assert catalog.calls == 0
    assert client.get("/static/public-encyclopedia.css").status_code == 200
    assert client.post("/learn",data={"birth": "01.01.1990"}).status_code in (400,405)
