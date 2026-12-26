"""Owner-authorized one-use recovery, no production data or secrets."""
import hashlib
import re
import sqlite3
import time

from werkzeug.security import generate_password_hash

from numerology_suite import create_app

CODE = "a" * 32


def token(client, path="/owner-recovery"):
    response = client.get(path)
    assert response.status_code == 200
    return re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)


def setup(tmp_path, *, enabled=True, accounts=1):
    path = tmp_path / "portal.sqlite3"
    digest = hashlib.sha256(CODE.encode()).hexdigest()
    config = {"TESTING": True, "DATABASE": str(path),
              "SECRET_KEY": "test-secret-" + "s" * 32, "PILOT_CODE": "test-only-invite-long",
              "SESSION_COOKIE_SECURE": False,
              "OWNER_RECOVERY_DIGEST": digest if enabled else "",
              "OWNER_RECOVERY_DEADLINE": str(int(time.time())+300)}
    app = create_app(config)
    with sqlite3.connect(path) as db:
        for i in range(accounts):
            db.execute("INSERT INTO account(id,login,password_hash) VALUES(?,?,?)",
                       (i+1, f"owner-{i}", generate_password_hash("old-password-123")))
        if accounts:
            db.execute("INSERT INTO route VALUES(1,'mind','2026-12-22',2)")
    return app, path


def test_one_use_recovery_preserves_identity_and_old_route(tmp_path):
    from werkzeug.test import Client
    from werkzeug.wrappers import Response
    app, path = setup(tmp_path)
    old = Client(app,Response)
    response = old.post("/login",data={"csrf":token(old,"/login"),"login":"owner-0","password":"old-password-123"})
    assert response.status_code == 303
    user = Client(app,Response)
    csrf = token(user)
    assert user.post("/owner-recovery",data={"action":"verify","csrf":csrf,"code":"b"*32}).status_code == 400
    verified = user.post("/owner-recovery",data={"action":"verify","csrf":csrf,"code":CODE})
    assert verified.status_code == 200 and "owner-0" in verified.text and CODE not in verified.text
    assert user.post("/owner-recovery",data={"csrf":csrf,"action":"reset","password":"new-password-123",
                       "confirm_password":"new-password-123"}).status_code == 400
    response=user.post("/owner-recovery",data={"csrf":csrf,"action":"reset","confirm_account":"1",
                      "password":"new-password-123","confirm_password":"new-password-123"})
    assert response.status_code==303
    assert user.get("/cabinet").status_code == 200
    assert "2 / 3" in user.get("/graph").text
    assert old.get("/cabinet").status_code == 302
    another=Client(app,Response)
    assert another.get("/owner-recovery").status_code==404
    assert another.post("/login",data={"csrf":token(another,"/login"),"login":"owner-0","password":"old-password-123"}).status_code==400
    assert another.post("/login",data={"csrf":token(another,"/login"),"login":"owner-0","password":"new-password-123"}).status_code==303
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT id,login FROM account").fetchall()==[(1,"owner-0")]
        assert db.execute("SELECT completed FROM route").fetchone()==(2,)


def test_multiple_accounts_fail_closed(tmp_path):
    from werkzeug.test import Client
    from werkzeug.wrappers import Response
    app, _ = setup(tmp_path, accounts=2)
    user = Client(app, Response)
    csrf = token(user)
    response = user.post("/owner-recovery",data={"csrf":csrf,"action":"verify","code":CODE})
    assert response.status_code == 400 and "owner-0" not in response.text and "owner-1" not in response.text
    assert user.post("/owner-recovery",data={"csrf":csrf,"action":"reset","confirm_account":"1","password":"new-password-123","confirm_password":"new-password-123"}).status_code==403


def test_default_disabled_and_expired_code(tmp_path):
    from werkzeug.test import Client
    from werkzeug.wrappers import Response
    disabled,_=setup(tmp_path,enabled=False)
    assert Client(disabled,Response).get("/owner-recovery").status_code==404
    disabled.app.config["OWNER_RECOVERY_DIGEST"]=hashlib.sha256(CODE.encode()).hexdigest()
    disabled.app.config["OWNER_RECOVERY_DEADLINE"]=str(int(time.time())-1)
    assert Client(disabled,Response).get("/owner-recovery").status_code==404
