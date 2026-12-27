"""No live credentials, Telegram requests or real recipient IDs."""
import sqlite3
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet
from werkzeug.test import Client
from werkzeug.wrappers import Response

import advice_delivery as delivery
from telegram_bridge import identity
from test_num_admin import csrf, login, setup

TOKEN="test-delivery-"+"D"*32
BRIDGE="test-bridge-"+"B"*32
PEPPER="test-pepper-"+"P"*32


def fixture(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1",
                   TELEGRAM_BRIDGE_TOKEN=BRIDGE,TELEGRAM_PEPPER=PEPPER,
                   TELEGRAM_BOT_USERNAME="TestBot",DAILY_ADVICE_TOKEN=TOKEN,
                   DAILY_ADVICE_KEY=Fernet.generate_key().decode())
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO telegram_link VALUES(?,?)",(2,identity(PEPPER,123456)))
    owner=login(app,"owner-test")
    client=login(app,"client-test")
    service=Client(app,Response)
    def call(action,payload,token=TOKEN):
        return service.post("/api/advice/v1/"+action,json=payload,headers={"Authorization":"Bearer "+token})
    return path,owner,client,call


def subscribe(call,chat=123456):
    return call("subscribe",{"chat":chat,"locale":"ru","number":8,"timezone":"Europe/Kyiv",
                             "time":"08:00","topics":["work"]})


def publish(owner):
    return owner.post("/admin/advice-delivery",data={"csrf":csrf(owner,"/admin/advice-delivery"),
                     "action":"publish","confirm":"1","revision":delivery.revision()})


def test_consent_publication_schedule_dedup_and_revoke(tmp_path,monkeypatch):
    class Clock(datetime):
        current=datetime(2026,12,27,6,10,tzinfo=UTC)
        @classmethod
        def now(cls,tz=None):
            return cls.current.astimezone(tz)
    monkeypatch.setattr(delivery,"datetime",Clock)
    path,owner,client,call=fixture(tmp_path)
    assert client.get("/admin/advice-delivery").status_code==404
    assert call("claim",{},BRIDGE).status_code==403
    assert call("claim",{}).json["status"]=="paused"
    assert subscribe(call).json["status"]=="paused"
    assert publish(owner).status_code==303
    assert subscribe(call,123457).json["status"]=="not_linked"
    assert call("claim",{}).json["status"]=="empty"
    assert subscribe(call).json=={"status":"subscribed","first_day":"2026-12-28"}
    with sqlite3.connect(path) as conn:
        assert b"123456" not in conn.execute("SELECT encrypted_chat FROM daily_advice_subscription").fetchone()[0]
    assert call("claim",{}).json["status"]=="empty"
    Clock.current+=timedelta(days=1)
    task=call("claim",{}).json
    assert task["chat"]==123456 and "не прогноз" in task["text"]
    assert call("claim",{}).json["status"]=="empty"
    # API timeout/crash between send and ack never creates another delivery.
    Clock.current+=timedelta(minutes=6)
    assert call("claim",{}).json["status"]=="empty"
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT state FROM daily_advice_attempt").fetchone()[0]=="unknown"
    Clock.current+=timedelta(days=1)
    task=call("claim",{}).json
    assert call("ack",{"ticket":task["ticket"],"state":"sent"}).json["status"]=="ok"
    assert call("claim",{}).json["status"]=="empty"
    assert call("unsubscribe",{"chat":123456}).json["status"]=="unsubscribed"
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM daily_advice_subscription").fetchone()[0]==0
        assert conn.execute("SELECT count(*) FROM daily_advice_attempt").fetchone()[0]==0
    assert subscribe(call).json["status"]=="subscribed"
    assert "Подписка: число 8" in client.get("/telegram").text
    assert client.post("/telegram",data={"csrf":csrf(client,"/telegram"),"action":"advice_off"}).status_code==303
    assert "Подписки нет" in client.get("/telegram").text
    assert subscribe(call).json["status"]=="subscribed"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("DELETE FROM telegram_link WHERE user_id=2")
        assert conn.execute("SELECT count(*) FROM daily_advice_subscription").fetchone()[0]==0


def test_publish_pause_and_revision_gate(tmp_path,monkeypatch):
    _,owner,client,call=fixture(tmp_path)
    assert publish(owner).status_code==303
    assert "Активна" in owner.get("/admin/advice-delivery").text
    monkeypatch.setattr(delivery,"revision",lambda:"new")
    assert call("claim",{}).json["status"]=="paused"
    assert publish(owner).status_code==303
    assert owner.post("/admin/advice-delivery",data={"csrf":csrf(owner,"/admin/advice-delivery"),"action":"pause"}).status_code==303
    assert call("claim",{}).json["status"]=="paused"
