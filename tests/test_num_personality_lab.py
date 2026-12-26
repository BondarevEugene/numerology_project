import re
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from numerology_bot.personality_v2 import PersonalityCatalog
from personality_lab import today
from test_num_personality_v2 import fixture
from werkzeug.test import Client
from werkzeug.wrappers import Response

from numerology_suite import create_app


class LabTests(unittest.TestCase):
    def test_private_checkins_and_optional_symbolic_view(self):
        seen = []
        async def read(n, lang):
            seen.append((n, lang))
            return fixture(n)
        with TemporaryDirectory() as folder:
            db_path = str(Path(folder)/"p.sqlite")
            app = create_app({"TESTING": True, "DATABASE": db_path,
                "SECRET_KEY": "test-key-"+"x"*32, "PILOT_CODE": "test-only-invite",
                "SESSION_COOKIE_SECURE": False, "PERSONALITY_V2_ENABLED": True,
                "PERSONALITY_V2_CATALOG": PersonalityCatalog(read)})
            first = Client(app, Response)
            url = "/cabinet/personality-lab"
            assert first.get(url).status_code == 302
            assert first.get("/atlas").status_code == 404

            def login(client, name):
                page = client.get("/register")
                csrf = re.search(r'name="csrf" value="([^"]+)"',page.text)[1]
                assert client.post("/register",data={"csrf":csrf,"login":name,"password":"test-only-password-123",
                    "invite":"test-only-invite"}).status_code == 303
                page = client.get(url)
                assert page.status_code == 200
                return re.search(r'name="csrf" value="([^"]+)"',page.text)[1]

            csrf = login(first,"demo")
            assert url in first.get("/cabinet").text
            assert "Пока нет наблюдений" in first.get(url).text
            day = today().isoformat()
            body={"csrf":csrf,"action":"save","day":day,"rating_work":"7","rating_rest":"0"}
            assert first.post(url,data=body).status_code == 400
            assert first.post(url,data={**body,"consent":"1","rating_work":"11"}).status_code == 400
            assert first.post(url,data={**body,"consent":"1"}).status_code == 303
            assert first.post(url,data={"csrf":csrf,"action":"save","day":day,"rating_work":"8","consent":"1"}).status_code == 303
            assert not seen
            page=first.get(url+"?focus=work")
            assert "8/10" in page.text
            csv=first.post(url,data={"csrf":csrf,"action":"export"})
            assert f"{day},work,8" in csv.text and f"{day},rest,0" in csv.text
            with sqlite3.connect(db_path) as c:
                owner=c.execute("SELECT id FROM account WHERE login='demo'").fetchone()[0]
                r=c.execute("INSERT INTO numerology_reading(user_id,birth,saved) VALUES(?,?,?)",
                            (owner,"2000-02-17",day))
                rid=r.lastrowid
            scope={"csrf":csrf,"action":"reflect","method":"day","reading":rid}
            assert first.post(url,data=scope).status_code == 400
            assert not seen
            assert first.post(url+"?focus=work",data={**scope,"consent":"1"}).status_code == 200
            assert seen == [(8,"ru")]
            second=Client(app,Response); csrf2=login(second,"another")
            assert "Пока нет наблюдений" in second.get(url+"?focus=work").text
            assert f"{day},work,8" not in second.post(url,data={"csrf":csrf2,"action":"export"}).text
            assert second.post(url,data={**scope,"csrf":csrf2,"consent":"1"}).status_code == 404
            assert second.post(url,data={"csrf":csrf2,"action":"delete","day":day,"confirm":"1"}).status_code == 404
            assert first.post(url,data={"csrf":csrf,"action":"delete","day":day,"confirm":"1"}).status_code == 303
            assert f"{day},work,8" not in first.post(url,data={"csrf":csrf,"action":"export"}).text
            assert first.get(url+"?focus=unknown").status_code==400
