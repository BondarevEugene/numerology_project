"""Synthetic account fixtures; no production database or secrets."""
import re
import sqlite3

from werkzeug.security import generate_password_hash
from werkzeug.test import Client
from werkzeug.wrappers import Response

from numerology_suite import create_app

OWNER_SECRET = "owner-Test-Secret-A6C9b05d2L4pb8ZPq"
READ_TOKEN = "read-Test-Secret-h36B1D9c6W5oKj8F2"
WRITE_TOKEN = "write-Test-Secret-U9P0fo2Nd3q5H4K7"
PASSWORD = "test-login-password-123"


def setup(tmp_path, **settings):
    path = tmp_path / "admin.sqlite"
    app = create_app({
        "TESTING": True, "DATABASE": str(path), "SESSION_COOKIE_SECURE": False,
        "SECRET_KEY": "local-test-secret-" + "s"*32, "PILOT_CODE": "local-pilot-invite",
        "NUMEROLOGY_ADMIN_OWNER_ID": "", "NUMEROLOGY_ADMIN_OWNER_LOGIN": "",
        "NUMEROLOGY_ADMIN_OWNER_SECRET": "", "NUMEROLOGY_ADMIN_API_TOKEN": "",
        "NUMEROLOGY_ADMIN_WRITE_TOKEN": "", **settings,
    })
    password_hash = generate_password_hash(PASSWORD)
    with sqlite3.connect(path) as connection:
        connection.executemany("INSERT INTO account VALUES(?,?,?)",
                               [(1,"owner-test",password_hash),(2,"client-test",password_hash),
                                (3,"editor-test",password_hash)])
        connection.execute("INSERT INTO numerology_reading(user_id,birth,saved) VALUES(2,'1921-03-04','2026-12-26')")
    return app, path


def csrf(client, path="/admin"):
    response=client.get(path)
    assert response.status_code == 200
    return re.search(r'name="csrf" value="([^"]+)"',response.text).group(1)


def login(app, name):
    client = Client(app, Response)
    assert client.post("/login",data={"csrf":csrf(client,"/login"),"login":name,"password":PASSWORD}).status_code==303
    return client


def submit(client, path, data):
    return client.post(path,data={"csrf":csrf(client),**data})


def auth(token):
    return {"Authorization":"Bearer "+token}


def test_admin_locked_and_explicit_bootstrap(tmp_path):
    app,_=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_LOGIN="owner-test",
                NUMEROLOGY_ADMIN_OWNER_SECRET=OWNER_SECRET,
                NUMEROLOGY_ADMIN_API_TOKEN=READ_TOKEN)
    guest=Client(app,Response)
    assert guest.get("/admin").status_code==404
    assert guest.get("/api/ops/v1/status",headers=auth(READ_TOKEN)).status_code==404
    client=login(app,"client-test")
    assert client.get("/admin").status_code==404
    assert client.post("/admin/bootstrap",data={"csrf":csrf(client,"/cabinet"),"owner_secret":OWNER_SECRET}).status_code==404
    owner=login(app,"owner-test")
    assert "Первый вход владельца" in owner.get("/admin").text
    assert owner.post("/admin/bootstrap",data={"owner_secret":OWNER_SECRET}).status_code==400
    assert submit(owner,"/admin/bootstrap",{"owner_secret":"wrong"}) .status_code==403
    assert submit(owner,"/admin/bootstrap",{"owner_secret":OWNER_SECRET}).status_code==303
    page=owner.get("/admin")
    assert "Студия управления" in page.text and "1921-03-04" not in page.text
    assert OWNER_SECRET not in page.text and READ_TOKEN not in page.text


def test_admin_role_suspension_and_publication(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    client=login(app,"client-test")
    editor=login(app,"editor-test")
    assert editor.get("/admin").status_code==404
    assert submit(owner,"/admin/access",{"user_id":"1","action":"suspend"}).status_code==400
    assert submit(owner,"/admin/access",{"user_id":"3","action":"role","role":"owner"}).status_code==400
    assert submit(owner,"/admin/access",{"user_id":"3","action":"role","role":"editor"}).status_code==303
    assert "/admin/knowledge" in editor.get("/admin").text
    assert submit(editor,"/admin/access",{"user_id":"2","action":"suspend"}).status_code==403
    assert submit(editor,"/admin/features",{"key":"atlas","enabled":"0"}).status_code==403
    data={"action":"save","slug":"test-article","title":"Первая версия","summary":"Анонс","body":"<script>synthetic-test</script>"}
    assert submit(editor,"/admin/articles",data).status_code==303
    assert submit(editor,"/admin/articles",{"action":"publish","slug":"test-article"}).status_code==303
    assert submit(editor,"/admin/articles",{**data,"title":"Черновик 2"}).status_code==303
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT title,live_title FROM num_admin_article WHERE slug='test-article'").fetchone()==("Черновик 2","Первая версия")
    assert submit(editor,"/admin/articles",{"action":"unpublish","slug":"test-article"}).status_code==303
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT title,published_at FROM num_admin_article WHERE slug='test-article'").fetchone()==("Черновик 2",None)
    assert submit(owner,"/admin/access",{"user_id":"2","action":"suspend"}).status_code==303
    assert client.get("/cabinet").status_code==403
    assert client.get("/cabinet").status_code==302
    assert client.post("/login",data={"csrf":csrf(client,"/login"),"login":"client-test","password":PASSWORD}).status_code==403
    assert submit(owner,"/admin/access",{"user_id":"2","action":"restore"}).status_code==303
    assert login(app,"client-test").get("/cabinet").status_code==200
    assert submit(owner,"/admin/access",{"user_id":"3","action":"role","role":""}).status_code==303
    assert editor.get("/admin").status_code==404


def test_admin_api_scoped_revision_and_privacy(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1",NUMEROLOGY_ADMIN_API_TOKEN=READ_TOKEN,
                   NUMEROLOGY_ADMIN_WRITE_TOKEN=WRITE_TOKEN)
    guest=Client(app,Response)
    owner=login(app,"owner-test")
    assert guest.get("/api/ops/v1/status").status_code==401
    assert owner.get("/api/ops/v1/status").status_code==401
    response=guest.get("/api/ops/v1/status",headers=auth(READ_TOKEN))
    assert response.status_code==200 and "no-store" in response.headers["Cache-Control"]
    status=response.json
    assert status["counts"]["accounts"]==3 and status["counts"]["readings"]==1
    assert status["features"]["atlas"] and "features:write" in status["capabilities"]
    for forbidden in ("owner-test","client-test","1921-03-04",PASSWORD,READ_TOKEN,WRITE_TOKEN):
        assert forbidden not in response.text
    payload={"revision":status["revision"],"flags":{"atlas":False}}
    endpoint="/api/ops/v1/features"
    assert owner.post(endpoint,json=payload).status_code==401
    assert guest.post(endpoint,json=payload,headers=auth(READ_TOKEN)).status_code==401
    assert guest.post(endpoint,json={**payload,"flags":{"atlas":0}},headers=auth(WRITE_TOKEN)).status_code==400
    assert guest.post(endpoint,json={**payload,"flags":{"unknown":True}},headers=auth(WRITE_TOKEN)).status_code==400
    assert guest.post(endpoint,json={**payload,"users":[1]},headers=auth(WRITE_TOKEN)).status_code==400
    response=guest.post(endpoint,json=payload,headers=auth(WRITE_TOKEN))
    assert response.status_code==200 and not response.json["features"]["atlas"]
    changed=response.json["revision"]
    assert changed!=status["revision"]
    assert guest.get("/atlas").status_code==404
    assert guest.post(endpoint,json=payload,headers=auth(WRITE_TOKEN)).status_code==409
    assert submit(owner,"/admin/features",{"key":"atlas","enabled":"1"}).status_code==303
    restored=guest.get("/api/ops/v1/status",headers=auth(READ_TOKEN)).json
    assert restored["features"]["atlas"] is True and restored["revision"]!=status["revision"]
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT actor,action,target FROM num_admin_audit WHERE actor=0").fetchall()==[(0,"feature.disable","atlas")]


def test_admin_missing_owner_is_fail_closed(tmp_path):
    app,_=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="99",NUMEROLOGY_ADMIN_API_TOKEN=READ_TOKEN,
                NUMEROLOGY_ADMIN_WRITE_TOKEN=WRITE_TOKEN)
    assert login(app,"owner-test").get("/admin").status_code==404
    guest=Client(app,Response)
    assert guest.get("/api/ops/v1/status",headers=auth(READ_TOKEN)).status_code==404
    assert guest.post("/api/ops/v1/features",headers=auth(WRITE_TOKEN),
                      json={"revision":"a"*64,"flags":{"atlas":False}}).status_code==404
