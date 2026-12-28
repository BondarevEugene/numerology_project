"""No remote DB, bot or credentials required; combined service entry point."""
import re
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from werkzeug.test import Client
from werkzeug.wrappers import Response

from numerology_suite import create_app


class SuiteTest(unittest.TestCase):
    def test_both_sites_and_existing_portal_route(self):
        with TemporaryDirectory() as folder:
            client = Client(create_app({
                "TESTING":True,"DATABASE":str(Path(folder)/"portal.sqlite"),
                "SECRET_KEY":"test-only-"+"s"*32,"PILOT_CODE":"test-only-invite-long",
                "SESSION_COOKIE_SECURE":False,
            }),Response)
            portal=client.get("/")
            assert portal.status_code==200 and "/numerology/" in portal.text
            assert "две числовые традиции" not in portal.text
            assert 'nm-number-ring' not in portal.text and 'nm-orbit-node' not in portal.text
            assert portal.text.count('class="nm-electron-motion ')==3
            assert portal.text.count('href="#nm-molecular-fragment"')==3
            assert 'id="nm-pause-motion"' in portal.text and '/static/numerology-orbit.css' in portal.text
            animation=client.get("/static/numerology-orbit.css")
            assert animation.status_code==200 and b"prefers-reduced-motion" in animation.data
            animation.close()
            art=client.get("/numerology/static/images/vitruvian.png")
            assert art.status_code==200 and art.data.startswith(b"\x89PNG")
            art.close()
            legacy=client.get("/numerology/")
            assert legacy.status_code==200 and "Нумерология" in legacy.text
            assert 'action="/numerology/"' in legacy.text and "/numerology/static/hr_v82.css" in legacy.text
            css=client.get("/numerology/static/hr_v82.css")
            assert css.status_code==200
            css.close()
            r=client.post("/numerology/",data={"birth":"1992-09-14","action":"report"})
            assert r.status_code==200 and "Психоматрица" in r.text
            assert "22-страничный PDF" in r.text
            pdf=client.post("/numerology/",data={"birth":"1992-09-14","action":"pdf"})
            assert pdf.status_code==200 and pdf.data.startswith(b"%PDF")
            assert client.get("/graph").status_code==302
            register=client.get("/register")
            csrf=re.search(r'name="csrf" value="([^"]+)"',register.text).group(1)
            assert client.post("/register",data={"csrf":csrf,"login":"demo","password":"test-only-password-123","invite":"test-only-invite-long"}).status_code==303
            cabinet=client.get("/cabinet")
            assert cabinet.status_code==200 and "Мой кабинет" in cabinet.text
            graph=client.get("/graph")
            assert graph.status_code==200 and "Архив маршрутов" in graph.text
            csrf=re.search(r'name="csrf" value="([^"]+)"',graph.text).group(1)
            assert client.post("/tracks/mind/start",data={"csrf":csrf}).status_code==403
            assert client.get("/numerology/healthz").status_code==200
            with sqlite3.connect(str(Path(folder)/"portal.sqlite")) as db:
                uid=db.execute("SELECT id FROM account WHERE login='demo'").fetchone()[0]
                db.execute("INSERT INTO route(user_id,track,started,completed) VALUES(?,?,?,?)",
                           (uid,"mind","2026-12-20",1))
            archive=client.get("/graph")
            assert "1 / 3" in archive.text and "Отметить выполненным" not in archive.text
            assert "Выбрать направление" not in archive.text
            assert client.post("/tracks/mind/steps/2",data={"csrf":csrf}).status_code==403
            assert "Архив прежних маршрутов" in client.get("/cabinet").text
            assert not client.get("/cabinet").text.count("Выбери, куда расти")
            page=client.get("/cabinet/reading")
            csrf=re.search(r'name="csrf" value="([^"]+)"',page.text).group(1)
            reading={"csrf":csrf,"birth":"1990-03-02","action":"preview"}
            preview=client.post("/cabinet/reading",data=reading)
            assert preview.status_code==200
            assert "Полная дата · архив портала" not in preview.text and "Число сознания · день рождения" in preview.text
            assert preview.text.count('class="np-chapter"') == 19
            assert "локальная база знаний" in preview.text
            assert preview.text.count("data-digit-card=")==9
            assert preview.text.count("data-digit-target=")==27
            assert preview.text.index("np-matrix-reading") < preview.text.index("np-square") < preview.text.index("np-digit-panel")
            js=client.get("/static/numerology-portrait.js")
            assert js.status_code==200
            js.close()
            assert "1990-03-02" not in client.get("/cabinet").text
            assert client.post("/cabinet/reading",data={**reading,"action":"save"}).status_code==400
            result=client.post("/cabinet/reading",data={**reading,"action":"save","confirm":"1"})
            assert result.status_code==303
            assert "1990-03-02" in client.get("/cabinet").text
            assert client.get(result.location).status_code==200
            assert client.post("/cabinet/reading",data={**reading,"action":"pdf"}).data.startswith(b"%PDF")
            other=Client(client.application,Response)
            form=other.get("/register")
            other_csrf=re.search(r'name="csrf" value="([^"]+)"',form.text).group(1)
            assert other.post("/register",data={"csrf":other_csrf,"login":"other","password":"test-only-password-123","invite":"test-only-invite-long"}).status_code==303
            assert other.get(result.location).status_code==404
            assert "1990-03-02" not in other.get("/cabinet").text
            entry_id=result.location.split("id=")[1]
            assert client.post("/cabinet/reading",data={"csrf":csrf,"action":"delete","id":entry_id,"confirm":"1"}).status_code==303
            assert "1990-03-02" not in client.get("/cabinet").text




if __name__=="__main__":unittest.main()
