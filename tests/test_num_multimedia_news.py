"""Synthetic full editorial publication lifecycle; real codecs, no live services."""
import io
import sqlite3
import subprocess

from PIL import Image
from pypdf import PdfWriter
from werkzeug.test import Client
from werkzeug.wrappers import Response

from test_num_admin import csrf, login, setup
from test_num_editorial_cms import state


def image(color):
    stream=io.BytesIO()
    Image.new("RGB",(64,48),color).save(stream,"PNG")
    return stream.getvalue()


def pdf(*, active=False):
    writer=PdfWriter()
    writer.add_blank_page(width=72,height=72)
    if active:
        writer.add_js("app.alert('synthetic')")
    stream=io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


def test_multimedia_news_publication_channels(tmp_path):
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    outsider=login(app,"client-test")
    guest=Client(app,Response)
    token=csrf(owner,"/admin/editorial")
    video=tmp_path/"sample.mp4"
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=blue:s=64x64:d=1",
                    "-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)

    def upload(kind,payload,filename,expected=303):
        data={"csrf":token,"title":"Media <safe>","alt":"Caption <literal>",
              "kind":kind,"image":(io.BytesIO(payload),filename)}
        result=owner.post("/admin/editorial/media",data=data)
        assert result.status_code==expected, result.text
        if expected==303:
            with sqlite3.connect(path) as conn:
                return conn.execute("SELECT MAX(id) FROM num_editorial_media").fetchone()[0]

    first=upload("image",image("gold"),"one.png")
    second=upload("image",image("navy"),"two.png")
    clip=upload("video",video.read_bytes(),"small.mp4")
    document=upload("pdf",pdf(),"sheet.pdf")
    note=upload("text",b"Safe plain text\n"*10000,"note.txt")
    upload("video",b"<html>bad</html>","attack.mp4",400)
    upload("pdf",pdf(active=True),"active.pdf",400)
    upload("text",b"bad\x00control","bad.txt",400)
    upload("text",b"x"*256001,"big.txt",413)
    upload("image",b"<svg onload=alert(1)>","attack.png",400)
    assert owner.post("/admin/editorial/media",data={"title":"No CSRF","kind":"text",
                      "image":(io.BytesIO(b"test"),"test.txt")}).status_code==400
    assert outsider.post("/admin/editorial/media",data={"csrf":csrf(outsider,"/cabinet"),"title":"Outsider","kind":"text",
                      "image":(io.BytesIO(b"test"),"test.txt")}).status_code==404
    ids=(first,second,clip,document,note)
    for mid in ids:
        assert guest.get(f"/articles/media/{mid}").status_code==404
        assert outsider.get(f"/admin/editorial/media/{mid}").status_code==404

    edit="/admin/editorial/edit/synthetic-multimedia"
    preview="/admin/editorial/preview/synthetic-multimedia"
    fields={"csrf":token,"action":"save","slug":"synthetic-multimedia",
            "title":"Новина: фото та відео","summary":"Опис","category":"news","locale":"uk",
            "cover":str(first),"body":f"## Заголовок\n\nТекст <script>literal</script>\n\n[album:{first},{second}]\n[video:{clip}]\n[attachment:{document}]\n[attachment:{note}]"}
    assert owner.post("/admin/editorial/new",data=fields).status_code==303
    with sqlite3.connect(path) as conn:
        aid=conn.execute("SELECT id FROM num_admin_article WHERE slug=?",(fields["slug"],)).fetchone()[0]
    api=f"/api/news/v1/{aid}"
    assert guest.get(api).status_code==404
    assert guest.get(f"{api}/media/{clip}").status_code==404
    assert outsider.get(preview).status_code==404
    page=owner.get(preview)
    assert page.status_code==200 and "<video" in page.text
    assert "media-src 'self'" in page.headers["Content-Security-Policy"]
    assert "Caption &lt;literal&gt;" in page.text and "<script>literal</script>" not in page.text
    assert owner.post(edit,data={**fields,"revision":state(owner,edit),"body":f"[video:{first}]"}).status_code==400
    assert owner.post(edit,data={**fields,"revision":state(owner,edit),"cover":str(document)}).status_code==400

    def apply(action,**extra):
        return owner.post(edit,data={"csrf":token,"action":action,"revision":state(owner,edit),**extra})
    assert apply("publish").status_code==303
    assert guest.get("/articles/synthetic-multimedia").status_code==200
    assert guest.get(api).status_code==404
    assert guest.get("/api/news/v1?lang=uk").json["items"]==[]
    assert apply("publish-bot").status_code==400
    assert apply("publish-bot",confirm_bot="1").status_code==303
    assert guest.get("/api/news/v1?lang=ru").json["items"]==[]
    listed=guest.get("/api/news/v1?lang=uk").json["items"]
    assert [item["id"] for item in listed]==[aid]
    item=guest.get(api).json["item"]
    assert item["website"] and item["albums"]==[[first,second]]
    assert [media["id"] for media in item["media"]]==list(ids)
    assert "<script>literal</script>" in item["text"]
    assert guest.get(f"{api}/media/{clip}",headers={"Range":"bytes=0-99"}).status_code==206
    doc=guest.get(f"{api}/media/{document}")
    assert doc.mimetype=="application/pdf" and "attachment" in doc.headers["Content-Disposition"]
    assert guest.get(f"{api}/media/{note}").data==b"Safe plain text\n"*10000
    assert guest.get(f"{api}/media/999999").status_code==404
    assert apply("unpublish").status_code==303
    assert not guest.get(api).json["item"]["website"]
    assert guest.get(f"/articles/media/{clip}").status_code==404
    assert guest.get(f"{api}/media/{clip}").status_code==200
    assert owner.post(edit,data={**fields,"revision":state(owner,edit),"title":"Непублічний черновик"}).status_code==303
    assert guest.get(api).json["item"]["title"]==fields["title"]
    assert apply("unpublish-bot",confirm_bot="1").status_code==303
    assert guest.get(api).status_code==404
    assert guest.get(f"{api}/media/{clip}").status_code==404
    assert apply("publish").status_code==303
    assert apply("publish-bot",confirm_bot="1").status_code==303
    assert apply("archive").status_code==303
    assert guest.get(api).status_code==404
    assert guest.get("/articles/synthetic-multimedia").status_code==404
