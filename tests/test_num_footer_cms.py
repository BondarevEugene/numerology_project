import re

from werkzeug.test import Client
from werkzeug.wrappers import Response

from numerology_suite import create_app


def test_footer_links_owner_managed_and_legacy_consistent(tmp_path):
    app=create_app({"TESTING":True,"SECRET_KEY":"footer-fixture-key"+"s"*32,"PILOT_CODE":"footer-fixture-invite",
                    "DATABASE":str(tmp_path/"footer.sqlite"),"SESSION_COOKIE_SECURE":False,"NUMEROLOGY_ADMIN_OWNER_ID":"1"})
    guest=Client(app,Response)
    owner=Client(app,Response)
    def csrf(c,path):
        return re.search(r'name="csrf" value="([^"]+)"',c.get(path).text).group(1)
    assert guest.get("/admin/footer").status_code==404
    assert "Telegram · NumerologicsBot" in guest.get("/").text
    assert "Telegram · NumerologicsBot" in guest.get("/numerology/").text
    assert "Политика конфиденциальности" in guest.get("/").text
    assert 'href="/legal"' in guest.get("/numerology/").text
    assert owner.post("/register",data={"csrf":csrf(owner,"/register"),"login":"footer-owner",
                 "password":"synthetic-password-123","invite":"footer-fixture-invite"}).status_code==303
    path="/admin/footer"
    data={"csrf":csrf(owner,path),"action":"save","section":"contact","label":"Контакт для проверки",
          "href":"https://example.test/contact","position":5,"visible":"1","confirm":"1"}
    assert owner.post(path,data={**data,"href":"javascript:alert(1)"}).status_code==400
    assert owner.post(path,data={**data,"href":"//example.test/contact"}).status_code==400
    assert owner.post(path,data={**data,"href":"https://user:password@example.test/contact"}).status_code==400
    assert owner.post(path,data=data).status_code==303
    for route in ("/","/learn","/numerology/"):
        page=guest.get(route).text
        assert "Контакт для проверки" in page
        assert "https://example.test/contact" in page
        assert "Olga Voloshka" in page and "Yevhenii Bondariev" in page
    admin=owner.get(path).text
    rid=re.search(r'name="id" value="([0-9]+)"[^>]*>.*?value="Контакт для проверки"',admin,re.DOTALL)
    # Get exact ID from sanitized fixture storage rather than positional form matches.
    import sqlite3
    with sqlite3.connect(tmp_path/"footer.sqlite") as conn:
        target=conn.execute("SELECT id FROM num_footer_link WHERE label='Контакт для проверки'").fetchone()[0]
    assert rid
    assert owner.post(path,data={**data,"id":target,"visible":"0"}).status_code==303
    assert "Контакт для проверки" not in guest.get("/").text
    assert "Контакт для проверки" not in guest.get("/numerology/").text
