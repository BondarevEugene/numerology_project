"""Food_Porn-style signed hosted payment contract, without contacting a provider."""
import re
import sqlite3
from io import BytesIO

from app import create_app
from commerce import SIGNED, signature
from pypdf import PdfReader

READ="/cabinet/reading"
ADMIN="/admin/commerce"
WEBHOOK="/payments/wayforpay/webhook"
BIRTH="2000-02-17"
TEST_SECRET="fixture-not-real-merchant-secret"
OPS="read_token_XYZ1234567890abcdefghijkl"
WRITE="write_token_7890XYZ123456abcdefghijkl"


def csrf(client,path):
    return re.search(rb'name="csrf" value="([^"]+)"',client.get(path).data)[1].decode()


def register(client,name):
    assert client.post("/register",data={"csrf":csrf(client,"/register"),"login":name,"password":"private-testpassword123","invite":"commerce-test-invite"}).status_code==303


def payload(ref,amount="199.00",status="Approved",reason=1100,merchant="fixture_merchant"):
    data={"merchantAccount": merchant,"orderReference": ref,"amount": amount,"currency": "UAH","authCode": "111111","cardPan": "42****4242","transactionStatus": status,"reasonCode": reason}
    data["merchantSignature"]=signature(TEST_SECRET,[data[k] for k in SIGNED])
    return data


def suite(tmp_path,*,sandbox=False):
    return create_app({
        "TESTING":True,"SECRET_KEY":"commerce-test-key"+"x"*32,"PILOT_CODE":"commerce-test-invite","DATABASE":str(tmp_path/"commerce.sqlite"),
        "SUITE_ENABLED":True,"SESSION_COOKIE_SECURE":False,"NUMEROLOGY_ADMIN_OWNER_ID":"1",
        "NUMEROLOGY_ADMIN_API_TOKEN":OPS,"NUMEROLOGY_ADMIN_WRITE_TOKEN":WRITE,
        "NUMEROLOGY_WFP_ACCOUNT":"fixture_merchant","NUMEROLOGY_WFP_SECRET":TEST_SECRET,
        "NUMEROLOGY_WFP_DOMAIN":"example.test","NUMEROLOGY_WFP_MODE":"sandbox" if sandbox else "live",
        "NUMEROLOGY_WFP_LIVE_ENABLED":not sandbox,"NUMEROLOGY_WFP_TERMS":"https://example.test/terms","NUMEROLOGY_WFP_SUPPORT":"https://example.test/support",
    })


def update(client,revision,mode,price="199.00"):
    return client.post(ADMIN,data={"csrf":csrf(client,ADMIN),"revision":revision,"mode":mode,"price":price,"confirm":"1"})


def purchase(client,revision,birth=BIRTH):
    return client.post(READ,data={"csrf":csrf(client,READ),"action":"buy","birth":birth,"revision":revision,"purchase_consent":"1"})


def download(client,birth=BIRTH,action="pdf"):
    return client.post(READ,data={"csrf":csrf(client,READ),"action":action,"birth":birth,"email_consent":"1"})


def test_full_flow_and_isolation(tmp_path):
    app=suite(tmp_path)
    owner,client,other,external=app.test_client(),app.test_client(),app.test_client(),app.test_client()
    register(owner,"commerce-owner")
    register(client,"commerce-client")
    register(other,"commerce-other")
    assert client.get(ADMIN).status_code==404
    assert client.get("/api/ops/v1/commerce").status_code==401
    # Existing pilot is preserved until explicit owner activation.
    assert download(client).mimetype=="application/pdf"
    assert update(owner,0,"paid").status_code==303
    assert update(owner,0,"paid","250").status_code==409
    assert download(client).status_code==402
    assert download(client,action="email").status_code==402
    assert download(client,action="pdf_v2_day").status_code==402
    preview=client.post(READ,data={"csrf":csrf(client,READ),"action":"preview","birth":BIRTH})
    assert "199.00" in preview.text and "Оформить заказ" in preview.text and "Скачать портрет · 22 страницы" not in preview.text
    first=purchase(client,1)
    assert first.status_code==303
    path=first.location
    ref=path.rsplit("/",1)[-1]
    assert purchase(client,1).location==path
    assert other.get(path).status_code==404
    assert other.post(path,data={"csrf":csrf(other,READ),"action":"check"}).status_code==404
    checkout=client.get(path)
    assert 'action="https://secure.wayforpay.com/pay"' in checkout.text
    assert 'name="amount" value="199.00"' in checkout.text
    assert TEST_SECRET not in checkout.text
    assert "form-action 'self' https://secure.wayforpay.com" in checkout.headers["Content-Security-Policy"]
    assert BIRTH not in re.search(r'<form method="post" action="https://secure.wayforpay.com/pay".*?</form>',checkout.text,re.DOTALL)[0]
    assert update(owner,1,"paid","250").status_code==303
    assert 'name="amount" value="199.00"' in client.get(path).text
    assert purchase(client,2).location==path
    assert purchase(client,1).status_code==409
    assert external.post("/payments/wayforpay/return",data={"transactionStatus":"Approved","orderReference":ref}).status_code==303
    assert download(client).status_code==402
    for bad in ({**payload(ref),"merchantSignature":"0"*32},payload(ref,"250.00"),payload(ref,merchant="other_merchant"),{**payload(ref),"currency":"USD"}):
        assert external.post(WEBHOOK,json=bad).status_code==400
    assert external.post(WEBHOOK,json=payload(ref,status="InProcessing",reason=1101)).status_code==200
    assert download(client).status_code==402
    for _ in range(2):
        ack=external.post(WEBHOOK,json=payload(ref))
        assert ack.status_code==200
        reply=ack.json
        assert reply["signature"]==signature(TEST_SECRET,[ref,"accept",reply["time"]])
    pdf=download(client)
    assert pdf.mimetype=="application/pdf" and len(PdfReader(BytesIO(pdf.data)).pages)==22
    assert download(other).status_code==402
    assert download(client,"2000-02-18").status_code==402
    assert update(owner,2,"paused","250").status_code==303
    assert download(client).status_code==200
    assert download(other).status_code==402
    assert purchase(other,3).status_code==409
    assert external.post(WEBHOOK,json=payload(ref,status="Refunded",reason=1100)).status_code==200
    assert download(client).status_code==402
    assert external.post(WEBHOOK,json=payload(ref)).status_code==200
    assert download(client).status_code==402
    assert "Возвращён" in client.get(path).text
    assert owner.post("/admin/commerce/vip",data={"csrf":csrf(owner,ADMIN),"user_id":3,"enabled":"1","confirm":"1"}).status_code==303
    assert download(other).status_code==200
    assert owner.post("/admin/commerce/vip",data={"csrf":csrf(owner,ADMIN),"user_id":3,"enabled":"0","confirm":"1"}).status_code==303
    assert download(other).status_code==402
    with sqlite3.connect(tmp_path/"commerce.sqlite") as conn:
        assert conn.execute("SELECT COUNT(*) FROM num_commerce_order").fetchone()[0]==1
        assert conn.execute("SELECT COUNT(*) FROM num_commerce_entitlement").fetchone()[0]==0
        # Payment ledger itself never holds the birth date, PAN or signature.
        assert BIRTH not in str(conn.execute("SELECT * FROM num_commerce_order").fetchall())
        assert "42****4242" not in str(conn.execute("SELECT * FROM num_commerce_order").fetchall())
    admin=owner.get(ADMIN).text
    assert BIRTH not in admin and TEST_SECRET not in admin
    api=external.get("/api/ops/v1/commerce",headers={"Authorization":"Bearer "+OPS})
    assert api.status_code==200 and api.json["counts"]["refunded"]==1 and api.json["collected_minor"]==0
    assert ref not in api.text and BIRTH not in api.text
    assert external.post("/api/ops/v1/commerce",headers={"Authorization":"Bearer "+OPS},json={"mode":"pilot","price_minor":100,"revision":3,"confirm":True}).status_code==401
    assert external.post("/api/ops/v1/commerce",headers={"Authorization":"Bearer "+WRITE},json={"mode":"pilot","price_minor":100,"revision":3,"confirm":True}).status_code==200


def test_sandbox_and_unsigned_status_never_unlock(tmp_path):
    app=suite(tmp_path,sandbox=True)
    owner,client,external=app.test_client(),app.test_client(),app.test_client()
    register(owner,"sandbox-owner")
    register(client,"sandbox-client")
    assert update(owner,0,"paid").status_code==409
    assert update(owner,0,"sandbox").status_code==303
    path=purchase(client,1).location
    ref=path.rsplit("/",1)[-1]
    app.config["NUMEROLOGY_WFP_STATUS_TRANSPORT"]=lambda body: {**payload(ref),"merchantSignature":"0"*32}
    result=client.post(path,data={"csrf":csrf(client,path),"action":"check"})
    assert result.status_code==303 and "unavailable" in result.location
    assert download(client).status_code==402
    assert external.post(WEBHOOK,json=payload(ref)).status_code==200
    assert download(client).status_code==402
    assert "Тестовый платёж подтверждён" in client.get(path).text
    assert owner.get(ADMIN).status_code==200


def test_verified_status_poll_and_live_gate(tmp_path):
    app=suite(tmp_path)
    owner,client=app.test_client(),app.test_client()
    register(owner,"poll-owner")
    register(client,"poll-client")
    app.config["NUMEROLOGY_WFP_LIVE_ENABLED"]=False
    assert update(owner,0,"paid").status_code==409
    app.config["NUMEROLOGY_WFP_LIVE_ENABLED"]=True
    assert update(owner,0,"paid").status_code==303
    path=purchase(client,1).location
    ref=path.rsplit("/",1)[-1]
    app.config["NUMEROLOGY_WFP_STATUS_TRANSPORT"]=lambda body: payload(ref)
    assert client.post(path,data={"csrf":csrf(client,path),"action":"check"}).status_code==303
    assert download(client).status_code==200
    assert client.post(path,data={"csrf":csrf(client,path),"action":"check"}).status_code==429
    app.config["NUMEROLOGY_WFP_SECRET"]=""
    assert download(client).status_code==200


def test_email_admin_roles_and_free_pdf(tmp_path):
    app = suite(tmp_path)
    owner, staff, client = (app.test_client() for _ in range(3))
    register(owner, "new-owner")
    register(staff, "new-staff")
    register(client, "new-client")
    assert update(owner, 0, "paid").status_code == 303
    assert download(owner).mimetype == "application/pdf"
    assert download(staff).status_code == 402
    assert download(client).status_code == 402
    open_order = purchase(staff, 1).location
    assert 'action="https://secure.wayforpay.com/pay"' in staff.get(open_order).text
    grants = "/admin/access/email"
    address = "staff@example.test"
    data = {"address": address, "action": "grant", "confirm": "1"}
    assert client.post(grants, data={**data, "csrf": csrf(client, READ)}).status_code == 404
    response = owner.post(grants, data={**data, "csrf": csrf(owner, "/admin")})
    assert response.status_code == 303 and "pending" in response.location
    assert staff.get("/admin").status_code == 404
    assert download(staff).status_code == 402
    sent = []
    app.config.update(EMAIL_DELIVERY_ENABLED=True, EMAIL_FROM="noreply@example.test",
                      EMAIL_TRANSPORT=lambda *args: sent.append(args) or "accepted")
    route = "/cabinet/email"
    assert staff.post(route, data={"csrf": csrf(staff, route), "action": "request", "address": address, "consent": "1"}).status_code == 303
    code = re.search(r"\b[0-9]{6}\b", sent[-1][2]).group()
    # Merely knowing the address or another account's code cannot grant access.
    assert client.post(route, data={"csrf": csrf(client, route), "action": "verify", "code": code}).status_code == 303
    assert client.get("/admin").status_code == 404
    assert staff.post(route, data={"csrf": csrf(staff, route), "action": "verify", "code": code}).status_code == 303
    staff_admin = staff.get("/admin")
    assert staff_admin.status_code == 200 and "Администратор" in staff_admin.text
    assert address not in staff_admin.text and "Назначить администратора" not in staff_admin.text
    assert staff.get(ADMIN).status_code == 404
    assert staff.post(grants, data={**data, "csrf": csrf(staff, READ)}).status_code == 404
    assert staff.post("/admin/features", data={"csrf": csrf(staff, READ), "key": "atlas", "enabled": "0"}).status_code == 403
    assert staff.post("/admin/access", data={"csrf": csrf(staff, READ), "user_id": 3, "action": "suspend"}).status_code == 403
    assert staff.get("/admin/knowledge").status_code == 200
    assert download(staff).mimetype == "application/pdf"
    assert 'action="https://secure.wayforpay.com/pay"' not in staff.get(open_order).text
    assert "Этот PDF доступен бесплатно" in staff.get(open_order).text
    assert download(client).status_code == 402
    assert update(owner, 1, "paused").status_code == 303
    assert download(staff).mimetype == "application/pdf"
    assert download(owner).mimetype == "application/pdf"
    # Removing a verified email immediately removes the role and free access.
    assert staff.post(route, data={"csrf": csrf(staff, route), "action": "remove"}).status_code == 303
    assert staff.get("/admin").status_code == 404
    assert download(staff).status_code == 402
    assert owner.post(grants, data={**data, "action": "revoke", "csrf": csrf(owner, "/admin")}).status_code == 303
    with sqlite3.connect(tmp_path/"commerce.sqlite") as conn:
        assert conn.execute("SELECT count(*) FROM num_admin_email").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM num_commerce_order WHERE state='pending'").fetchone()[0] == 1


def test_conflicts_are_readable_and_do_not_change_policy(tmp_path):
    app = suite(tmp_path)
    owner = app.test_client()
    register(owner, "conflict-owner")
    app.config["NUMEROLOGY_WFP_LIVE_ENABLED"] = False
    invalid = update(owner, 0, "paid")
    assert invalid.status_code == 409 and "Настройки не изменены" in invalid.text
    assert "WayForPay" in invalid.text and "Продажи пока недоступны" in invalid.text
    assert 'value="paid" disabled' in invalid.text
    assert update(owner, 0, "pilot", "199").status_code == 303
    stale = update(owner, 0, "pilot", "299")
    assert stale.status_code == 409 and "Настройки уже изменились" in stale.text
    assert 'value="199.00"' in stale.text
    assert update(owner, 1, "sandbox").status_code == 409
    assert update(owner, 1, "pilot", "abc").status_code == 400
    assert download(owner).mimetype == "application/pdf"
