from datetime import date,timedelta
import pytest
from numerology_bot.daily_advice import (
    DOMAINS,UNIVERSAL,format_preview,load_draft,pool,preview_daily,
)

def test_complete_catalog_and_independent_health():
    cards=load_draft()
    assert len(cards)==132
    assert len({c.id for c in cards})==132
    for number in range(1,10):
        result=pool(number)
        assert len(result)==36
        assert set(c.domain for c in result)==set(DOMAINS)
    shared={c.id for c in pool(1,topics=UNIVERSAL)}
    assert len(shared)==24
    assert all({c.id for c in pool(n,topics=UNIVERSAL)}==shared for n in range(1,10))
    assert all(pool(n,topics=UNIVERSAL)==pool(1,topics=UNIVERSAL) for n in range(1,10))
    assert all(c.number==0 and c.source.startswith("https://") for c in cards if c.domain in UNIVERSAL)

def test_daily_rotation_reproducible_no_repeats_and_opt_in_topic_filter():
    start=date(2026,12,28)
    for number in range(1,10):
        sequence=[preview_daily(number,start+timedelta(days=i)) for i in range(36)]
        assert len({c.id for c in sequence})==36
        assert sequence[0]==preview_daily(number,start+timedelta(days=36))
        assert sequence[-1]!=preview_daily(number,start+timedelta(days=36))
        card=preview_daily(number,start,topics=("work",))
        assert card.domain=="work" and card.number==number
        assert "не прогноз" in format_preview(card)
    with pytest.raises(ValueError):preview_daily(1,start,locale="uk")
    with pytest.raises(ValueError):preview_daily(0,start)
    with pytest.raises(ValueError):preview_daily(1,start,topics=[])

def test_preview_is_private_readonly_and_has_sources(tmp_path):
    from test_num_admin import csrf,login,setup
    app,_=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    client=login(app,"client-test")
    route="/admin/advice-preview?number=8&day=2026-12-28"
    assert client.get(route).status_code==404
    response=owner.get(route)
    assert response.status_code==200
    assert "Практический компас" in response.text
    assert "132 карточек" in response.text and "36 неповторяющихся" in response.text
    assert "https://www.who.int/news-room/fact-sheets/detail/healthy-diet" in response.text
    assert response.headers["X-Robots-Tag"]=="noindex, nofollow"
    assert owner.get("/admin/advice-preview?number=10").status_code==400
    assert owner.post("/admin/advice-preview",data={"csrf":csrf(owner)}).status_code==405
