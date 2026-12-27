"""Editor and public reader use the same saved version with no draft leaks."""
import io
import re
import sqlite3

from PIL import Image
from werkzeug.test import Client
from werkzeug.wrappers import Response

from test_num_admin import csrf, login, setup, submit


def state(client, path):
    page=client.get(path)
    assert page.status_code==200
    return re.search(r'name="revision" value="([^"]+)"',page.text).group(1)


def test_editorial_workflow_and_private_images(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    outsider=login(app,"client-test")
    guest=Client(app,Response)
    assert outsider.get("/admin/editorial").status_code==404
    assert guest.get("/admin/editorial").status_code==404
    png=io.BytesIO()
    Image.new("RGB",(30,20),"#ffffff").save(png,"PNG")
    png.seek(0)
    token=csrf(owner,"/admin/editorial")
    assert owner.post("/admin/editorial/media",data={"csrf":token,"title":"Тест медиа","alt":"Белая схема","image":(png,"demo.png")}).status_code==303
    with sqlite3.connect(path) as conn:
        mid=conn.execute("SELECT id FROM num_editorial_media").fetchone()[0]
    assert guest.get(f"/articles/media/{mid}").status_code==404
    assert outsider.get(f"/admin/editorial/media/{mid}").status_code==404
    assert owner.get(f"/admin/editorial/media/{mid}").mimetype=="image/jpeg"
    fields={"csrf":token,"action":"save","slug":"science-cms","title":"Тест новой CMS","summary":"Анонс",
            "body":"## Раздел\n\nНовый текст <script>alert(1)</script>\n\n[image:"+str(mid)+"]",
            "cover":str(mid),"category":"practice","seo_title":"SEO тест","seo_description":"Описание"}
    assert owner.post("/admin/editorial/new",data=fields).status_code==303
    edit="/admin/editorial/edit/science-cms"
    preview="/admin/editorial/preview/science-cms"
    assert guest.get("/articles/science-cms").status_code==404
    assert outsider.get(preview).status_code==404
    page=owner.get(preview)
    assert page.status_code==200 and "Закрытый предпросмотр" in page.text
    assert "&lt;script&gt;" in page.text and "<script>alert" not in page.text
    assert page.headers["X-Robots-Tag"]=="noindex, nofollow"
    rev=state(owner,edit)
    assert owner.post(edit,data={"csrf":token,"action":"publish","revision":rev}).status_code==303
    live=guest.get("/articles/science-cms")
    assert live.status_code==200 and "SEO тест" in live.text and "Раздел" in live.text
    assert "Тест новой CMS" in guest.get("/articles?category=practice").text
    assert guest.get(f"/articles/media/{mid}").status_code==200
    assert owner.post(edit,data={"csrf":token,"action":"save","revision":rev,**{k:v for k,v in fields.items() if k not in ("action","csrf")}}).status_code==409
    newrev=state(owner,edit)
    assert owner.post(edit,data={**fields,"title":"Только черновик","revision":newrev}).status_code==303
    assert "Только черновик" not in guest.get("/articles/science-cms").text
    assert "Только черновик" in owner.get(preview).text
    assert owner.post(f"/admin/editorial/media/{mid}/remove",data={"csrf":token,"confirm":"1"}).status_code==409
    rev=state(owner,edit)
    assert owner.post(edit,data={"csrf":token,"action":"archive","revision":rev}).status_code==303
    assert guest.get("/articles/science-cms").status_code==404
    assert guest.get(f"/articles/media/{mid}").status_code==404
    with sqlite3.connect(path) as conn:
        v=conn.execute("SELECT id FROM num_editorial_revision WHERE slug='science-cms' AND event='save' ORDER BY id").fetchone()[0]
    rev=state(owner,edit)
    assert owner.post(edit,data={"csrf":token,"action":"restore","version":v,"revision":rev}).status_code==303
    assert "Тест новой CMS" in owner.get(preview).text
    assert guest.get("/articles/science-cms").status_code==404


def test_existing_article_first_edit_retains_original_and_roles(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    editor=login(app,"editor-test")
    assert submit(owner,"/admin/access",{"user_id":"3","action":"role","role":"editor"}).status_code==303
    edit="/admin/editorial/edit/dnevnik-vmesto-prognoza"
    token=csrf(editor,edit)
    rev=state(editor,edit)
    body="Новый текст. "*1200
    assert editor.post(edit,data={"csrf":token,"action":"save","revision":rev,"title":"Новое название","summary":"Новый анонс","body":body}).status_code==303
    guest=Client(app,Response)
    assert "Новое название" not in guest.get("/articles/dnevnik-vmesto-prognoza").text
    with sqlite3.connect(path) as conn:
        baseline=conn.execute("SELECT snapshot FROM num_editorial_revision WHERE slug='dnevnik-vmesto-prognoza' AND event='baseline'").fetchone()[0]
        assert "Дневник вместо прогноза" in baseline
    # Rejected upload does not create media, and category writes are CSRF protected.
    assert editor.post("/admin/editorial/media",data={"csrf":token,"title":"Bad","alt":"Bad","image":(io.BytesIO(b"malicious"),"test.svg")}).status_code==400
    assert editor.post("/admin/editorial/categories",data={"title":"Invalid","slug":"invalid"}).status_code==400
    assert editor.post("/admin/editorial/categories",data={"csrf":token,"title":"Новая категория","slug":"new-category"}).status_code==303


def test_category_and_media_are_separate_from_publication(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    guest=Client(app,Response)
    token=csrf(owner,"/admin/editorial")
    def post_asset(name):
        stream=io.BytesIO()
        Image.new("RGB",(20,20)).save(stream,"PNG")
        stream.seek(0)
        assert owner.post("/admin/editorial/media",data={"csrf":token,"title":name,"alt":name,"image":(stream,"x.png")}).status_code==303
    post_asset("Использовано")
    post_asset("Не используется")
    with sqlite3.connect(path) as conn:
        mid,unused=[row[0] for row in conn.execute("SELECT id FROM num_editorial_media ORDER BY id")]
    assert owner.post(f"/admin/editorial/media/{unused}/remove",data={"csrf":token,"confirm":"1"}).status_code==303
    fields={"csrf":token,"action":"save","slug":"category-check","title":"Материал","summary":"Анонс","body":"Текст","cover":str(mid),"category":"practice"}
    assert owner.post("/admin/editorial/new",data={**fields,"cover":str(unused)}).status_code==400
    assert owner.post("/admin/editorial/new",data=fields).status_code==303
    edit="/admin/editorial/edit/category-check"
    assert owner.post(edit,data={"csrf":token,"action":"publish","revision":state(owner,edit)}).status_code==303
    assert "Практика" in guest.get("/articles/category-check").text
    assert owner.post("/admin/editorial/categories",data={"csrf":token,"slug":"practice","title":"Новая рубрика"}).status_code==303
    assert "Новая рубрика" not in guest.get("/articles/category-check").text
    assert owner.post(edit,data={"csrf":token,"action":"publish","revision":state(owner,edit)}).status_code==303
    assert "Новая рубрика" in guest.get("/articles/category-check").text
    assert submit(owner,"/admin/features",{"key":"public_library","enabled":"0"}).status_code==303
    assert guest.get("/articles/category-check").status_code==404
    assert guest.get(f"/articles/media/{mid}").status_code==404
    assert owner.get("/admin/editorial/preview/category-check").status_code==200


def test_editorial_conflict_preserves_input_without_overwriting(tmp_path):
    app, path = setup(tmp_path, NUMEROLOGY_ADMIN_OWNER_ID="1")
    first = login(app, "owner-test")
    second = login(app, "owner-test")
    token = csrf(first, "/admin/editorial")
    fields = {"csrf":token,"action":"save","slug":"conflict-check",
              "title":"Первый текст","summary":"Анонс","body":"Первый вариант"}
    assert first.post("/admin/editorial/new", data=fields).status_code == 303
    edit = "/admin/editorial/edit/conflict-check"
    rev = state(first, edit)
    other_token = csrf(second, edit)
    assert second.post(edit,data={**fields,"csrf":other_token,"revision":rev,"body":"Актуальный вариант"}).status_code == 303
    payload = "Не сохранено </textarea><script>bad()</script>"
    page = first.post(edit, data={**fields,"body":payload,"revision":rev})
    assert page.status_code == 409
    assert "Черновик не перезаписан" in page.text
    assert "&lt;/textarea&gt;&lt;script&gt;bad()" in page.text and "<script>bad()" not in page.text
    assert 'target="_blank"' in page.text
    assert 'name="revision"' not in page.text
    assert "Актуальный вариант" in first.get(edit).text
    page = first.post("/admin/editorial/new",data={**fields,"body":"Несохранённая копия"})
    assert page.status_code == 409 and "Несохранённая копия" in page.text
    live = first.get(edit).text
    assert "Несохранённая копия" not in live
    assert "editorial-workbench.js" in live and "data-image-insert" in live
    static = first.get("/static/editorial-workbench.js")
    assert static.status_code == 200
