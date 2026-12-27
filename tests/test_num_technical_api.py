import re
import sqlite3

from app import create_app


def test_independent_scoped_technical_account(tmp_path):
    app=create_app({"TESTING":True,"SECRET_KEY":"technical-fixture-key"+"x"*32,"PILOT_CODE":"technical-fixture-invite",
                    "DATABASE":str(tmp_path/"tech.sqlite"),"SUITE_ENABLED":True,"SESSION_COOKIE_SECURE":False,
                    "NUMEROLOGY_ADMIN_OWNER_ID":"1"})
    owner,client,external=app.test_client(),app.test_client(),app.test_client()
    def csrf(c,path):
        return re.search(rb'name="csrf" value="([^"]+)"',c.get(path).data)[1].decode()
    for c,name in ((owner,"technical-owner"),(client,"technical-client")):
        assert c.post("/register",data={"csrf":csrf(c,"/register"),"login":name,"password":"synthetic-private-password123","invite":"technical-fixture-invite"}).status_code==303
    admin="/admin/technical-api"
    base="/api/tech/v1"
    assert external.get(base+"/openapi.json").json["openapi"]=="3.0.3"
    assert owner.get(base+"/status").status_code==401
    assert client.get(admin).status_code==404
    assert client.post(admin,data={"csrf":csrf(client,"/cabinet"),"action":"create","name":"external","scopes":"status:read","days":30,"confirm":"1"}).status_code==404
    data={"csrf":csrf(owner,admin),"action":"create","name":"fixture-reader","scopes":"status:read","days":30,"confirm":"1"}
    response=owner.post(admin,data=data)
    assert response.status_code==200 and "no-store" in response.headers["Cache-Control"]
    token=re.search(r'numtech_[a-f0-9]{16}\.[A-Za-z0-9_-]{43}',response.text).group()
    assert token not in owner.get(admin).text
    def authorization(t):
        return {"Authorization":"Bearer "+t}
    assert external.get(base+"/status",headers=authorization(token)).json["counts"]["accounts"]==2
    assert "technical-owner" not in external.get(base+"/status",headers=authorization(token)).text
    assert external.get(base+"/content",headers=authorization(token)).status_code==403
    assert external.get(base+"/commerce",headers=authorization(token)).status_code==403
    identifier=token[8:].split(".")[0]
    rotated=owner.post(admin,data={"csrf":csrf(owner,admin),"action":"rotate","id":identifier,"confirm":"1"})
    new=re.search(r'numtech_[a-f0-9]{16}\.[A-Za-z0-9_-]{43}',rotated.text).group()
    assert new!=token and external.get(base+"/status",headers=authorization(token)).status_code==401
    assert external.get(base+"/status",headers=authorization(new)).status_code==200
    with sqlite3.connect(tmp_path/"tech.sqlite") as conn:
        assert new not in str(conn.execute("SELECT * FROM num_tech_account").fetchall())
        conn.execute("UPDATE num_tech_rate SET hits=120 WHERE id=?",(identifier,))
    assert external.get(base+"/status",headers=authorization(new)).status_code==429
    assert owner.post(admin,data={"csrf":csrf(owner,admin),"action":"revoke","id":identifier,"confirm":"1"}).status_code==303
    assert external.get(base+"/status",headers=authorization(new)).status_code==401
