"""Explicit consent with real registration, verification and linked Telegram endpoints."""
import re
import sqlite3

from werkzeug.datastructures import MultiDict
from werkzeug.test import Client
from werkzeug.wrappers import Response

from notification_preferences import VERSION
from test_num_admin import csrf, login, setup

TOKEN="synthetic-notification-bridge-"+"b"*32
PEPPER="synthetic-notification-pepper-"+"p"*32
CHAT=123456789
PATH="/cabinet/notifications"
CHOICES=("email:news","email:reminders","telegram:news","telegram:reminders")


def hidden(client,name):
    match=re.search(rf'name="{name}" value="([^"]+)"',client.get(PATH).text)
    assert match
    return match[1]


def submit(client,action,choices=(),**kw):
    fields={"csrf":csrf(client,PATH),"action":action,"version":VERSION,"lang":"uk","revision":hidden(client,"revision"),**kw}
    return client.post(PATH,data=MultiDict([*fields.items(),*(("choice",choice) for choice in choices)]))


def states(path,uid):
    with sqlite3.connect(path) as conn:
        return {(r[0],r[1]):r[2] for r in conn.execute("SELECT channel,topic,state FROM num_notification_consent WHERE user_id=?",(uid,))}


def test_registration_preferences_and_channel_lifecycle(tmp_path):
    sent=[]
    def transport(*values):
        sent.append(values)
        return "accepted"
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1",
                   EMAIL_DELIVERY_ENABLED=True,EMAIL_FROM="noreply@example.test",EMAIL_TRANSPORT=transport,
                   TELEGRAM_BRIDGE_TOKEN=TOKEN,TELEGRAM_PEPPER=PEPPER,TELEGRAM_BOT_USERNAME="test_notification_bot")
    client=Client(app,Response)
    guest=Client(app,Response)
    bot=Client(app,Response)
    existing=login(app,"client-test")
    def api(action="status",topic="",telegram_id=CHAT,token=TOKEN):
        return bot.post("/api/telegram/v1/notifications",json={"telegram_id":telegram_id,"action":action,"topic":topic},
                        headers={"Authorization":"Bearer "+token})

    assert guest.get(PATH).status_code==302
    assert "After signing up" in guest.get("/register?lang=en").text
    assert "Не загубимося?" not in guest.get("/register?lang=uk").text # only informational registration prompt
    assert "Після реєстрації" in guest.get("/register?lang=uk").text
    assert 'href="/cabinet/notifications"' in existing.get("/cabinet").text
    assert not re.findall(r'name="choice"[^>]+checked',existing.get(PATH).text)
    response=client.post("/register",data={"csrf":csrf(client,"/register"),"login":"new-notify",
                 "password":"local-only-password-123","invite":"local-pilot-invite","notification_lang":"uk",
                 "choice":"email:news","action":"save"}) # ignored even when forged on registration
    assert response.status_code==303 and PATH in response.location
    with sqlite3.connect(path) as conn:
        uid=conn.execute("SELECT id FROM account WHERE login='new-notify'").fetchone()[0]
    assert states(path,uid)=={} and not sent
    page=client.get(PATH)
    assert "Не загубимося?" in page.text and "Не зараз — без підписки" in page.text
    assert len(re.findall(r'name="choice"[^>]+checked',page.text))==4
    assert client.post(PATH,data={"action":"save","choice":"telegram:news"}).status_code==400
    assert submit(client,"save",("email:news","unknown:news")).status_code==400
    assert submit(client,"save",CHOICES).status_code==303
    assert set(states(path,uid).values())=={"pending"} and not sent
    assert api().json=={"status":"not_linked"}
    # Email verification retains transactional email only, and is not an activation.
    email="/cabinet/email"
    assert client.post(email,data={"csrf":csrf(client,email),"action":"request","address":"notify@example.test","consent":"1"}).status_code==303
    assert len(sent)==1
    code=re.search(r"\b[0-9]{6}\b",sent[0][2]).group()
    assert client.post(email,data={"csrf":csrf(client,email),"action":"verify","code":code}).status_code==303
    assert set(states(path,uid).values())=={"pending"}
    assert "Канал підтверджено — збережи вибір ще раз" in client.get(PATH+"?lang=uk").text
    # Real existing Telegram pairing, with no new token or secret for preferences.
    begin=client.post("/telegram",data={"csrf":csrf(client,"/telegram"),"action":"begin"})
    pair=re.search(r"start=pair_([A-Za-z0-9_-]{32})",begin.text).group(1)
    claim=bot.post("/api/telegram/v1/claim",json={"token":pair,"telegram_id":CHAT},
                   headers={"Authorization":"Bearer "+TOKEN})
    assert claim.status_code==200
    assert client.post("/telegram",data={"csrf":csrf(client,"/telegram"),"action":"confirm","code":claim.json["code"]}).status_code==303
    assert api().json["preferences"]=={"news":"pending","reminders":"pending"}
    assert api(token="wrong").status_code==403 and api(telegram_id=CHAT+1).json=={"status":"not_linked"}
    assert api("subscribe","news").status_code==400
    # Explicit save after verification activates only the selected topics.
    assert submit(client,"save",CHOICES).status_code==303
    assert set(states(path,uid).values())=={"active"}
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM num_notification_consent WHERE user_id=? AND granted_at IS NOT NULL AND version=? AND locale='uk'",(uid,VERSION)).fetchone()[0]==4
        before=conn.execute("SELECT count(*) FROM num_notification_event WHERE user_id=?",(uid,)).fetchone()[0]
        # Existing daily advice is separate from optional notification settings.
        conn.execute("INSERT INTO daily_advice_subscription VALUES(?,?,?,?,?,?,?)",(uid,b"synthetic-only",8,"UTC",480,"practice","2027-01-01"))
    assert submit(client,"save",CHOICES).status_code==303
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM num_notification_event WHERE user_id=?",(uid,)).fetchone()[0]==before
    stale=hidden(client,"revision")
    assert api("disable","news").json["preferences"]=={"news":"off","reminders":"active"}
    response=submit(client,"save",CHOICES,revision=stale)
    assert response.status_code==303 and "conflict" in response.location
    assert states(path,uid)["telegram","news"]=="off"
    assert api("disable","all").json["preferences"]=={"news":"off","reminders":"off"}
    assert states(path,uid)["email","news"]=="active"
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM daily_advice_subscription WHERE user_id=?",(uid,)).fetchone()[0]==1
    # Revoke either channel clears its opt-in; no automatic re-enable on a new identity.
    assert submit(client,"save",CHOICES).status_code==303
    assert client.post(email,data={"csrf":csrf(client,email),"action":"remove"}).status_code==303
    assert states(path,uid)["email","news"]=="off"
    assert client.post("/telegram",data={"csrf":csrf(client,"/telegram"),"action":"revoke","confirm":"1"}).status_code==303
    assert states(path,uid)["telegram","news"]=="off"
    assert api().json=={"status":"not_linked"}
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM num_notification_event WHERE source='channel-removed' AND user_id=?",(uid,)).fetchone()[0]==4
        assert conn.execute("SELECT count(*) FROM num_notification_consent WHERE state='active'").fetchone()[0]==0
        assert conn.execute("SELECT count(*) FROM num_email_event WHERE kind='verification'").fetchone()[0]==1
    assert len(sent)==1 # no campaign or notification activity


def test_skip_preselected_onboarding_and_existing_opt_in_is_independent(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    client=Client(app,Response)
    assert client.post("/register",data={"csrf":csrf(client,"/register"),"login":"skip-notify",
                "password":"local-test-password123","invite":"local-pilot-invite","notification_lang":"en"}).status_code==303
    assert "Not now" in client.get(PATH).text
    assert submit(client,"skip",CHOICES).status_code==303
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM num_notification_consent").fetchone()[0]==0
    assert "Not now" not in client.get(PATH+"?lang=en").text
    assert not re.findall(r'name="choice"[^>]+checked',client.get(PATH).text)
    assert submit(client,"skip").status_code==400
    assert submit(client,"save",("email:news",)).status_code==303
    with sqlite3.connect(path) as conn:
        uid=conn.execute("SELECT id FROM account WHERE login='skip-notify'").fetchone()[0]
    assert states(path,uid)=={("email","news"):"pending"}
    assert submit(client,"disable",CHOICES).status_code==303
    assert states(path,uid)=={("email","news"):"off"}
    assert not re.findall(r'name="choice"[^>]+checked',client.get(PATH+"?lang=en").text)


def test_binding_replacement_and_account_delete_invalidate_consent(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1",
                   TELEGRAM_BRIDGE_TOKEN=TOKEN,TELEGRAM_PEPPER=PEPPER,TELEGRAM_BOT_USERNAME="test_notification_bot")
    account=login(app,"client-test")
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("INSERT INTO num_email_address VALUES(?,?,?)",(2,"first@example.test",1234))
        conn.execute("INSERT INTO telegram_link VALUES(?,?)",(2,"synthetic-link-hash"))
    assert submit(account,"save",CHOICES).status_code==303
    assert set(states(path,2).values())=={"active"}
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE num_email_address SET address=?,verified_at=? WHERE user_id=2",("second@example.test",4321))
    assert states(path,2)["email","news"]=="off"
    assert states(path,2)["telegram","news"]=="active"
    assert submit(account,"save",CHOICES).status_code==303
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("DELETE FROM account WHERE id=2")
        assert conn.execute("SELECT count(*) FROM num_notification_consent WHERE user_id=2").fetchone()[0]==0
        assert conn.execute("SELECT count(*) FROM num_notification_event WHERE user_id=2").fetchone()[0]==0
