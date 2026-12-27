"""Thirty-day voluntary route: existing goal/journal, privacy, real observations."""
import re
import sqlite3
from datetime import timedelta

from app import create_app
from development_vector import ANCHORS, plan_steps
from personality_lab import today

PATH = "/cabinet/development-vector"


def token(client, path):
    return re.search(rb'name="csrf" value="([^"]+)"', client.get(path).data)[1].decode()


def register(client, login):
    assert client.post("/register", data={"csrf":token(client,"/register"),"login":login,
                       "password":"long-vector-password","invite":"vector-test-invite"}).status_code == 303


def test_vector_lifecycle(tmp_path, monkeypatch):
    dbpath = tmp_path/"vector.sqlite"
    app=create_app({"TESTING":True,"SECRET_KEY":"x"*48,"PILOT_CODE":"vector-test-invite",
                    "DATABASE":str(dbpath),"SUITE_ENABLED":True,"SESSION_COOKIE_SECURE":False})
    owner,other=app.test_client(),app.test_client()
    assert owner.get(PATH).status_code == 302
    register(owner,"vector-owner")
    register(other,"vector-other")
    assert "Персональный вектор" in owner.get("/cabinet/change-route").text
    lab="/cabinet/personality-lab"
    now=today()
    assert owner.post(lab,data={"csrf":token(owner,lab),"action":"save","day":now.isoformat(),
                                "rating_work":"0","rating_learning":"7","consent":"1"}).status_code == 303
    assert "Работа и реализация — 0/10" in owner.get(PATH).text
    csrf=token(owner,PATH)
    data={"csrf":csrf,"action":"start","domain":"work","title":"Проверочная цель","consent":"1"}
    assert owner.post(PATH,data={**data,"domain":"bad"}).status_code==400
    assert owner.post(PATH,data={**data,"consent":"0"}).status_code==400
    assert owner.post(PATH,data=data).status_code==303
    assert owner.post(PATH,data=data).status_code==400
    with sqlite3.connect(dbpath) as c:
        vid,goal=c.execute("SELECT id,goal_id FROM development_vector").fetchone()
        assert c.execute("SELECT count(*) FROM development_vector_day").fetchone()[0]==30
        assert c.execute("SELECT count(*) FROM personality_experiment").fetchone()[0]==0
        assert c.execute("SELECT basis_value FROM development_vector").fetchone()[0]==0
    assert "Проверочная цель" in owner.get(PATH).text
    assert "Проверочная цель" in owner.get("/cabinet/change-route").text
    assert "Проверочная цель" not in other.get(PATH).text
    assert other.get(PATH+f"?plan={vid}").status_code==404
    mark={"csrf":csrf,"action":"mark","plan":vid,"ordinal":"1","status":"tried",
          "observation":"Моя реальная заметка","consent":"1"}
    assert other.post(PATH,data={**mark,"csrf":token(other,PATH)}).status_code==404
    assert owner.post(PATH,data={**mark,"ordinal":"2"}).status_code==400
    assert owner.post(PATH,data=mark).status_code==303
    assert owner.post(PATH,data={**mark,"observation":"Уточнённая заметка"}).status_code==303
    with sqlite3.connect(dbpath) as c:
        assert c.execute("SELECT count(*) FROM personality_experiment").fetchone()[0]==1
        assert c.execute("SELECT count(*) FROM change_goal_experiment WHERE goal_id=?",(goal,)).fetchone()[0]==1
    assert "Уточнённая заметка" in owner.get(lab).text
    assert "Уточнённая заметка" not in other.get(lab).text
    edit={"csrf":csrf,"action":"edit_step","plan":vid,"ordinal":"2","step":"Мой индивидуальный шаг"}
    assert owner.post(PATH,data=edit).status_code==303
    assert owner.post(PATH,data={**edit,"ordinal":"1"}).status_code==400
    review={"csrf":csrf,"action":"review","plan":vid,"week":"1","insight":"Мой вывод","next_step":"Продолжу","consent":"1"}
    assert owner.post(PATH,data=review).status_code==400
    monkeypatch.setattr("development_vector.today",lambda:now+timedelta(days=6))
    assert owner.post(PATH,data=review).status_code==303
    assert "Мой вывод" in owner.get(PATH).text
    assert owner.post(PATH,data={"csrf":csrf,"action":"status","plan":vid,"status":"paused"}).status_code==303
    assert owner.post(PATH,data=mark).status_code==400
    assert owner.post(PATH,data={"csrf":csrf,"action":"delete","plan":vid,"confirm":"1"}).status_code==303
    assert "Мой вывод" not in owner.get(PATH).text
    assert "Уточнённая заметка" in owner.get(lab).text
    assert "Проверочная цель" in owner.get("/cabinet/change-route").text


def test_every_domain_has_thirty_bounded_steps():
    for domain in ANCHORS:
        result=plan_steps(domain)
        assert len(result)==len(set(result))==30
        assert all(0<len(item)<=300 for item in result)
    assert plan_steps("work") != plan_steps("learning")
