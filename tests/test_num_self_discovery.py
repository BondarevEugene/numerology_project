"""A real private recurring journey with shared experiments and monthly PDF."""
import re
import sqlite3
from datetime import timedelta
from io import BytesIO

from app import create_app
from personality_lab import today
from pypdf import PdfReader

PATH = "/cabinet/self-discovery"


def token(client, path):
    return re.search(rb'name="csrf" value="([^"]+)"', client.get(path).data)[1].decode()


def register(client, username):
    assert client.post("/register", data={
        "csrf": token(client,"/register"),"login":username,
        "password":"test-long-private-password","invite":"test-discovery-invite",
    }).status_code == 303


def test_recurring_loop(tmp_path):
    dbpath = tmp_path / "discovery.sqlite"
    app = create_app({
        "TESTING": True,"SECRET_KEY":"discovery-test-"+"x"*32,
        "PILOT_CODE":"test-discovery-invite","DATABASE":str(dbpath),
        "SUITE_ENABLED":True,"SESSION_COOKIE_SECURE":False,
    })
    owner, other = app.test_client(), app.test_client()
    assert owner.get(PATH).status_code == 302
    register(owner,"discovery-one")
    register(other,"discovery-two")
    assert PATH in owner.get("/cabinet").text
    page = owner.get(PATH+"?theme=8")
    assert page.status_code == 200 and "распределении" in page.text
    csrf = token(owner, PATH)
    payload = {
        "csrf":csrf,"action":"journal_save","mood":"calm","topic":"decision",
        "event":"Личный секрет <script>bad</script>","thought":"Собственные мысли","consent":"1",
    }
    assert owner.post(PATH,data={**payload,"consent":"0"}).status_code == 400
    assert owner.post(PATH,data={**payload,"mood":"invented"}).status_code == 400
    assert owner.post(PATH,data=payload).status_code == 303
    assert "Личный секрет &lt;script&gt;" in owner.get(PATH).text
    assert "Личный секрет" not in other.get(PATH).text
    assert "Нет данных" in owner.get(PATH).text
    now = today()
    month = now.strftime("%Y-%m")
    step = {"csrf":csrf,"action":"practice","domain":"relationships",
            "planned_day":now.isoformat(),"step":"Тестовый шаг","consent":"1"}
    assert owner.post(PATH,data=step).status_code == 303
    assert owner.post(PATH,data=step).status_code == 303
    assert owner.post(PATH,data={**step,"planned_day":(now+timedelta(days=7)).isoformat()}).status_code == 400
    with sqlite3.connect(dbpath) as conn:
        assert conn.execute("SELECT COUNT(*) FROM personality_experiment").fetchone()[0] == 1
        eid = conn.execute("SELECT id FROM personality_experiment").fetchone()[0]
    result = {"action":"practice_update","experiment":eid,"status":"tried","observation":"Я попробовал","consent":"1"}
    assert other.post(PATH,data={**result,"csrf":token(other,PATH)}).status_code == 404
    assert owner.post(PATH,data={**result,"csrf":csrf}).status_code == 303
    assert "Тестовый шаг" in owner.get("/cabinet/personality-lab").text
    assert "Тестовый шаг" not in other.get(PATH).text
    book_path = "/cabinet/development-book"
    assert month in owner.get(book_path+"?month="+month).text
    pdf = owner.post(book_path,data={"csrf":csrf,"month":month,"theme":"modern","section":["journal","experiments"],"consent":"1"})
    assert pdf.status_code == 200
    output = " ".join(p.extract_text() for p in PdfReader(BytesIO(pdf.data)).pages)
    assert "Мой дневник наблюдений" in output
    assert "Спокойствие" in output and "Тестовый шаг" in output
    assert "Личный секрет" not in output and "Собственные мысли" not in output
    assert owner.post(PATH,data={"csrf":csrf,"action":"journal_delete","consent":"1"}).status_code == 303
    assert "Личный секрет" not in owner.get(PATH).text
    with sqlite3.connect(dbpath) as conn:
        conn.execute("INSERT INTO num_admin_feature(key,enabled) VALUES('personality',0)")
    assert owner.get(PATH).status_code == 404
    assert PATH not in owner.get("/cabinet").text
