"""Isolated browser acceptance, not a production account or a network dependency."""
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from numerology_suite import create_app


def main():
    with tempfile.TemporaryDirectory() as folder:
        app = create_app({
            "TESTING": True, "DATABASE": str(Path(folder) / "style.sqlite"),
            "SECRET_KEY": "test-only-signature-" + "x"*35, "PILOT_CODE": "test-only-invite-long",
            "SESSION_COOKIE_SECURE": False, "NUMEROLOGY_ADMIN_OWNER_ID": "1",
        })
        server = make_server("127.0.0.1", 0, app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        artifacts = Path("numerology-style-preview")
        artifacts.mkdir(exist_ok=True)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                for width, height in [(390,844),(1440,900)]:
                    page = browser.new_page(viewport={"width":width, "height":height}, reduced_motion="reduce")
                    for url, slug in [("/", "home"), ("/learn", "learn"), ("/learn/numbers/8", "archetype"),
                                      ("/learn/situations", "situations"), ("/articles", "articles"),
                                      ("/numerology/", "calculation"), ("/login", "login")]:
                        response = page.goto(origin + url, wait_until="networkidle")
                        assert response.status == 200, (width,url,response.status)
                        page.evaluate("document.fonts.ready")
                        footer = page.locator("[data-numerology-signature]")
                        assert footer.count() == 1, (width,url)
                        assert footer.get_by_text("Olga Voloshka").is_visible()
                        # Check outer document layout rather than intentional local scroll boxes.
                        layout = page.evaluate("""() => ({page:document.documentElement.scrollWidth,
                          viewport:document.documentElement.clientWidth,
                          font:getComputedStyle(document.body).fontFamily,
                          fonts:[...document.fonts].filter(f=>f.status==='loaded').map(f=>f.family),
                          orbit:getComputedStyle(document.querySelector('.ns-orbit')).animationName})""")
                        assert layout["page"] <= layout["viewport"] + 2, (width,url,layout)
                        assert "Num Interface" in layout["font"], (width,url,layout)
                        assert any("Num Interface" in f for f in layout["fonts"]), (width,url,layout)
                        assert any("Num Editorial" in f for f in layout["fonts"]), (width,url,layout)
                        assert layout["orbit"] == "none", (width,url,layout)
                        if slug in {"home","learn","archetype"}:
                            page.screenshot(path=str(artifacts/f"{slug}-{width}.png"), full_page=False)
                        if slug == "home":
                            footer.screenshot(path=str(artifacts/f"footer-{width}.png"))
                    page.close()
                browser.close()
            print("Verified seven public views at 390px and 1440px, local fonts and reduced motion.")
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
