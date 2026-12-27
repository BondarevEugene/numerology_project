import json
from datetime import date

from advice_open_sources import SourcePreview,ONET_URL,ESCO_URL,WIKI_URL,FDC_URL,parse_onet
from test_num_admin import csrf,login,setup

CSV=("O*NET-SOC Code,Title,Task ID,Task,Task Type,Incumbents Responding,Date,Domain Source\n"
     "13-1082.00,Project Management Specialists,1,Organize project schedules and track milestones,Core,10,2026,Analyst\n"
     "13-1082.00,Project Management Specialists,2,Plan guidance for military missiles and weapons,Core,10,2026,Analyst\n"
     "13-1082.00,Project Management Specialists,1,Organize project schedules and track milestones,Core,10,2026,Analyst\n").encode()

def test_onet_source_filter():
    total,groups=parse_onet(CSV)
    assert total==3 and len(groups[1])==1 and len(groups[8])==1
    assert groups[1][0].license=="CC BY 4.0"
    assert all("missile" not in x.original for group in groups.values() for x in group)

def test_actual_adapter_shape_cache_and_fallback(tmp_path):
    calls=[]
    def fake(url,**kw):
        calls.append(url.split("?")[0])
        if url.startswith(ONET_URL):
            return CSV
        if url.startswith(ESCO_URL):
            return json.dumps({"_embedded":{"results":[{"uri":"http://data.europa.eu/esco/skill/33eb0db2-9896-44e8-91a8-c24b5a6533f2","title":"управління проєктами"}]}}).encode()
        if url.startswith(WIKI_URL):
            return json.dumps({"results":{"bindings":[{"item":{"value":"http://www.wikidata.org/entity/Q123"},"enLabel":{"value":"gardening"},"ruLabel":{"value":"садоводство"}}]}}).encode()
        if url.startswith(FDC_URL):
            raise AssertionError("Do not call FDC without a key")
        raise AssertionError(url)
    source=SourcePreview(loader=fake,clock=lambda:100)
    app,_=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1",ADVICE_SOURCE_PREVIEW=source)
    # Test pure adapters first. No network, no persisted corpus.
    source.refresh(8)
    source.refresh(8)
    info=source.overview(8,date(2026,12,28))
    assert info["onet_rows"]==3 and info["work_candidates"]==1 and info["hobby_candidates"]==1 and info["esco_count"]==1
    assert len(calls)==3
    assert info["food_count"]==0
    # Actual preview route, initially no auto network on GET.
    owner=login(app,"owner-test")
    other=login(app,"client-test")
    assert other.get("/admin/advice-sources").status_code==404
    assert owner.get("/admin/advice-sources").status_code==200
    assert owner.post("/admin/advice-sources",data={"action":"refresh"}).status_code==400
    response=owner.post("/admin/advice-sources?number=8",data={"action":"refresh","csrf":csrf(owner)})
    assert response.status_code==303
    page=owner.get(response.headers["Location"])
    assert page.status_code==200
    assert "Organize project schedules" in page.text
    assert len(calls)==3
