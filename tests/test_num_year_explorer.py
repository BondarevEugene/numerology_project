"""Stateless acquisition tools: verify arithmetic, language, isolation and route gates."""
import sqlite3
from datetime import date
from io import BytesIO

import pytest
from app import create_app
from numerology_bot.cycle import calendar_cycles, personal_year
from numerology_bot.year_card import (
    available_years,
    campaign_year,
    months_for,
    phase_for,
    story_card,
)
from PIL import Image
from year_explorer import WORDS, reduction


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING":True, "SECRET_KEY":"p"*40, "PILOT_CODE":"growth-acceptance-test",
        "DATABASE":str(tmp_path/"year.sqlite"), "SUITE_ENABLED":True,"SESSION_COOKIE_SECURE":False,
    })


def test_arithmetic_matches_existing_cycles():
    assert campaign_year(date(2026,12,30)) == 2027
    assert campaign_year(date(2028,1,1)) == 2028
    assert phase_for(17,5,2027) == 6
    assert phase_for(29,2,2027) == personal_year(date(2000,2,29),2027)[1][-1]
    for y in (2026,2027,2028):
        for d in range(1,32):
            birth = date(2000,5,d)
            phase = phase_for(d,5,y)
            assert phase == personal_year(birth,y)[1][-1]
            assert months_for(phase) == tuple(calendar_cycles(birth,date(y,m,1))[1][-1] for m in range(1,13))
    assert reduction("128") == (11,2)
    assert reduction("999999999999") == (108,9)
    for invalid in ("0","000","-1","1.2","1"*13,"123<script>",""):
        with pytest.raises(ValueError):
            reduction(invalid)


@pytest.mark.parametrize("lang",["ru","uk","en"])
def test_public_form_and_generic_sharing(app,lang):
    c=app.test_client()
    available=available_years()
    year=campaign_year()
    assert year in available
    res=c.get(f"/year?lang={lang}")
    assert res.status_code==200 and WORDS[lang]["title"] in res.text
    assert "Set-Cookie" not in res.headers
    res=c.post(f"/year/calculate?lang={lang}&source=telegram",data={"day":"17","month":"5","year":str(year)})
    phase=phase_for(17,5,year)
    assert res.status_code==200 and f"/year/cards/{year}/{phase}.png" in res.text
    assert "Set-Cookie" not in res.headers
    assert res.headers["Cache-Control"]=="no-store"
    assert res.headers["X-Robots-Tag"]=="noindex, nofollow"
    assert "source%3Dtelegram" in res.text
    assert "utm_campaign=num-2027000000000001" in res.text
    assert "day=17" not in res.text and "month=5" not in res.text
    assert "https://t.me/NumerologicsBot?start=year" in res.text
    image=c.get(f"/year/cards/{year}/{phase}.png?lang={lang}&download=1")
    assert image.mimetype=="image/png" and "attachment" in image.headers["Content-Disposition"]
    assert Image.open(BytesIO(image.data)).size==(1080,1920)
    assert image.data==story_card(lang,year,phase)
    assert "Set-Cookie" not in image.headers
    assert c.post(f"/year/numbers?lang={lang}",data={"digits":"11:11"}).status_code==200
    assert "4" in c.post(f"/year/numbers?lang={lang}",data={"digits":"11:11"}).text
    with sqlite3.connect(app.config["DATABASE"]) as db:
        assert db.execute("SELECT COUNT(*) FROM numerology_reading").fetchone()[0]==0
        assert db.execute("SELECT COUNT(*) FROM account").fetchone()[0]==0
        assert db.execute("SELECT COUNT(*) FROM num_marketing_acquisition").fetchone()[0]==0


def test_input_bounds_and_feature_gate(app):
    c=app.test_client()
    y=campaign_year()
    for data in ({"day":"31","month":"2","year":str(y)}, {"day":"1","month":"1","year":"9999"},
                 {"day":["1","2"],"month":"1","year":str(y)}, {"day":"1","month":"1","year":str(y),"name":"private"}):
        assert c.post("/year/calculate",data=data).status_code==400
    assert c.post("/year/numbers",data={"digits":"000"}).status_code==400
    assert c.post("/year/numbers",data={"digits":"X"*10000}).status_code==413
    assert c.get(f"/year/cards/{y}/0.png").status_code==404
    assert c.get("/year/cards/9999/1.png").status_code==404
    assert "/year</loc>" in c.get("/sitemap.xml").text
    assert "/year" in c.get("/").text
    assert c.get("/year").headers["X-Robots-Tag"]=="index, follow"
    with sqlite3.connect(app.config["DATABASE"]) as db:
        db.execute("INSERT INTO num_admin_feature VALUES('cycles',0)")
    assert c.get("/year").status_code==404
    assert c.get(f"/year/cards/{y}/1.png").status_code==404
    assert c.post("/year/calculate",data={"day":"1","month":"1","year":str(y)}).status_code==404
    assert "/year</loc>" not in c.get("/sitemap.xml").text


def test_all_story_cards():
    year=campaign_year()
    for lang in WORDS:
        for phase in range(1,10):
            img=Image.open(BytesIO(story_card(lang,year,phase)))
            assert img.size==(1080,1920) and img.mode=="RGB"
            assert not img.info
