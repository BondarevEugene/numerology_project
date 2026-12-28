"""End-to-end private reflection worksheet, comparison, history and export."""
import re
import sqlite3
from datetime import timedelta

import pytest
from account_security import export_account
from app import create_app
from decision_workshop import STATES, overview, today
from situation_cases import CASES

BASE = "/cabinet/decisions"
REFLECTION = "/cabinet/reflection"


@pytest.fixture()
def app(tmp_path):
    return create_app({"TESTING": True, "SUITE_ENABLED": True,
                       "SECRET_KEY": "d"*40, "PILOT_CODE": "decisions-test-invite",
                       "DATABASE": str(tmp_path/"decisions.db"),
                       "SESSION_COOKIE_SECURE": False, "REFLECTION_WORKER_ENABLED": False})


def csrf(client, url=REFLECTION):
    return re.search(rb'name="csrf" value="([^"]+)"', client.get(url).data).group(1).decode()


def login(client, name):
    assert client.post("/register", data={"csrf": csrf(client, "/register"), "login": name,
                       "password": "decision-test-passphrase", "invite": "decisions-test-invite"}).status_code == 303


def entry(client, title="Личная дилемма"):
    assert client.post(REFLECTION, data={"csrf": csrf(client), "action": "create",
                       "title": title, "situation": "Только мой текст", "question": "Что выбрать?"}).status_code == 303


def version(client, path):
    return re.search(rb'name="version" value="([^"]+)"', client.get(path).data).group(1).decode()


def post(client, path, action, **fields):
    return client.post(path, data={"csrf": csrf(client), "consent": "1", "action": action,
                                   "version": version(client, path), **fields})


def draft(client, path, **extra):
    fields = {"facts": "Вижу предложение", "assumptions": "Возможно, ошибаюсь",
              "values_text": "Самостоятельность", "unknowns": "Сроки",
              "option_0_title": "Уточнить", "option_0_benefit": "Больше фактов",
              "option_1_title": "Пауза", "option_1_cost": "Ожидание",
              "case_id": CASES[0].id, **extra}
    return post(client, path, "save", **fields)


def connect(app):
    db = sqlite3.connect(app.config["DATABASE"])
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def test_full_workflow_and_history(app):
    a = app.test_client()
    login(a, "owner")
    entry(a)
    path = BASE + "/1"
    assert "Мастерская решений".encode() in a.get(REFLECTION).data
    assert "Личная дилемма".encode() in a.get(BASE).data
    assert len(CASES) == 188
    assert a.get(path+"?case="+CASES[-1].id).status_code == 200
    assert draft(a, path).status_code == 303
    assert "Больше фактов".encode() in a.get(path).data
    assert "Философский источник".encode() in a.get(path).data
    assert post(a, path, "choose", chosen="2", reason="Причина").status_code == 400
    assert post(a, path, "choose", chosen="1", reason="Мой выбор",
                next_step="Спросить", review_day=today().isoformat()).status_code == 303
    assert draft(a, path).status_code == 409
    assert "Пора вернуться".encode() in a.get(BASE).data
    assert "Можно вернуться к результатам".encode() in a.get("/cabinet/self-discovery").data
    assert post(a, path, "review", outcome="Получил ответ", lesson="Нужны факты").status_code == 303
    assert "Получил ответ".encode() in a.get(path).data
    assert post(a, path, "reopen").status_code == 303
    page = a.get(path).data
    assert "Версия 1".encode() in page and "Получил ответ".encode() in page
    assert "Моя карта вариантов".encode() in page
    with connect(app) as db:
        assert overview(db, 1)[0]["phase"] == "comparing"
        records = export_account(db,1)["records"]
        assert len(records["decision_worksheet"]) == 1
        assert len(records["decision_revision"]) == 1
        assert isinstance(records["development_vector"], list)
        assert records["daily_advice_subscription"] == []
    assert post(a,path,"delete").status_code == 303
    with connect(app) as db:
        assert overview(db,1)[0]["phase"] == "new"
        assert db.execute("SELECT count(*) FROM decision_revision").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM reflection_entry").fetchone()[0] == 1


def test_isolation_consent_csrf_feature_and_cascade(app):
    a = app.test_client()
    b = app.test_client()
    anon = app.test_client()
    assert anon.get(BASE).status_code == 302
    login(a, "owner")
    entry(a)
    login(b, "other")
    entry(b, "Чужая ситуация")
    path = BASE + "/1"
    assert b.get(path).status_code == 404
    assert "Личная дилемма".encode() not in b.get(BASE).data
    assert b.post(path, data={"csrf": csrf(b), "consent": "1", "version": "0",
                              "action": "save"}).status_code == 404
    assert a.post(path, data={"action":"save","version":"0"}).status_code == 400
    assert a.post(path, data={"csrf":csrf(a),"action":"save","version":"0"}).status_code == 400
    assert draft(a,path).status_code == 303
    assert draft(b,BASE+"/2").status_code == 303
    with connect(app) as db:
        assert len(export_account(db,2)["records"]["decision_worksheet"]) == 1
        assert export_account(db,2)["records"]["decision_worksheet"][0]["entry_id"] == 2
    assert a.post(REFLECTION, data={"csrf":csrf(a), "action":"delete","confirm":"1","entry":1}).status_code == 303
    assert a.get(path).status_code == 404
    with connect(app) as db:
        assert db.execute("SELECT count(*) FROM decision_worksheet").fetchone()[0] == 1
        db.execute("DELETE FROM account WHERE id=2")
        assert db.execute("SELECT count(*) FROM decision_worksheet").fetchone()[0] == 0


def test_validation_conflicts_and_draft(app):
    a=app.test_client()
    login(a,"owner")
    entry(a)
    path=BASE+"/1"
    assert a.get(path+"?case=bad").status_code == 404
    assert draft(a,path,case_id="bad").status_code == 400
    assert draft(a,path,option_1_title="уточнить").status_code == 400
    assert draft(a,path,facts="а"*1001).status_code == 400
    assert draft(a,path,option_2_title="",option_2_cost="Нет заголовка").status_code == 400
    assert post(a,path,"save",facts="<script>alert(1)</script>").status_code == 303
    assert b"<script>alert(1)</script>" not in a.get(path).data
    assert post(a,path,"choose",chosen="0",reason="Один").status_code == 400
    old=version(a,path)
    assert draft(a,path).status_code == 303
    assert a.post(path,data={"csrf":csrf(a),"consent":"1","version":old,"action":"save"}).status_code == 409
    assert post(a,path,"choose",chosen="0",reason="Решение",review_day=(today()+timedelta(days=91)).isoformat()).status_code == 400
    assert post(a,path,"choose",chosen="0",reason="Решение").status_code == 303
    assert post(a,path,"review",outcome="").status_code == 400
    with connect(app) as db:
        assert overview(db,1)[0]["phase"] == "chosen"
        assert set(STATES) == {"new","exploring","comparing","chosen","reviewed"}


def test_reflection_feature_disables_both_routes_without_removing_data(app):
    a=app.test_client()
    login(a,"owner")
    entry(a)
    path=BASE+"/1"
    assert draft(a,path).status_code == 303
    with connect(app) as db:
        db.execute("INSERT INTO num_admin_feature VALUES('reflection',0)")
    assert a.get(BASE).status_code == 404
    assert a.get(path).status_code == 404
    assert a.post(path,data={"csrf":"bad","action":"delete"}).status_code == 404
    assert "Мои решения и итоги".encode() not in a.get("/cabinet/self-discovery").data
    with connect(app) as db:
        assert db.execute("SELECT count(*) FROM decision_worksheet").fetchone()[0] == 1
        db.execute("UPDATE num_admin_feature SET enabled=1 WHERE key='reflection'")
    assert a.get(path).status_code == 200


def test_book_opt_in_and_archived_results(app):
    from io import BytesIO

    from development_book import selected_data
    from pypdf import PdfReader

    a=app.test_client()
    b=app.test_client()
    login(a,"owner")
    entry(a)
    login(b,"other")
    entry(b)
    path=BASE+"/1"
    assert draft(a,path).status_code == 303
    assert post(a,path,"choose",chosen="0",reason="Уникальная причина").status_code == 303
    assert post(a,path,"review",outcome="Проверенный результат",lesson="Личный вывод").status_code == 303
    assert post(a,path,"reopen").status_code == 303
    assert draft(a,path).status_code == 303
    assert post(a,path,"choose",chosen="1",reason="Незавершённый выбор").status_code == 303
    assert draft(b,BASE+"/2").status_code == 303
    assert post(b,BASE+"/2","choose",chosen="1",reason="Чужой выбор").status_code == 303
    assert post(b,BASE+"/2","review",outcome="Чужой результат").status_code == 303
    with connect(app) as db:
        assert selected_data(db,1,["decisions"],today(),today()) == {"decisions":[]}
        data=selected_data(db,1,["decision_workshop"],today(),today())["decision_workshop"]
        assert data["situations"]==1 and len(data["rows"])==1
        assert data["rows"][0]["outcome"]=="Проверенный результат"
    url="/cabinet/development-book"
    response=a.post(url,data={"csrf":csrf(a,url),"consent":"1","days":"30",
                              "section":"decision_workshop","theme":"modern"})
    assert response.status_code==200
    extracted="\n".join(p.extract_text() for p in PdfReader(BytesIO(response.data)).pages)
    assert "Проверенный результат" in extracted
    for private in ("Только мой текст","Чужой результат","Незавершённый выбор","Больше фактов"):
        assert private not in extracted
    with connect(app) as db:
        db.execute("INSERT INTO num_admin_feature VALUES('reflection',0)")
    assert a.post(url,data={"csrf":csrf(a,url),"consent":"1","days":"30",
                            "section":"decision_workshop"}).status_code==404


def test_account_delivery_export_contains_no_transport_secrets(app):
    a = app.test_client()
    login(a,"owner")
    with connect(app) as db:
        db.execute("INSERT INTO telegram_link VALUES(1,'synthetic-link-identity')")
        db.execute("INSERT INTO daily_advice_subscription VALUES(?,?,?,?,?,?,?)",
                   (1,b"synthetic-encrypted-transport",8,"Europe/Kyiv",480,"work",today().isoformat()))
        db.execute("INSERT INTO daily_advice_attempt VALUES(?,?,?,?,?)",
                   (1,today().isoformat(),"synthetic-claim-ticket",123,"sent"))
        records=export_account(db,1)["records"]
        assert records["daily_advice_subscription"] == [{
            "number":8,"timezone":"Europe/Kyiv","minute":480,"topics":"work","first_day":today().isoformat()}]
        assert records["daily_advice_attempt"] == [{"day":today().isoformat(),"state":"sent"}]
        assert "synthetic-encrypted-transport" not in str(records)
        assert "synthetic-claim-ticket" not in str(records)
        assert "synthetic-link-identity" not in str(records)


def test_owner_admin_only_aggregates(app):
    app.config["NUMEROLOGY_ADMIN_OWNER_ID"]="1"
    owner=app.test_client()
    a=app.test_client()
    login(owner,"owner")
    login(a,"other")
    entry(a,"Частная проблема")
    assert draft(a,BASE+"/1").status_code==303
    assert post(a,BASE+"/1","choose",chosen="0",reason="Частное решение").status_code==303
    assert post(a,BASE+"/1","review",outcome="Личный результат").status_code==303
    response=owner.get("/admin")
    assert response.status_code==200
    assert "Тетрадей создано".encode() in response.data
    assert "Итог записан".encode() in response.data
    for phrase in ("Частная проблема","Частное решение","Личный результат"):
        assert phrase.encode() not in response.data
    assert a.get("/admin").status_code==404


def test_pdf_section_limits_records_not_account_export(app):
    from development_book import MAX_WORKSHOP_PDF, selected_data
    a=app.test_client()
    login(a,"owner")
    entry(a)
    path=BASE+"/1"
    assert draft(a,path).status_code==303
    assert post(a,path,"choose",chosen="0",reason="Мой выбор").status_code==303
    assert post(a,path,"review",outcome="Мой итог").status_code==303
    # The database fixture represents multiple historical outcomes over a year.
    with connect(app) as db:
        row=db.execute("SELECT * FROM decision_worksheet WHERE entry_id=1").fetchone()
        for i in range(2,MAX_WORKSHOP_PDF+2):
            db.execute("INSERT INTO reflection_entry(id,user_id,title,situation,question,status,created,updated) "
                       "VALUES(?,1,'Тест','Пример','','draft',?,?)", (i,row["updated"],row["updated"]))
            db.execute("INSERT INTO decision_worksheet(entry_id,user_id,options,chosen,reason,outcome,reviewed_at,updated) "
                       "VALUES(?,1,?,0,'Причина','Итог',?,?)",(i,row["options"],row["reviewed_at"],row["updated"]))
        data=selected_data(db,1,["decision_workshop"],today(),today())["decision_workshop"]
        assert data["total"]==MAX_WORKSHOP_PDF+1
        assert len(data["rows"])==MAX_WORKSHOP_PDF
        assert len(export_account(db,1)["records"]["decision_worksheet"])==MAX_WORKSHOP_PDF+1


def test_real_action_graph_in_cabinet_and_history(app):
    from decision_workshop import milestone_summary

    a=app.test_client()
    login(a,"owner")
    entry(a)
    path=BASE+"/1"
    def counts():
        with connect(app) as db:
            return [m["count"] for m in milestone_summary(db,1)]
    assert counts()==[1,0,0,0,0]
    assert "Мой маршрут решений".encode() in a.get("/cabinet").data
    assert draft(a,path).status_code==303
    assert counts()==[1,1,1,0,0]
    assert "Граф моих альтернатив".encode() in a.get(path).data
    assert post(a,path,"choose",chosen="0",reason="Мой выбор").status_code==303
    assert counts()==[1,1,1,1,0]
    assert post(a,path,"review",outcome="Мой итог").status_code==303
    assert counts()==[1,1,1,1,1]
    assert post(a,path,"reopen").status_code==303
    assert post(a,path,"save",facts="Новые обстоятельства").status_code==303
    assert counts()==[1,1,1,1,1]
    assert post(a,path,"delete").status_code==303
    assert counts()==[1,0,0,0,0]
