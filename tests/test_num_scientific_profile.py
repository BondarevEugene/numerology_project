"""Private profile, source registry and book acceptance via actual Flask routes."""
import re
import sqlite3
from io import BytesIO

import pytest
from app import create_app
from personality_lab import today
from pypdf import PdfReader
from scientific_profile import ITEMS, score

URL="/cabinet/profile"


@pytest.fixture()
def app(tmp_path):
    return create_app({"TESTING":True,"SECRET_KEY":"p"*40,"PILOT_CODE":"test-profile-invite",
                       "DATABASE":str(tmp_path/"profile.sqlite"),"SUITE_ENABLED":True,
                       "SESSION_COOKIE_SECURE":False})


def csrf(client,path):
    return re.search(rb'name="csrf" value="([^"]+)"',client.get(path).data).group(1).decode()


def login(client,name):
    assert client.post("/register",data={"csrf":csrf(client,"/register"),"login":name,
                        "password":"private-profile-test-password","invite":"test-profile-invite"}).status_code==303


def post(client,path=URL,**fields):
    return client.post(path,data={"csrf":csrf(client,path),**fields})


def test_ipip_key():
    assert len(ITEMS)==50
    for trait in range(5):
        assert sum(item[2]==trait for item in ITEMS)==10
    assert [sum(item[2]==trait and item[3]==1 for item in ITEMS) for trait in range(5)]==[5,6,6,2,7]
    assert score({str(i):3 for i in range(1,51)})==[30]*5
    assert score({str(i):5 if item[3]==1 else 1 for i,item in enumerate(ITEMS,1)})==[50]*5
    assert score({str(i):1 if item[3]==1 else 5 for i,item in enumerate(ITEMS,1)})==[10]*5
    with pytest.raises(ValueError):
        score({"1":4})


def test_private_profile(app):
    a,b=app.test_client(),app.test_client()
    assert a.get(URL).status_code==302
    login(a,"alice")
    login(b,"bob")
    assert "Психологический профиль".encode() in a.get("/cabinet").data
    assert post(a,action="draft",locale="ru",adult="1",consent="1",q1="4").status_code==303
    assert b"1/50" in a.get(URL).data
    assert b"1/50" not in b.get(URL).data
    assert post(a,action="finish",locale="ru",adult="1",consent="1",q1="4").status_code==200
    assert post(a,action="finish",locale="en",adult="1",consent="1").status_code==400
    fields={f"q{i}":"5" if item[3]==1 else "1" for i,item in enumerate(ITEMS,1)}
    assert post(a,action="finish",locale="ru",adult="1",consent="1",**fields).status_code==303
    assert b"50<small>/50" in a.get(URL).data
    assert b"50<small>/50" not in b.get(URL).data
    assert b.get(URL+"?result=1").status_code==404
    assert post(b,action="delete_result",result=1,confirm="1").status_code==404
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        assert conn.execute("SELECT COUNT(*) FROM profile_ipip_draft").fetchone()[0]==0
    assert post(a,action="preferences",interest=["creative"],value=["growth","family"],note="Свой выбор",
                consent="1").status_code==303
    assert "Свой выбор".encode() in a.get(URL).data
    assert "Свой выбор".encode() not in b.get(URL).data


def test_library_and_selective_pdf(app,tmp_path):
    a,b=app.test_client(),app.test_client()
    login(a,"owner")
    login(b,"other")
    library="/cabinet/situations"
    assert a.get(library).status_code==200
    for t in ("relationships","conflict","money","career","responsibility","change","stress","meaning"):
        assert a.get(library+"?topic="+t).status_code==200
    assert a.get(library+"?topic=other").status_code==404
    day=today().isoformat()
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        uid=conn.execute("SELECT id FROM account WHERE login='owner'").fetchone()[0]
        other=conn.execute("SELECT id FROM account WHERE login='other'").fetchone()[0]
        conn.executemany("INSERT INTO personality_checkin VALUES(?,?,?,?,?)",
                         [(uid,day,"clarity",7,day),(other,day,"clarity",10,day)])
        conn.executemany("INSERT INTO reflection_entry(user_id,title,situation,question,status,created,updated,decision) "
                         "VALUES(?,?,?,'','closed',?,?,?)",
                         [(uid,"SECRET TITLE","SECRET SITUATION",day,day,"Мой осознанный вывод"),
                          (other,"PRIVATE","PRIVATE",day,day,"Чужой вывод")])
    assert post(a,action="preferences",interest=["creative"],value=["growth"],note="Моя цель",
                consent="1").status_code==303
    fields={f"q{i}":"3" for i in range(1,51)}
    assert post(a,action="finish",locale="ru",adult="1",consent="1",**fields).status_code==303
    book="/cabinet/development-book"
    assert post(a,book,days=30,section="decisions").status_code==400
    r=post(a,book,days=30,section=["profile","checkins","experiments","decisions"],consent="1")
    assert r.status_code==200 and r.mimetype=="application/pdf"
    assert r.headers["Cache-Control"]=="no-store"
    pdf=PdfReader(BytesIO(r.data))
    text="\n".join(p.extract_text() for p in pdf.pages)
    assert len(pdf.pages)>=5
    assert "Мой осознанный вывод" in text and "Моя цель" in text
    assert "SECRET TITLE" not in text and "SECRET SITUATION" not in text and "Чужой вывод" not in text
    r=post(a,book,days=30,section="checkins",consent="1")
    text="\n".join(p.extract_text() for p in PdfReader(BytesIO(r.data)).pages)
    assert "Мой осознанный вывод" not in text and "Моя цель" not in text
    assert "Восемь сфер" in text
