"""Private two-account board; no production services or outbound transport."""
import re
import sqlite3

from test_num_admin import csrf, login, setup
from werkzeug.test import Client
from werkzeug.wrappers import Response

BOARD = "/cabinet/duo"
JOIN = "/duo/join"


def submit(client, action, path=BOARD, **data):
    html = client.get(path).text
    for key in ("board", "version"):
        match = re.search(r'name="' + key + r'" value="([^"]+)"', html)
        if match and key not in data:
            data[key] = match.group(1)
    return client.post(path, data={"csrf": csrf(client, path), "action": action, **data})


def create_pair(tmp_path):
    app, db = setup(tmp_path, EMAIL_DELIVERY_ENABLED=False)
    with sqlite3.connect(db) as con:
        con.executemany("INSERT INTO num_email_address VALUES(?,?,?)", [(1,"a@example.test",1),(2,"b@example.test",1),(3,"c@example.test",1)])
    a,b,c = (login(app,x) for x in ("owner-test","client-test","editor-test"))
    assert submit(a,"invite",address="a@example.test",adult="1").status_code == 400
    assert submit(a,"invite",address="b@example.test").status_code == 409
    invite=submit(a,"invite",address="b@example.test",adult="1")
    assert invite.status_code == 200, invite.text
    token=re.search(r"/duo/join\?lang=ru#([A-Za-z0-9_-]{43})",invite.text).group(1)
    with sqlite3.connect(db) as con:
        digest,target=con.execute("SELECT digest,target FROM duo_invite").fetchone()
        assert token not in digest and "@" not in target and len(digest)==64 and len(target)==64
    assert submit(c,"stage",JOIN,token=token).status_code == 303
    assert submit(c,"accept",JOIN,adult="1").status_code == 409
    assert submit(b,"stage",JOIN,token=token).status_code == 303
    assert submit(b,"accept",JOIN,adult="1").status_code == 303
    assert submit(c,"accept",JOIN,adult="1").status_code == 409
    return app,db,a,b,c


def test_duo_private_graph_goals_and_exit(tmp_path):
    app,db,a,b,c=create_pair(tmp_path)
    assert Client(app,Response).get(BOARD).status_code==303
    assert a.get(BOARD).status_code==200
    assert a.post(BOARD,data={"action":"note"}).status_code==400
    assert submit(a,"value",field="trust",choice="1").status_code==303
    assert submit(b,"value",field="trust",choice="1",shared="1").status_code==303
    assert 'duo-map-row common' not in b.get(BOARD).text
    assert submit(a,"value",field="trust",choice="1",shared="1").status_code==303
    assert 'duo-map-row common' in b.get(BOARD).text
    assert submit(b,"value",field="trust",choice="2",shared="1").status_code==303
    assert 'duo-map-row different' in a.get(BOARD).text
    assert submit(a,"complement",field="trust",affirm="1").status_code==303
    assert 'duo-map-row complement' not in b.get(BOARD).text
    assert submit(b,"complement",field="trust",affirm="1").status_code==303
    assert 'duo-map-row complement' in a.get(BOARD).text
    assert submit(a,"value",field="trust",choice="1").status_code==303
    assert 'duo-map-row complement' not in b.get(BOARD).text
    assert submit(a,"note",kind="boundary",body="PRIVATE-SYNTHETIC").status_code==303
    assert "PRIVATE-SYNTHETIC" in a.get(BOARD).text
    assert "PRIVATE-SYNTHETIC" not in b.get(BOARD).text+c.get(BOARD).text
    with sqlite3.connect(db) as con: note=con.execute("SELECT id FROM duo_note").fetchone()[0]
    assert submit(b,"note-share",id=note,shared="1").status_code==404
    assert submit(a,"note-share",id=note,shared="1").status_code==303
    assert "PRIVATE-SYNTHETIC" in b.get(BOARD).text
    assert submit(a,"note-share",id=note,shared="0").status_code==303
    assert "PRIVATE-SYNTHETIC" not in b.get(BOARD).text
    assert "PRIVATE-SYNTHETIC" not in b.get(BOARD+"/export").text
    assert "PRIVATE-SYNTHETIC" in a.get(BOARD+"/export").text
    assert submit(a,"proposal",kind="goal",title="Synthetic common goal",steps="First step\nSecond step").status_code==303
    with sqlite3.connect(db) as con:
        proposal=con.execute("SELECT id FROM duo_proposal").fetchone()[0]
        step=con.execute("SELECT id FROM duo_step").fetchone()[0]
    assert submit(a,"step",id=proposal,step=step,complete="1").status_code==409
    assert submit(b,"approval",id=proposal,affirm="1").status_code==303
    assert submit(a,"step",id=proposal,step=step,complete="1").status_code==303
    assert "1/2" in b.get(BOARD).text
    assert submit(b,"approval",id=proposal,affirm="0").status_code==303
    assert submit(a,"step",id=proposal,step=step,complete="0").status_code==409
    assert submit(b,"leave",confirm="1").status_code==303
    for person in (a,b,c):
        assert "PRIVATE-SYNTHETIC" not in person.get(BOARD).text
    with sqlite3.connect(db) as con:
        for table in ("duo_board","duo_member","duo_value","duo_note","duo_proposal","duo_step"):
            assert con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]==0


def test_invite_transport_login_expiry_and_revocation(tmp_path):
    sent=[]
    def transport(*args):
        sent.append(args)
        return "accepted"
    app,db=setup(tmp_path,EMAIL_DELIVERY_ENABLED=True,EMAIL_FROM="duo@example.test",EMAIL_TRANSPORT=transport)
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO num_email_address VALUES(1,'a@example.test',1)")
    a=login(app,"owner-test")
    invite=submit(a,"invite",address="b@example.test",adult="1",send="1")
    assert invite.status_code==200 and len(sent)==1 and sent[0][0]=="b@example.test"
    assert "24" in sent[0][2] and "1921-03-04" not in sent[0][2]
    token=re.search(r"#([A-Za-z0-9_-]{43})",sent[0][2]).group(1)
    guest=Client(app,Response)
    assert submit(guest,"stage",JOIN,token=token).status_code==303
    from test_num_admin import PASSWORD
    auth=guest.post("/login",data={"csrf":csrf(guest,"/login"),"login":"client-test","password":PASSWORD})
    assert auth.status_code==303 and auth.location==JOIN
    assert submit(guest,"accept",JOIN,adult="1").status_code==409
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO num_email_address VALUES(2,'b@example.test',1)")
        con.execute("UPDATE duo_invite SET expires=1")
    assert submit(guest,"accept",JOIN,adult="1").status_code==409
    old=guest.get(JOIN)
    assert old.headers["Cache-Control"]=="no-store" and old.headers["Referrer-Policy"]=="no-referrer"
    assert submit(a,"leave",confirm="1").status_code==303
    second=submit(a,"invite",address="b@example.test",adult="1")
    assert second.status_code==200 and len(sent)==1
    assert token not in second.text
    assert submit(guest,"accept",JOIN,adult="1").status_code==409
    assert submit(a,"leave",confirm="1").status_code==303
    third=submit(a,"invite",address="b@example.test",adult="1")
    assert third.status_code==200
    assert submit(a,"leave",confirm="1").status_code==303
    assert submit(a,"invite",address="b@example.test",adult="1").status_code==429
