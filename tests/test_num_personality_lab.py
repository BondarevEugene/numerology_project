import re
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from numerology_suite import create_app  # suite sets the explicit shared module roots

# isort: split
from numerology_bot.personality_v2 import PersonalityCatalog
from personality_lab import today
from test_num_personality_v2 import fixture
from werkzeug.test import Client
from werkzeug.wrappers import Response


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
            assert first.get("/atlas").status_code == 200  # Published cultural atlas; no personal data.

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


class LabDeepTests(unittest.TestCase):
    def test_wheel_and_calendar_do_not_invent_missing_values(self):
        from datetime import timedelta

        from personality_lab import DOMAINS, calendar_grid, comparison, wheel

        axes,rings,full=wheel({"work":0,"rest":10})
        assert len(axes)==8 and len(rings)==5 and not full
        assert next(a for a in axes if a["domain"].key=="work")["value"]==0
        assert next(a for a in axes if a["domain"].key=="work")["x"]==160
        assert next(a for a in axes if a["domain"].key=="meaning")["x"] is None
        assert wheel({d.key:5 for d in DOMAINS})[2]
        assert next(x for x in comparison({"work":0},{"work":7}) if x["domain"].key=="work")["change"]==7
        assert next(x for x in comparison({},{"work":7}) if x["domain"].key=="work")["change"] is None
        end=today()
        days,grid=calendar_grid([{"day":(end-timedelta(days=1)).isoformat(),"domain":"work","value":0}],end)
        assert len(days)==30
        values=next(v for d,v in grid if d.key=="work")
        assert values[-2]==0 and values[-1] is None

    def test_private_experiments_status_export_and_removal(self):
        with TemporaryDirectory() as folder:
            db_path = str(Path(folder)/"p.sqlite")
            app = create_app({"TESTING":True,"DATABASE":db_path,
                "SECRET_KEY":"test-key-"+"x"*32,"PILOT_CODE":"test-only-invite","SESSION_COOKIE_SECURE":False})
            url="/cabinet/personality-lab"
            def own(name):
                c=Client(app,Response)
                csrf=re.search(r'name="csrf" value="([^"]+)"',c.get("/register").text)[1]
                assert c.post("/register",data={"csrf":csrf,"login":name,"password":"test-only-password-123",
                    "invite":"test-only-invite"}).status_code==303
                token=re.search(r'name="csrf" value="([^"]+)"',c.get(url).text)[1]
                return c,token
            first,csrf=own("owner")
            second,csrf2=own("other")
            day=today().isoformat()
            body={"csrf":csrf,"action":"experiment_create","domain":"work","planned_day":day,"step":"=test-only-action"}
            assert first.post(url,data=body).status_code==400
            assert first.post(url,data={**body,"consent":"1","step":"x"*301}).status_code==400
            assert first.post(url,data={**body,"consent":"1"}).status_code==303
            with sqlite3.connect(db_path) as c:
                eid=c.execute("SELECT id FROM personality_experiment").fetchone()[0]
            assert "В планах" in first.get(url).text
            assert "test-only-action" not in second.get(url).text
            payload={"csrf":csrf,"action":"experiment_update","experiment":eid,"status":"tried","observation":"+test-only-observation"}
            assert second.post(url,data={**payload,"csrf":csrf2}).status_code==404
            assert first.post(url,data=payload).status_code==303
            assert "Попробовал" in first.get(url).text
            data=first.post(url,data={"csrf":csrf,"action":"experiment_export"}).text
            assert "'=test-only-action" in data and "'+test-only-observation" in data
            assert "test-only-action" not in second.post(url,data={"csrf":csrf2,"action":"experiment_export"}).text
            assert second.post(url,data={"csrf":csrf2,"action":"experiment_delete","experiment":eid,"confirm":"1"}).status_code==404
            assert first.post(url,data={"csrf":csrf,"action":"experiment_delete","experiment":eid}).status_code==400
            assert first.post(url,data={"csrf":csrf,"action":"experiment_delete","experiment":eid,"confirm":"1"}).status_code==303
            assert "test-only-action" not in first.get(url).text


def test_life_spheres_inline_editor_draft_cancel_and_saved_count():
    """The same private page opens an editor and keeps missing scores distinct from zero."""
    with TemporaryDirectory() as folder:
        app = create_app({
            "TESTING": True, "DATABASE": str(Path(folder) / "p.sqlite"),
            "SECRET_KEY": "test-key-" + "x"*32, "PILOT_CODE": "test-only-invite",
            "SESSION_COOKIE_SECURE": False,
        })
        client = Client(app, Response)
        csrf = re.search(r'name="csrf" value="([^"]+)"', client.get("/register").text)[1]
        assert client.post("/register", data={"csrf": csrf, "login": "spheres",
                           "password": "test-only-password-123", "invite": "test-only-invite"}).status_code == 303
        url = "/cabinet/personality-lab"
        page = client.get(url)
        assert page.text.count('id="checkin"') == 1
        assert 'id="checkin" class="lab-editor">' in page.text
        assert "0 из 8 сегодня" in page.text
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        from personality_lab import DOMAINS
        opened = client.get(url + "?edit=1")
        assert 'id="checkin" class="lab-editor" open' in opened.text
        for d in DOMAINS:
            assert d.short_label in opened.text and d.example in opened.text
            assert opened.text.count(f'name="rating_{d.key}"') == 1
        day = today().isoformat()
        payload = {"csrf": csrf, "action": "save", "day": day, "rating_rest": "0", "rating_work": "6"}
        invalid = client.post(url, data=payload)
        assert invalid.status_code == 400
        assert 'id="checkin" class="lab-editor" open' in invalid.text
        assert 'value="0" selected' in invalid.text and 'value="6" selected' in invalid.text
        cancelled = client.get(url)
        assert 'id="checkin" class="lab-editor">' in cancelled.text
        assert "0 из 8 сегодня" in cancelled.text
        saved = client.post(url, data={**payload, "consent": "1"})
        assert saved.status_code == 303 and saved.location.endswith("#lab-domains")
        page = client.get(saved.location)
        assert "2 из 8 сегодня" in page.text and "Оценки сохранены." in page.text
        assert "Сегодня сохранено: 0/10" in page.text
        assert "Сегодня сохранено: 6/10" in page.text
        # A blank answer must not overwrite the already saved zero.
        assert client.post(url, data={**payload, "rating_rest": "", "rating_work": "7",
                                      "consent": "1"}).status_code == 303
        export = client.post(url, data={"csrf": csrf, "action": "export"}).text
        assert f"{day},rest,0" in export and f"{day},work,7" in export
