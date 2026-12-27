"""Theme selection over the authenticated, consented PDF entry point."""
import re
from io import BytesIO

from app import create_app
from pypdf import PdfReader
from werkzeug.datastructures import MultiDict


def test_three_book_themes_and_validation(tmp_path):
    app=create_app({"TESTING":True,"SECRET_KEY":"secret-test-book-"+"x"*32,"PILOT_CODE":"test-book-invite-only",
                    "DATABASE":str(tmp_path/"book.sqlite"),"SUITE_ENABLED":True,"SESSION_COOKIE_SECURE":False})
    c=app.test_client()
    url="/cabinet/development-book"
    assert c.get(url).status_code==302
    def token(path):
        return re.search(rb'name="csrf" value="([^"]+)"',c.get(path).data).group(1).decode()
    assert c.post("/register",data={"csrf":token("/register"),"login":"book-owner",
                  "password":"book-owner-long-test-password","invite":"test-book-invite-only"}).status_code==303
    html=c.get(url).data
    for key in ("folio","atlas","modern"):
        assert f'value="{key}"'.encode() in html
    documents={}
    for key,label in (("folio","LIBER VITAE"),("atlas","ATLAS OBSERVATIONIS"),("modern","PERSONAL EDITION")):
        response=c.post(url,data={"csrf":token(url),"consent":"1","days":"30","section":"checkins","theme":key})
        assert response.status_code==200 and response.mimetype=="application/pdf"
        assert response.headers["Cache-Control"]=="no-store"
        pdf=PdfReader(BytesIO(response.data))
        assert label in pdf.pages[0].extract_text()
        documents[key]=response.data
    assert len(set(documents.values()))==3
    assert b'value="modern" selected' in html
    default=c.post(url,data={"csrf":token(url),"consent":"1","days":"30","section":"checkins"})
    assert default.status_code==200
    assert "PERSONAL EDITION" in PdfReader(BytesIO(default.data)).pages[0].extract_text()

    assert c.post(url,data={"csrf":token(url),"consent":"1","days":"30","section":"checkins","theme":"other"}).status_code==400
    assert c.post(url,data=MultiDict([("csrf",token(url)),("consent","1"),("days","30"),("section","checkins"),
                                   ("theme","folio"),("theme","atlas")])).status_code==400
