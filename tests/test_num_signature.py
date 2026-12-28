"""Verify a single consistent footer, locally hosted fonts and intact access."""
from pathlib import Path

from test_num_release_editorial import signup
from werkzeug.test import Client
from werkzeug.wrappers import Response

from numerology_suite import create_app

SIGNATURE = "data-numerology-signature"


def test_brand_across_public_and_private_pages(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "brand.sqlite"),
                      "SECRET_KEY": "test-only-" + "s" * 40, "PILOT_CODE": "test-only-invite-long",
                      "SESSION_COOKIE_SECURE": False, "NUMEROLOGY_ADMIN_OWNER_ID": "1"})
    client = Client(app, Response)
    public = ["/", "/learn", "/learn/numbers/8", "/learn/matrix", "/learn/situations",
              "/learn/practice", "/learn/evidence", "/articles", "/atlas", "/numerology/", "/login", "/register"]
    for route in public:
        response = client.get(route)
        assert response.status_code == 200, route
        assert response.text.count(SIGNATURE) == 1, route
        assert "Yevhenii Bondariev" in response.text and "Olga Voloshka" in response.text, route
        assert "https://omnifactory.up.railway.app/" in response.text, route
        assert "numerology-signature.css" in response.text, route
        assert response.text.count('class="ns-number-link"') == 9, route
        assert "Число открывает вопрос." in response.text, route
        assert 'class="ns-backtop"' in response.text, route
    for route in ["/static/brand-fonts/editorial-regular.woff", "/static/brand-fonts/interface-regular.woff"]:
        assert client.get(route).data[:4] == b"wOFF"
    assert "font-src 'self'" in client.get("/").headers["Content-Security-Policy"]
    assert client.get("/cabinet").status_code == 302
    assert client.get("/admin").status_code == 404
    signup(client, "brand_reader")
    for route in ["/cabinet", "/cabinet/reading", "/cabinet/focus", "/cabinet/personality-lab",
                  "/cabinet/reflection", "/cabinet/situations", "/cabinet/profile", "/cabinet/cycles",
                  "/cabinet/development-book", "/cabinet/change-route", "/lila", "/pair", "/cabinet/security", "/admin/knowledge"]:
        response = client.get(route)
        assert response.status_code == 200, route
        assert response.text.count(SIGNATURE) == 1, route
    admin = client.get("/admin")
    assert admin.status_code == 200 and "nc-sidebar" in admin.text and "ADMIN CENTER" in admin.text
    assert "Yevhenii Bondariev" in admin.text and "Olga Voloshka" in admin.text
    assert SIGNATURE not in admin.text  # operational console has compact credits, not public marketing footer
    root = Path(__file__).resolve().parents[1]
    assert (root/"development_portal/templates/numerology_signature.html").read_bytes() == (
        root/"numerology_project/templates/numerology_signature.html").read_bytes()


def test_shared_personality_actions_have_visible_unscoped_fallback():
    root = Path(__file__).resolve().parents[1] / "development_portal"
    css = (root / "static/personality-map.css").read_text()
    # The diary and its sibling pages use pm-action without a .pm ancestor.
    diary = (root / "templates/self_discovery.html").read_text()
    assert 'class="pm-action" name="action" value="journal_save"' in diary
    assert "background:var(--pm-accent,var(--num-teal,#a5d8c8))" in css
    assert "color:var(--pm-ink,var(--num-ink,#e8efec))" in css
    assert ".pm-action:focus-visible,.pm-secondary:focus-visible" in css
    # Entrance animations must never dim text of active controls.
    portrait_css = (root / "static/numerology-portrait.css").read_text()
    atlas_css = (root / "static/numerology-atlas.css").read_text()
    assert "@keyframes np-appear{from{transform:" in portrait_css
    assert "@keyframes na-rise{from{transform:" in atlas_css
