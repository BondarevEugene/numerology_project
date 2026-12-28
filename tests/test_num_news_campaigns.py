"""Isolated real admin/bridge/outbox lifecycle; no external Telegram or Brevo access."""
import asyncio
import sqlite3
import threading

from cryptography.fernet import Fernet
from werkzeug.serving import make_server
from werkzeug.test import Client
from werkzeug.wrappers import Response

import news_campaigns
from numerology_bot.news_campaign_client import CampaignClient, deliver_one
from telegram_bridge import identity
from test_num_admin import csrf, login, setup
from test_num_editorial_cms import state
from test_num_notification_preferences import CHOICES, PEPPER, TOKEN, submit

WORKER="campaign-worker-test-"+"abcdef"*8
ADMIN="/admin/news-campaigns"
CHAT2=123456782
CHAT3=123456783


def test_campaign_locked_audience_delivery_recheck_and_email_block(tmp_path,monkeypatch):
    clock=[2_000_000_000]
    monkeypatch.setattr(news_campaigns,"epoch",lambda:clock[0])
    key=Fernet.generate_key().decode()
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1",TELEGRAM_BRIDGE_TOKEN=TOKEN,
                   TELEGRAM_PEPPER=PEPPER,TELEGRAM_BOT_USERNAME="test_campaign_bot",
                   NEWS_CAMPAIGN_TOKEN=WORKER,NEWS_CAMPAIGN_CHAT_KEY=key,NEWS_CAMPAIGN_ENABLED=True)
    owner=login(app,"owner-test"); first=login(app,"client-test"); second=login(app,"editor-test")
    guest=Client(app,Response); bot=Client(app,Response)
    def bridge(chat,action="status",token=TOKEN):
        return bot.post("/api/telegram/v1/news-delivery",json={"telegram_id":chat,"action":action},
                        headers={"Authorization":"Bearer "+token})
    def worker(action,data=None,token=WORKER):
        return bot.post("/api/news-campaign/v1/"+action,json=data or {},headers={"Authorization":"Bearer "+token})
    def admin(action,**extra):
        return owner.post(ADMIN,data={"csrf":csrf(owner,ADMIN),"action":action,**extra})
    assert guest.get(ADMIN).status_code==404
    assert first.get(ADMIN).status_code==404
    assert owner.get(ADMIN).status_code==200 and "Email · Brevo Marketing" in owner.get(ADMIN).text
    assert bridge(CHAT2,"connect").json=={"status":"not_linked"}
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO telegram_link VALUES(?,?)",[(2,identity(PEPPER,CHAT2)),(3,identity(PEPPER,CHAT3))])
        # Duplicated verified address is deduplicated for preview, never exported.
        conn.executemany("INSERT INTO num_email_address VALUES(?,?,?)",[(2,"shared@example.test",1),(3,"shared@example.test",1)])
    assert bridge(CHAT2,"connect").json=={"status":"consent_required"}
    for account in (first,second):
        assert submit(account,"save",CHOICES).status_code==303
    assert bridge(CHAT2,"connect",token="wrong").status_code==403
    assert bridge(CHAT2,"status").json=={"status":"disconnected"}
    assert bridge(CHAT2,"connect").json=={"status":"connected"}
    with sqlite3.connect(path) as conn:
        ciphertext=conn.execute("SELECT encrypted_chat FROM num_news_delivery_endpoint WHERE user_id=2").fetchone()[0]
        assert str(CHAT2).encode() not in ciphertext
        assert Fernet(key.encode()).decrypt(ciphertext)==str(CHAT2).encode()
    # Create and publish one immutable Ukrainian edition in both channels.
    edit="/admin/editorial/edit/campaign-test"
    fields={"csrf":csrf(owner,"/admin/editorial"),"action":"save","slug":"campaign-test","title":"Новина <literal>",
            "summary":"Тестове повідомлення","body":"Опис","locale":"uk","category":"news"}
    assert owner.post("/admin/editorial/new",data=fields).status_code==303
    for act in ("publish","publish-bot"):
        assert owner.post(edit,data={"csrf":csrf(owner,edit),"action":act,"revision":state(owner,edit),"confirm_bot":"1"}).status_code==303
    with sqlite3.connect(path) as conn:
        conn.row_factory=sqlite3.Row
        pubs={channel:news_campaigns.publications(conn,channel)[0 if channel=="telegram" else next(index for index,row in enumerate(news_campaigns.publications(conn,channel)) if row["slug"]=="campaign-test")] for channel in ("telegram","email")}
    def create(channel,topic):
        row=pubs[channel]
        return admin("prepare",channel=channel,topic=topic,publication_ref=row["slug"]+"|"+row["publication"])
    assert create("email","news").status_code==303
    assert create("telegram","news").status_code==303
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT audience_count FROM num_news_campaign WHERE id=1").fetchone()[0]==1
        assert conn.execute("SELECT audience_count FROM num_news_campaign WHERE id=2").fetchone()[0]==1
        assert conn.execute("SELECT count(*) FROM num_news_outbox").fetchone()[0]==0
    assert admin("simulate",id=1).status_code==303
    assert admin("queue",id=1,confirm="QUEUE 1").status_code==409
    assert create("telegram","news").status_code==409
    assert bridge(CHAT3,"connect").json=={"status":"connected"}
    assert admin("queue",id=2,confirm="QUEUE 1").status_code==409 # audience changed
    assert admin("refresh",id=2).status_code==303
    assert admin("queue",id=2,confirm="QUEUE 2").status_code==303
    # Global switch is off despite configured keys and environment; no dispatch.
    assert worker("claim",token=TOKEN).status_code==403
    assert worker("claim").json=={"status":"paused"}
    assert admin("control",enabled="1",confirm="bad").status_code==409
    assert admin("control",enabled="1",confirm="ENABLE TELEGRAM").status_code==303
    claim=worker("claim").json
    assert claim["status"]=="claimed" and set(claim)=={"status","ticket"}
    ticket=claim["ticket"]
    assert worker("receipt",{"ticket":ticket,"state":"sent"}).status_code==409
    assert worker("claim").json=={"status":"limited"}
    # User revokes after the claim but before authorization.
    off=bot.post("/api/telegram/v1/notifications",json={"telegram_id":CHAT2,"action":"disable","topic":"news"},
                 headers={"Authorization":"Bearer "+TOKEN})
    assert off.status_code==200 and off.json["preferences"]["news"]=="off"
    assert worker("authorize",{"ticket":ticket}).json=={"status":"not_ready"}
    clock[0]+=10
    # Real local HTTP worker client + recording bot, no external Telegram.
    server=make_server("127.0.0.1",0,app)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    sent=[]
    class Recorder:
        async def send_message(self,chat,text,**options):
            sent.append((chat,text,options))
    try:
        client=CampaignClient(f"http://127.0.0.1:{server.server_port}",WORKER,True)
        assert asyncio.run(deliver_one(Recorder(),client,{CHAT3}))
    finally:
        server.shutdown()
    assert len(sent)==1 and sent[0][0]==CHAT3
    assert "Новина <literal>" in sent[0][1] and "/notifications" in sent[0][1]
    assert sent[0][2]["parse_mode"] is None
    assert "news:item:" in str(sent[0][2]["reply_markup"])
    with sqlite3.connect(path) as conn:
        delivered_ticket=conn.execute("SELECT ticket FROM num_news_outbox WHERE campaign_id=2 AND user_id=3").fetchone()[0]
    assert worker("authorize",{"ticket":delivered_ticket}).json=={"status":"not_ready"}
    assert worker("receipt",{"ticket":delivered_ticket,"state":"sent"}).json=={"status":"ok"}
    assert worker("receipt",{"ticket":delivered_ticket,"state":"failed"}).status_code==409
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT state FROM num_news_campaign WHERE id=2").fetchone()[0]=="complete"
        assert conn.execute("SELECT state FROM num_news_outbox WHERE user_id=2 AND campaign_id=2").fetchone()[0]=="skipped"
    # A different topic can be prepared only from the same published revision.
    assert create("telegram","reminders").status_code==303
    assert admin("queue",id=3,confirm="QUEUE 2").status_code==303
    assert owner.post(edit,data={"csrf":csrf(owner,edit),"action":"unpublish-bot","revision":state(owner,edit),"confirm_bot":"1"}).status_code==303
    clock[0]+=10
    assert worker("claim").json=={"status":"idle"}
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT state FROM num_news_campaign WHERE id=3").fetchone()[0]=="paused"
        assert conn.execute("SELECT count(*) FROM num_news_outbox WHERE campaign_id=3 AND state='pending'").fetchone()[0]==2
    assert admin("resume",id=3,confirm="RESUME").status_code==409
    assert admin("cancel",id=3,confirm="CANCEL").status_code==303
    # Public single-purpose one-click POST unsubscription; GET merely confirms.
    with app.app.app_context(), sqlite3.connect(path) as conn:
        conn.row_factory=sqlite3.Row
        token=news_campaigns.create_unsubscribe(conn,2,"news","uk")
    url="/notifications/unsubscribe/"+token
    assert guest.get(url).status_code==200
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT state FROM num_notification_consent WHERE user_id=2 AND channel='email' AND topic='news'").fetchone()[0]=="active"
        assert token not in conn.execute("SELECT digest FROM num_news_unsubscribe").fetchone()[0]
    assert guest.post(url,data={"List-Unsubscribe":"One-Click"}).status_code==200
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT state FROM num_notification_consent WHERE user_id=2 AND channel='email' AND topic='news'").fetchone()[0]=="off"
        assert conn.execute("SELECT state FROM num_notification_consent WHERE user_id=3 AND channel='email' AND topic='news'").fetchone()[0]=="off"
        assert conn.execute("SELECT state FROM num_notification_consent WHERE user_id=2 AND channel='email' AND topic='reminders'").fetchone()[0]=="active"
        assert conn.execute("SELECT count(*) FROM num_news_email_suppression").fetchone()[0]==1
    # A same-inbox re-selection cannot bypass the local suppression until future
    # marketing reactivation is independently verified and reconciled.
    assert submit(second,"save",CHOICES).status_code==303
    assert admin("refresh",id=1).status_code==303
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT audience_count FROM num_news_campaign WHERE id=1").fetchone()[0]==0
    assert guest.post(url,data={"confirm":"1"}).status_code==200
    # Old mailbox token may still suppress the old address but not a newly verified one.
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE num_email_address SET address='new@example.test',verified_at=2 WHERE user_id=3")
    assert submit(second,"save",CHOICES).status_code==303
    assert guest.post(url,data={"confirm":"1"}).status_code==200
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT state FROM num_notification_consent WHERE user_id=3 AND channel='email' AND topic='news'").fetchone()[0]=="active"
    assert guest.get("/notifications/unsubscribe/"+"x"*32).status_code==404


def test_campaign_unconfigured_is_fail_closed(tmp_path):
    app,_=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test"); guest=Client(app,Response)
    assert "Только подготовка" in owner.get(ADMIN).text
    assert owner.post(ADMIN,data={"csrf":csrf(owner,ADMIN),"action":"control","enabled":"1","confirm":"ENABLE TELEGRAM"}).status_code==409
    assert guest.post("/api/news-campaign/v1/claim",json={}).status_code==404
