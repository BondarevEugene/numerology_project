"""Isolated browser acceptance, not a production account or a network dependency."""
import os
import re
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from numerology_suite import create_app


def main():
    with tempfile.TemporaryDirectory() as folder:
        captured = []
        def fake_mail(address, subject, body, filename, pdf):
            captured.append((address, body))
            return "accepted"
        app = create_app({
            "TESTING": True, "DATABASE": str(Path(folder) / "style.sqlite"),
            "SECRET_KEY": "test-only-signature-" + "x"*35, "PILOT_CODE": "test-only-invite-long",
            "SESSION_COOKIE_SECURE": False, "NUMEROLOGY_ADMIN_OWNER_ID": "1",
            "EMAIL_DELIVERY_ENABLED": True, "EMAIL_FROM": "numerology@example.test",
            "EMAIL_TRANSPORT": fake_mail,
            "NUMEROLOGY_WFP_ACCOUNT": "fixture_merchant",
            "NUMEROLOGY_WFP_SECRET": "fixture-no-network-secret",
            "NUMEROLOGY_WFP_DOMAIN": "example.test",
            "NUMEROLOGY_WFP_MODE": "sandbox",
            "NUMEROLOGY_WFP_TERMS": "https://example.test/terms",
            "NUMEROLOGY_WFP_SUPPORT": "https://example.test/support",
        })
        server = make_server("127.0.0.1", 0, app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        artifacts = Path("numerology-style-preview")
        artifacts.mkdir(exist_ok=True)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, executable_path=os.getenv("NUM_CHROMIUM") or None)
                for width, height in [(390,844),(1440,900)]:
                    page = browser.new_page(viewport={"width":width, "height":height}, reduced_motion="reduce")
                    for url, slug in [("/", "home"), ("/learn", "learn"), ("/learn/numbers/8", "archetype"),
                                      ("/learn/situations", "situations"), ("/learn/practice", "practice"),
                                      ("/learn/search", "search"), ("/articles", "articles"),
                                      ("/numerology/", "calculation"), ("/login", "login"),
                                      ("/pair","pair"), ("/atlas","atlas"), ("/lila","lila")]:
                        response = page.goto(origin + url, wait_until="networkidle")
                        assert response.status == 200, (width,url,response.status)
                        page.evaluate("document.fonts.ready")
                        footer = page.locator("[data-numerology-signature]")
                        assert footer.count() == 1, (width,url)
                        assert footer.get_by_text("Olga Voloshka").is_visible()
                        assert footer.locator(".ns-number-link").count() == 9
                        assert footer.get_by_role("link",name="Telegram · NumerologicsBot").count()==1
                        assert footer.get_by_role("link",name="Безопасность и данные").count()==1
                        assert footer.get_by_text("Политика конфиденциальности",exact=True).count()==0
                        assert footer.locator(".ns-number-link").evaluate_all(
                            "(links) => links.every(link => link.getBoundingClientRect().width >= 43.9 && link.getBoundingClientRect().height >= 43.9)"
                        ), (width, url, "number grid touch targets")
                        assert footer.locator(".ns-helix-dot").evaluate("(el) => getComputedStyle(el).animationName") == "none"
                        assert footer.get_by_role("link", name="Вернуться к началу страницы").count() == 1
                        # Check outer document layout rather than intentional local scroll boxes.
                        layout = page.evaluate("""() => ({page:document.documentElement.scrollWidth,
                          viewport:document.documentElement.clientWidth,
                          font:getComputedStyle(document.body).fontFamily,
                          fonts:[...document.fonts].filter(f=>f.status==='loaded').map(f=>f.family),
                          bg:getComputedStyle(document.body).backgroundColor,
                          orbit:getComputedStyle(document.querySelector('.ns-orbit')).animationName,
                          logo:getComputedStyle(document.querySelector('.ns-wordmark')).fontFamily,
                          headlines:[...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].map(h=>[h.textContent.trim().slice(0,75),getComputedStyle(h).fontFamily,getComputedStyle(h).fontWeight])})""")
                        assert layout["page"] <= layout["viewport"] + 2, (width,url,layout)
                        assert "Num Interface" in layout["font"], (width,url,layout)
                        assert any("Num Interface" in f for f in layout["fonts"]), (width,url,layout)
                        assert any("Num Editorial" in f for f in layout["fonts"]), (width,url,layout)
                        assert layout["bg"] == "rgb(24, 33, 40)", (width,url,layout)
                        assert layout["orbit"] == "none", (width,url,layout)
                        assert all(font == layout["logo"] and weight == "700"
                                   for _,font,weight in layout["headlines"]), (width,url,layout)
                        if slug in {"home","learn","archetype","search","pair","atlas","lila"}:
                            page.screenshot(path=str(artifacts/f"{slug}-{width}.png"), full_page=False)
                        if slug == "home":
                            footer.screenshot(path=str(artifacts/f"footer-{width}.png"))
                    page.goto(origin + "/register", wait_until="networkidle")
                    page.locator('input[name="login"]').fill(f"test_browser_{width}")
                    page.locator('input[name="password"]').fill("browser-test-only-password")
                    page.locator('input[name="invite"]').fill("test-only-invite-long")
                    page.locator('form[method="post"] button[type="submit"], form[method="post"] button:not([type])').first.click()
                    page.wait_for_url(origin + "/cabinet")
                    for route, slug in (
                        ("/cabinet","cabinet"),("/cabinet/reading","reading"),
                        ("/cabinet/personality-lab","lab"),("/cabinet/profile","profile"),
                        ("/cabinet/reflection","reflection"),("/cabinet/change-route","change-route"),
                        ("/cabinet/focus","focus"),("/cabinet/development-book","development-book"),
                        ("/cabinet/cycles","cycles"),("/cabinet/library","library"),
                        ("/cabinet/email","email"),
                    ):
                        response = page.goto(origin+route, wait_until="networkidle")
                        assert response.status == 200, (width,route,response.status)
                        assert page.url == origin+route, (width,route,page.url)
                        assert page.locator("[data-numerology-signature]").count() == 1
                        assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(24, 33, 40)"
                        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"), (width,route)
                        if width==390 and slug in {"cabinet","reading","lab","reflection","development-book"}:
                            page.screenshot(path=str(artifacts/f"{slug}-{width}.png"))
                    page.goto(origin + "/cabinet/email", wait_until="networkidle")
                    address = f"browser-{width}@example.test"
                    page.locator('input[name="address"]').fill(address)
                    page.locator('input[name="consent"]').check()
                    page.get_by_role("button", name="Получить код ↗").click()
                    page.wait_for_url(origin + "/cabinet/email?result=code")
                    assert captured[-1][0] == address
                    code = re.search(r"\b[0-9]{6}\b", captured[-1][1]).group()
                    page.locator('input[name="code"]').fill(code)
                    page.get_by_role("button", name="Подтвердить адрес").click()
                    page.wait_for_url(origin + "/cabinet/email?result=verified")
                    assert page.get_by_text("Почта подтверждена.", exact=False).is_visible()
                    page.screenshot(path=str(artifacts/f"email-{width}.png"))
                    page.goto(origin + "/cabinet/reading", wait_until="networkidle")
                    page.locator('input[name="birth"]').fill("2000-02-17")
                    page.get_by_role("button", name="Рассчитать →").click()
                    assert page.get_by_role("button", name="Отправить на e-mail ↗").is_visible()
                    page.get_by_role("link", name="Попробовать один шаг →").click()
                    page.wait_for_url(origin + "/cabinet/self-discovery?theme=8#week")
                    assert page.get_by_text("ТЕМА 8", exact=False).is_visible()
                    page.locator('#week input[name="consent"]').first.check()
                    page.get_by_role("button", name="Попробовать один шаг").click()
                    page.wait_for_url("**/cabinet/self-discovery?*#week")
                    assert page.locator(".sd-experiment").count() == 1
                    journal = page.locator("#journal")
                    journal.locator('select[name="mood"]').select_option("calm")
                    journal.locator('select[name="topic"]').select_option("decision")
                    journal.locator('textarea[name="event"]').fill("Тестовое наблюдение.")
                    journal.locator('input[name="consent"]').first.check()
                    journal.get_by_role("button", name="Сохранить день").click()
                    page.wait_for_url("**/cabinet/self-discovery?*#journal")
                    assert journal.locator('textarea[name="event"]').input_value() == "Тестовое наблюдение."
                    assert page.locator("#month meter").count() == 2
                    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"), (width,"discovery")
                    page.locator(".sd-hero").scroll_into_view_if_needed()
                    page.screenshot(path=str(artifacts/f"discovery-{width}.png"))
                    page.locator("#month").scroll_into_view_if_needed()
                    page.screenshot(path=str(artifacts/f"discovery-month-{width}.png"))
                    page.goto(origin + "/learn/practice?number=8", wait_until="networkidle")
                    card = page.locator("#practice-2")
                    card.get_by_role("button", name="＋ Сохранить").click()
                    page.wait_for_url(origin + "/learn/practice?number=8#practice-2")
                    assert card.get_by_text("В библиотеке", exact=False).is_visible()
                    page.goto(origin + "/cabinet/library", wait_until="networkidle")
                    assert page.get_by_role("heading", name="Моя библиотека.").is_visible()
                    page.get_by_role("button", name="Я попробовал").click()
                    page.wait_for_url(origin + "/cabinet/library")
                    assert page.get_by_text("Попробовано", exact=False).is_visible()
                    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
                    page.screenshot(path=str(artifacts/f"shelf-{width}.png"), full_page=False)
                    page.get_by_role("button", name="Вернуть к списку").click()
                    page.wait_for_url(origin + "/cabinet/library")
                    assert page.get_by_role("button",name="Я попробовал").is_visible()
                    if width == 390:
                        page.goto(origin + "/admin/commerce", wait_until="networkidle")
                        assert page.get_by_role("heading", name="Продажи цифровых изданий").is_visible()
                        page.locator('input[name="price"]').fill("199.00")
                        page.locator('select[name="mode"]').select_option("sandbox")
                        page.locator('form:not([action]) input[name="confirm"]').first.check()
                        page.get_by_role("button", name="Сохранить настройки").click()
                        page.wait_for_url(origin + "/admin/commerce?saved=1")
                        assert page.get_by_text("Настройки сохранены.", exact=True).is_visible()
                        assert page.locator(".na-info-grid .na-stat").evaluate_all("(cards) => cards.every(card => card.scrollWidth <= card.clientWidth + 2)")
                        page.screenshot(path=str(artifacts/"commerce-admin-390.png"))
                        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
                        # A stale form gets a styled message rather than a blank browser error.
                        page.locator('input[name="revision"]').evaluate("(node) => node.value = '0'")
                        page.locator('form:not([action]) input[name="confirm"]').first.check()
                        page.get_by_role("button", name="Сохранить настройки").click()
                        assert page.get_by_role("heading", name="Настройки не изменены").is_visible()
                        page.screenshot(path=str(artifacts/"commerce-conflict-390.png"))
                        page.goto(origin + "/cabinet/reading", wait_until="networkidle")
                        page.locator('input[type="date"][name="birth"]').fill("2000-02-17")
                        page.get_by_role("button", name="Рассчитать →").click()
                        assert page.get_by_text("Бесплатный доступ команды", exact=True).is_visible()
                        assert page.get_by_role("button", name="Скачать портрет · 12 страниц PDF").is_visible()
                        # A real client fixture must be separate from the owner.
                        buyer = browser.new_page(viewport={"width":390,"height":844}, reduced_motion="reduce")
                        buyer.goto(origin + "/register", wait_until="networkidle")
                        buyer.locator('input[name="login"]').fill("browser-buyer")
                        buyer.locator('input[name="password"]').fill("browser-test-only-password")
                        buyer.locator('input[name="invite"]').fill("test-only-invite-long")
                        buyer.locator('form[method="post"] button[type="submit"], form[method="post"] button:not([type])').first.click()
                        buyer.wait_for_url(origin+"/cabinet")
                        buyer.goto(origin + "/cabinet/reading", wait_until="networkidle")
                        buyer.locator('input[type="date"][name="birth"]').fill("2000-02-17")
                        buyer.get_by_role("button", name="Рассчитать →").click()
                        buyer.locator('input[name="purchase_consent"]').check()
                        buyer.get_by_role("button", name="Оформить заказ →").click()
                        buyer.wait_for_url("**/cabinet/orders/num_pdf_*")
                        assert buyer.locator('form[action="https://secure.wayforpay.com/pay"]').count() == 1
                        assert buyer.locator('input[name="amount"]').input_value() == "199.00"
                        buyer.screenshot(path=str(artifacts/"commerce-checkout-390.png"))
                        assert buyer.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
                        # Owner grants this email; before verification buyer is still a client.
                        page.goto(origin + "/admin", wait_until="networkidle")
                        assert page.locator("#overview").is_visible()
                        assert not page.locator("#accounts").is_visible()
                        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
                        page.screenshot(path=str(artifacts/"admin-center-390.png"))
                        page.get_by_role("link",name="Роли и доступ").click()
                        page.wait_for_url("**/admin#roles")
                        assert not page.locator("#overview").is_visible()
                        roles = page.locator("#roles")
                        assert roles.get_by_role("heading",name="Роли и бесплатный доступ").is_visible()
                        form = roles.locator('form').first
                        form.locator('input[name="address"]').fill("buyer@example.test")
                        form.locator('input[name="confirm"]').check()
                        form.get_by_role("button",name="Добавить администратора").click()
                        page.wait_for_url("**/admin?access_result=pending#roles")
                        assert roles.get_by_text("Ожидает подтверждения",exact=True).is_visible()
                        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
                        assert roles.locator(".na-info-grid .na-stat").evaluate_all("(cards) => cards.every(card => card.scrollWidth <= card.clientWidth + 2)")
                        roles.screenshot(path=str(artifacts/"commerce-roles-390.png"))
                        assert buyer.goto(origin + "/admin").status == 404
                        buyer.goto(origin + "/cabinet/email", wait_until="networkidle")
                        buyer.locator('input[name="address"]').fill("buyer@example.test")
                        buyer.locator('input[name="consent"]').check()
                        buyer.get_by_role("button", name="Получить код ↗").click()
                        buyer.wait_for_url(origin + "/cabinet/email?result=code")
                        code = re.search(r"\b[0-9]{6}\b", captured[-1][1]).group()
                        buyer.locator('input[name="code"]').fill(code)
                        buyer.get_by_role("button", name="Подтвердить адрес").click()
                        buyer.wait_for_url(origin + "/cabinet/email?result=verified")
                        assert buyer.goto(origin + "/admin").status == 200
                        assert buyer.get_by_text("Закрытый контур · Администратор",exact=False).is_visible()
                        assert buyer.goto(origin + "/admin/commerce").status == 404
                        buyer.goto(origin + "/cabinet/reading")
                        buyer.locator('input[type="date"][name="birth"]').fill("2000-02-17")
                        buyer.get_by_role("button", name="Рассчитать →").click()
                        assert buyer.get_by_text("Бесплатный доступ команды",exact=True).is_visible()
                        buyer.close()
                        page.goto(origin + "/admin/commerce", wait_until="networkidle")
                        page.locator('select[name="mode"]').select_option("pilot")
                        page.locator('form:not([action]) input[name="confirm"]').first.check()
                        page.get_by_role("button", name="Сохранить настройки").click()
                        page.wait_for_url(origin + "/admin/commerce?saved=1")
                    page.close()
                browser.close()
            print("Verified public and private views at 390px and 1440px, Modern background, title font consistency, library, mocked email verification, and reduced motion.")
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
