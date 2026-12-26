"""Entry-point, consent, ownership, daily budget and provider isolation."""
import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from app import create_app
from reflection_point import FIELDS, generate, next_review, run_due, validated_result

URL = "/cabinet/reflection"


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("NUMEROLOGY_REFLECTION_OPENAI_KEY", "fake-key-do-not-send")
    monkeypatch.setenv("NUMEROLOGY_REFLECTION_MODEL", "fake-model")
    return create_app({"TESTING": True, "SECRET_KEY": "x"*40, "PILOT_CODE": "test-invite-reflection",
                       "DATABASE": str(tmp_path/"reflection.db"), "SESSION_COOKIE_SECURE": False,
                       "SUITE_ENABLED": True, "REFLECTION_WORKER_ENABLED": True})


def csrf(client, url=URL):
    return re.search(rb'name="csrf" value="([^"]+)"', client.get(url).data).group(1).decode()


def login(client, name):
    assert client.post("/register", data={"csrf": csrf(client,"/register"), "login": name,
                       "password": "test-reflection-password", "invite": "test-invite-reflection"}).status_code == 303


def send(client, **data):
    return client.post(URL, data={"csrf": csrf(client), **data})


def create(client, title="Разговор", situation="Мне трудно выбрать"):
    assert send(client, action="create",title=title,situation=situation,question="Что мне важно?").status_code == 303


def result(source="values"):
    return {"safety": "ordinary", "source_id": source, **{key: "Проверочный комментарий" for key in FIELDS}}


def set_due(app):
    now = datetime(2027,1,3,6,tzinfo=UTC)
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        conn.execute("UPDATE reflection_entry SET due=? WHERE status='queued'", ((now-timedelta(hours=1)).isoformat(),))
    return now


def test_private_workflow(app):
    a,b = app.test_client(), app.test_client()
    assert a.get(URL).status_code == 302
    login(a,"first")
    login(b,"second")
    assert "Точка осмысления".encode() in a.get("/cabinet").data
    create(a,situation="Личная запись <script>alert(1)</script>")
    assert b"\x3cscript\x3ealert(1)" not in a.get(URL).data
    assert "Личная запись".encode() not in b.get(URL).data
    assert send(b,action="delete",entry=1,confirm="1").status_code == 404
    assert send(a,action="queue",entry=1).status_code == 409
    assert send(a,action="edit",entry=1,title="Новая тема",situation="Мой текст",question="").status_code == 303
    assert send(a,action="queue",entry=1,consent="1").status_code == 303
    now = set_due(app)
    seen = []
    def provider(row):
        seen.append(row["situation"])
        return result()
    assert run_due(app.config["DATABASE"],now,provider) == 1
    assert seen == ["Мой текст"]
    assert run_due(app.config["DATABASE"],now,provider) == 0
    response = a.get(URL)
    assert "Комментарий специалиста".encode() in response.data
    assert "ВОЗ".encode() in response.data
    assert "Проверочный комментарий".encode() not in b.get(URL).data
    assert send(a,action="close",entry=1,decision="Мой выбор").status_code == 303
    assert "Мой выбор".encode() in a.get(URL).data
    assert send(a,action="delete",entry=1,confirm="1").status_code == 303
    assert "Мой выбор".encode() not in a.get(URL).data


def test_disabled_and_cancel(app):
    c=app.test_client()
    login(c,"owner")
    create(c,situation="я"*2000)
    app.config["REFLECTION_WORKER_ENABLED"]=False
    assert send(c,action="queue",entry=1,consent="1").status_code == 409
    app.config["REFLECTION_WORKER_ENABLED"]=True
    assert send(c,action="queue",entry=1,consent="1").status_code == 303
    assert send(c,action="cancel",entry=1).status_code == 303
    now=set_due(app)
    assert run_due(app.config["DATABASE"],now,lambda row: pytest.fail("no consent")) == 0
    assert send(c,action="queue",entry=1,consent="1").status_code == 303
    set_due(app)
    def cancel_during_send(row):
        assert send(c,action="cancel",entry=1).status_code == 303
        return result()
    assert run_due(app.config["DATABASE"],now,cancel_during_send) == 1
    assert "Проверочный комментарий".encode() not in c.get(URL).data


def test_budget_failure_and_safety(app):
    c=app.test_client()
    login(c,"owner")
    for i in range(3):
        create(c,title=f"Тема {i}")
        assert send(c,action="queue",entry=i+1,consent="1").status_code == 303
    now=set_due(app)
    assert run_due(app.config["DATABASE"],now,lambda r: result("samaritan"),limit=1) == 1
    assert run_due(app.config["DATABASE"],now,lambda r: pytest.fail("budget"),limit=1) == 0
    with sqlite3.connect(app.config["DATABASE"]) as conn:
        assert conn.execute("SELECT status FROM reflection_entry WHERE id=1").fetchone()[0] == "failed"
    urgent={**result(),"safety":"urgent"}
    assert run_due(app.config["DATABASE"],now+timedelta(days=1),lambda r: urgent,limit=1) == 1
    assert "Проверочный комментарий".encode() not in c.get(URL).data
    assert run_due(app.config["DATABASE"],now+timedelta(days=2),lambda r: result(),limit=1) == 1
    assert "Проверочный комментарий".encode() in c.get(URL).data


def test_provider_payload_and_schema():
    row={"situation":"fictional case","question":"choice","religious":0,"user_id":25,"title":"private title"}
    class Response:
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def read(self,limit):
            return json.dumps({"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(result())}]}]}).encode()
    def opener(req, timeout):
        assert req.full_url == "https://api.openai.com/v1/responses"
        payload=json.loads(req.data)
        assert payload["store"] is False
        assert payload["max_output_tokens"] == 2600
        data=json.loads(payload["input"])
        assert set(data)=={"situation","question","sources"}
        assert "samaritan" not in data["sources"]
        assert "private title" not in req.data.decode()
        return Response()
    assert generate(row,"fake","test-model",opener=opener)==result()
    with pytest.raises(ValueError):
        validated_result(result("samaritan"),False)
    assert validated_result(result("samaritan"),True)["source_id"]=="samaritan"
    assert next_review(datetime(2027,1,1,1,tzinfo=UTC)).startswith("2027-01-01T05:00")
    assert next_review(datetime(2027,1,1,7,tzinfo=UTC)).startswith("2027-01-02T05:00")
