import re
import sqlite3

from app import create_app


def csrf(client, path):
    return re.search(rb'name="csrf" value="([^"]+)"', client.get(path).data)[1].decode()


def register(client, name):
    return client.post("/register", data={"csrf": csrf(client, "/register"), "login": name,
                        "password": "synthetic-password-123", "invite": "security-fixture-invite"})


def post(client, path, **values):
    return client.post(path, data={"csrf": csrf(client, path), **values})


def make_app(tmp_path):
    sent = []
    app=create_app({"TESTING":True,"SUITE_ENABLED":True,"DATABASE":str(tmp_path/"account.sqlite"),"SECRET_KEY":"security-fixture-key"+"x"*32,
                    "PILOT_CODE":"security-fixture-invite","SESSION_COOKIE_SECURE":False,"NUMEROLOGY_ADMIN_OWNER_ID":"1",
                    "EMAIL_DELIVERY_ENABLED":True,"EMAIL_FROM":"noreply@example.test",
                    "EMAIL_TRANSPORT":lambda *args: sent.append(args) or "accepted"})
    return app, sent


def test_password_recovery_verified_and_session_revocation(tmp_path, monkeypatch):
    from email_delivery import time
    now=[2000000000]
    monkeypatch.setattr(time,"time",lambda: now[0])
    app,sent=make_app(tmp_path)
    owner,old,other,guest=app.test_client(),app.test_client(),app.test_client(),app.test_client()
    assert register(owner,"recovery-owner").status_code==303
    assert register(other,"recovery-other").status_code==303
    assert post(old,"/login",login="recovery-owner",password="synthetic-password-123").status_code==303
    path="/cabinet/email"
    assert post(owner,path,action="request",address="owner@example.test",consent="1").status_code==303
    code=re.search(r"\b[0-9]{6}\b",sent[-1][2]).group()
    assert post(owner,path,action="verify",code=code).status_code==303
    now[0]+=61
    recovery="/password-recovery"
    missing=post(guest,recovery,action="request",login="recovery-other")
    assert len(sent)==1
    result=post(guest,recovery,action="request",login="recovery-owner")
    assert result.location==missing.location and len(sent)==2
    code=re.search(r"\b[0-9]{8}\b",sent[-1][2]).group()
    assert sent[-1][0]=="owner@example.test"
    assert post(guest,recovery,action="reset",login="recovery-other",code=code,password="new-synthetic-123",repeat="new-synthetic-123").location.endswith("result=wrong")
    assert post(guest,recovery,action="reset",login="recovery-owner",code=code,password="new-synthetic-123",repeat="new-synthetic-123").location.endswith("result=changed")
    assert old.get("/cabinet",follow_redirects=False).status_code==302
    assert owner.get("/cabinet",follow_redirects=False).status_code==302
    assert other.get("/cabinet").status_code==200
    assert post(guest,recovery,action="reset",login="recovery-owner",code=code,password="third-synthetic-123",repeat="third-synthetic-123").location.endswith("result=wrong")
    assert post(owner,"/login",login="recovery-owner",password="new-synthetic-123").status_code==303


def test_login_rate_limit_and_data_workflow(tmp_path):
    app,_=make_app(tmp_path)
    owner,client,other,attacker=app.test_client(),app.test_client(),app.test_client(),app.test_client()
    register(owner,"security-owner")
    register(client,"security-client")
    register(other,"security-other")
    for _ in range(8):
        assert post(attacker,"/login",login="unknown-login",password="synthetic-password-123").status_code==400
    assert post(attacker,"/login",login="unknown-login",password="synthetic-password-123").status_code==429
    assert client.get("/cabinet/security").status_code==200
    with sqlite3.connect(tmp_path/"account.sqlite") as db:
        db.execute("INSERT INTO numerology_reading(user_id,birth,saved) VALUES(2,'2000-02-17','2026-12-27')")
        db.execute("INSERT INTO numerology_reading(user_id,birth,saved) VALUES(3,'2001-05-11','2026-12-27')")
    path="/cabinet/security"
    result=post(client,path,action="export",current="synthetic-password-123",confirm="1")
    assert result.status_code==200 and result.mimetype=="application/json"
    assert "2000-02-17" in result.text and "2001-05-11" not in result.text
    assert "password_hash" not in result.text and "synthetic-password" not in result.text
    assert post(client,path,action="delete-request",current="synthetic-password-123",confirm="1").status_code==303
    assert "Ожидает рассмотрения" in client.get(path).text
    assert "security-client" in owner.get("/admin#security").text
    assert client.post("/admin/data-requests",data={"csrf":csrf(client,path),"id":1,"confirm":"1"}).status_code==404
    assert owner.post("/admin/data-requests",data={"csrf":csrf(owner,"/admin"),"id":1,"confirm":"1"}).status_code==303
    assert "На рассмотрении" in client.get(path).text
    assert post(client,path,action="cancel-delete",current="synthetic-password-123").status_code==303
    assert "Ожидает рассмотрения" not in client.get(path).text
    with sqlite3.connect(tmp_path/"account.sqlite") as db:
        assert db.execute("SELECT count(*) FROM numerology_reading").fetchone()[0]==2
        assert "unknown-login" not in str(db.execute("SELECT * FROM num_auth_attempt").fetchall())
