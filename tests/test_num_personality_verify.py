import re
import sqlite3
from datetime import timedelta

from app import create_app
from personality_lab import today
from personality_verify import HYPOTHESES
from decision_lenses import decision_lenses
from situation_cases import CASES

PATH="/cabinet/personality-verify"


def token(client,path):
    return re.search(rb'name="csrf" value="([^"]+)"', client.get(path).data)[1].decode()


def register(client,login):
    assert client.post("/register",data={"csrf":token(client,"/register"),"login":login,
                      "password":"long-hypothesis-password","invite":"hypothesis-test-invite"}).status_code==303


def test_private_hypotheses(tmp_path):
    dbpath=tmp_path/"hypothesis.sqlite"
    app=create_app({"TESTING":True,"SECRET_KEY":"x"*48,"PILOT_CODE":"hypothesis-test-invite",
                    "DATABASE":str(dbpath),"SUITE_ENABLED":True,"SESSION_COOKIE_SECURE":False})
    owner,other=app.test_client(),app.test_client()
    assert owner.get(PATH).status_code==302
    register(owner,"hypothesis-owner")
    register(other,"hypothesis-other")
    assert "Сначала выбери свой портрет" in owner.get(PATH).text
    with sqlite3.connect(dbpath) as c:
        uid=c.execute("SELECT id FROM account WHERE login='hypothesis-owner'").fetchone()[0]
        eid=c.execute("INSERT INTO numerology_reading(user_id,birth,saved) VALUES(?,?,?)",(uid,"1990-07-17","test")).lastrowid
    select="/cabinet/personality-map/portrait"
    assert owner.post(select,data={"csrf":token(owner,"/cabinet"),"action":"select","reading":eid,"confirm":"1"}).status_code==303
    assert "ЧИСЛО 8" in owner.get(PATH).text
    assert HYPOTHESES[8][0] in owner.get(PATH).text
    payload={"csrf":token(owner,PATH),"action":"save","item":"1","number":"8","revision":"1",
             "day":today().isoformat(),"verdict":"different","evidence":"Конкретное несовпадение","consent":"1"}
    assert owner.post(PATH,data={**payload,"evidence":""}).status_code==400
    assert owner.post(PATH,data={**payload,"number":"5"}).status_code==400
    assert owner.post(PATH,data={**payload,"day":(today()+timedelta(days=1)).isoformat()}).status_code==400
    assert owner.post(PATH,data=payload).status_code==303
    assert owner.post(PATH,data={**payload,"verdict":"mixed"}).status_code==303
    with sqlite3.connect(dbpath) as c:
        oid=c.execute("SELECT id FROM personality_hypothesis_observation").fetchone()[0]
        assert c.execute("SELECT count(*) FROM personality_hypothesis_observation").fetchone()[0]==1
    assert "Конкретное несовпадение" in owner.get(PATH).text
    assert "Конкретное несовпадение" not in other.get(PATH).text
    deldata={"action":"delete","observation":oid,"confirm":"1"}
    assert other.post(PATH,data={**deldata,"csrf":token(other,"/cabinet")}).status_code==404
    assert owner.post(PATH,data={**deldata,"csrf":payload["csrf"]}).status_code==303
    assert "Конкретное несовпадение" not in owner.get(PATH).text


def test_complete_atlas_and_hypothesis_catalog(tmp_path):
    assert len(CASES)==188
    for case in CASES:
        lenses=decision_lenses(case)
        assert len(lenses["biases"])==2
        assert len(lenses["options"])==3
        assert lenses["options"][0][1]==case.question
        assert lenses["options"][1][1]==case.step
    assert len(HYPOTHESES)==9 and all(len(v)==6 for v in HYPOTHESES.values())
    app=create_app({"TESTING":True,"SECRET_KEY":"x"*48,"PILOT_CODE":"hypothesis-test-invite",
                    "DATABASE":str(tmp_path/"atlas.sqlite"),"SUITE_ENABLED":True,"SESSION_COOKIE_SECURE":False})
    reader=app.test_client()
    case=CASES[0]
    body=reader.get("/learn/situations/"+case.id)
    assert body.status_code==200 and "Три возможных направления" in body.text
    assert decision_lenses(case)["biases"][0].title in body.text
    register(reader,"atlas-owner")
    private=reader.get("/cabinet/situations?case="+case.id)
    assert private.status_code==200 and "Три возможных направления" in private.text
    assert "case="+case.id in private.text
