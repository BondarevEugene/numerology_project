"""Editorial route tests with synthetic accounts and immutable source fixtures."""
import hashlib
import json
import re
import sqlite3

from numerology_bot.portrait_patterns import seed_patterns
from portrait_catalog_admin import _get, fields_for
from test_num_admin import login, setup, submit


def hidden(page, key):
    return re.search(r'name="' + key + r'" value="([^"]*)"',page).group(1)


def form(client, path, action):
    response = client.get(path)
    assert response.status_code == 200
    return {key:hidden(response.text,key) for key in ("csrf","revision","source_hash")} | {"action":action}


def test_catalog_review_and_export(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    editor=login(app,"editor-test")
    client=login(app,"client-test")
    url="/admin/portrait-catalog?group=days&key=17"
    assert client.get(url).status_code==403
    assert submit(owner,"/admin/access",{"user_id":"3","action":"role","role":"editor"}).status_code==303
    data=form(editor,url,"save")
    original=seed_patterns()["days"]["17"]
    fields=fields_for("days",original)
    data.update({f.name:_get(original,f.path) for f in fields})
    data["field_body"]="Синтетическая редакционная заметка. Дата не определяет характер."
    assert editor.post(url,data=data|{"field_number":"9"}).status_code==400
    assert editor.post(url,data=data|{"field_body":"x"*621}).status_code==400
    assert editor.post(url,data=data).status_code==303
    assert editor.post(url,data=data).status_code==409
    assert data["field_body"] not in original.values()
    assert data["field_body"] in editor.get(url).text
    review=form(editor,url,"review")|{"confirm":"1"}
    assert editor.post(url,data=review).status_code==403
    export="/admin/portrait-catalog/export"
    assert editor.post(export,data={"csrf":review["csrf"],"confirm":"1"}).status_code==403
    review=form(owner,url,"review")|{"confirm":"1"}
    assert owner.post(export,data={"csrf":review["csrf"],"confirm":"1"}).status_code==400
    assert owner.post(url,data=review).status_code==303
    response=owner.post(export,data={"csrf":review["csrf"],"confirm":"1"})
    assert response.status_code==200
    bundle=response.json
    assert bundle["locale"]=="ru" and len(bundle["records"])==1
    record=bundle["records"][0]
    assert record["content"]["number"]==8 and record["content"]["body"]==data["field_body"]
    assert record["kind"]=="days" and record["item_key"]=="17"
    assert "owner-test" not in response.text and "editor-test" not in response.text
    digest=bundle.pop("sha256")
    assert digest==hashlib.sha256(json.dumps(bundle,sort_keys=True,ensure_ascii=False,
                                             separators=(",",":")).encode()).hexdigest()
    assert response.headers["Cache-Control"]=="no-store"
    assert "attachment" in response.headers["Content-Disposition"]
    # A later edit invalidates review without touching the approved public source.
    data |= form(editor,url,"save")
    data["field_body"]="Вторая синтетическая редакция."
    assert editor.post(url,data=data).status_code==303
    assert owner.post(export,data={"csrf":review["csrf"],"confirm":"1"}).status_code==400
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT revision,reviewed_revision FROM portrait_catalog_draft").fetchone()==(2,None)
    assert seed_patterns()["days"]["17"]==original


def test_catalog_all_groups_and_locked_fields(tmp_path):
    app,_=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    for group,key in (("knowledge","8"),("social","8"),("days","8"),("lines","r1"),("roles","8"),("pairs","8-9")):
        response=owner.get(f"/admin/portrait-catalog?group={group}&key={key}")
        assert response.status_code==200 and "Сохранить черновик" in response.text
    social=owner.get("/admin/portrait-catalog?group=social&key=8")
    for forbidden in ('name="field_population', 'name="field_bios_0_fact"', 'name="field_bios_0_url"', 'name="field_number"'):
        assert forbidden not in social.text
    assert 'name="field_bios_0_analogy"' in social.text
    assert owner.get("/admin/portrait-catalog?group=pairs&key=9-1").status_code==404
