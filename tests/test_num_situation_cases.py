"""Editorial catalogue completeness and authenticated case navigation."""
import re
import sqlite3
from collections import Counter

from app import create_app
from reflection_point import SOURCES, allowed_sources
from situation_cases import BY_CASE, CASES
from situation_library import TOPICS, search_cases


def test_all_188_cases_have_unique_substance_and_sources():
    assert len(CASES) == len(BY_CASE) == 188
    assert len({c.title for c in CASES}) == len({c.situation for c in CASES}) == 188
    assert len({c.question for c in CASES}) == len({c.step for c in CASES}) == 188
    assert sorted(Counter(c.topic for c in CASES).values()) == [23]*4+[24]*4
    assert {c.topic for c in CASES} == {t[0] for t in TOPICS}
    assert {c.source for c in CASES} <= set(allowed_sources(False))
    assert all(SOURCES[c.source][2].startswith("https://") for c in CASES)
    assert all(c.tension and len(c.title)<=100 and len(c.question)<=500 for c in CASES)
    assert BY_CASE["relationships-01"] in search_cases("relationships","выходные")
    assert not search_cases("money","выходные")
    assert not search_cases(None,"zzzzzz")


def test_catalog_entrypoint_search_paging_and_prefill(tmp_path):
    app=create_app({"TESTING":True,"SECRET_KEY":"x"*40,"PILOT_CODE":"scenario-invite-test",
                    "DATABASE":str(tmp_path/"cases.sqlite"),"SUITE_ENABLED":True,
                    "SESSION_COOKIE_SECURE":False})
    c=app.test_client()
    path="/cabinet/situations"
    assert c.get(path).status_code==302
    csrf=re.search(rb'name="csrf" value="([^"]+)"',c.get("/register").data).group(1).decode()
    assert c.post("/register",data={"csrf":csrf,"login":"scenario-user","password":"private-strong-password",
                                   "invite":"scenario-invite-test"}).status_code==303
    response=c.get(path)
    assert response.status_code==200 and "188 вымышленных".encode() in response.data
    assert response.data.count("Разобрать ситуацию".encode())==12
    assert c.get(path+"?page=16").data.count("Разобрать ситуацию".encode())==8
    assert c.get(path+"?page=17").status_code==404
    assert c.get(path+"?topic=&q=выходные").status_code==200
    assert c.get(path+"?topic=relationships&q=выходные").status_code==200
    # Render every detailed case, including source and original fictional context.
    for case in CASES:
        html=c.get(path+"?case="+case.id)
        assert html.status_code==200
        assert case.question.encode() in html.data
        assert SOURCES[case.source][2].encode() in html.data
    assert c.get(path+"?case=no-such-case").status_code==404
    journal=c.get("/cabinet/reflection?case=relationships-01")
    assert BY_CASE["relationships-01"].title.encode() in journal.data
    assert BY_CASE["relationships-01"].question.encode() in journal.data
    assert BY_CASE["relationships-01"].situation.encode() not in journal.data
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        assert conn.execute("SELECT COUNT(*) FROM reflection_entry").fetchone()[0]==0
