import unittest
from html.parser import HTMLParser

from genos_workspace import cabinet
from genos_workspace.i18n import _LOCALE, _PATH


class CabinetMarkup(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.markup = markup
        self.elements = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))

    def by_class(self, name):
        return next((attrs for _, attrs in self.elements if name in attrs.get("class", "").split()), {})


def render(path, lang="ru"):
    path_token, locale_token = _PATH.set(path), _LOCALE.set(lang)
    try:
        return CabinetMarkup(cabinet.render(
            "<h1>GEN–OS</h1>", signed_in=True,
            current_account='<a class="account-nav" href="/account">Account</a>',
        ))
    finally:
        _LOCALE.reset(locale_token)
        _PATH.reset(path_token)


class CabinetNavigationTest(unittest.TestCase):
    def test_mobile_enhancement_has_accessible_progressive_fallback(self):
        markup = render("/account")
        launcher = markup.by_class("cab-drawer-launch")
        self.assertIn("hidden", launcher)  # Don't advertise an inoperable button without JS.
        self.assertEqual("false", launcher["aria-expanded"])
        self.assertEqual("dialog", launcher["aria-haspopup"])
        self.assertIn("open", markup.by_class("cab-navigation"))
        self.assertEqual(markup.by_class("cab-drawer")["id"], launcher["aria-controls"])
        anchors = [attrs["href"] for tag, attrs in markup.elements if tag == "a" and "href" in attrs]
        self.assertTrue(all(path in anchors for path, _, _ in cabinet.SECTIONS))
        self.assertIn("/assets/genos-cabinet-nav.js", cabinet.ASSETS)

    def test_account_action_is_distinct_from_overview_link(self):
        for path in ("/account", "/growth"):
            with self.subTest(path=path):
                self.assertEqual("/account#account-settings", render(path).by_class("account-nav")["href"])

    def test_only_one_active_section_and_nested_pages_are_marked(self):
        for path, link, marker in (
            ("/account", "/account", "page"), ("/progress", "/progress", "page"),
            ("/start/week", "/start/week", "page"), ("/history", "/progress", "location"),
            ("/learning/find", "/learning", "location"),
        ):
            with self.subTest(path=path):
                current = [attrs for tag, attrs in render(path).elements
                           if tag == "a" and attrs.get("aria-current") in ("page", "location")]
                self.assertEqual([(link, marker)], [(a["href"], a["aria-current"]) for a in current])

    def test_signature_in_shared_panel_and_existing_contact_form(self):
        for lang, author in (
            ("ru", "Евгений Бондарев"), ("uk", "Євгеній Бондарєв"), ("en", "Yevhenii Bondariev"),
        ):
            with self.subTest(lang=lang):
                markup = render("/account", lang).markup
                aside = markup[markup.index('<aside class="cab-sidebar">'):markup.index('</aside>')]
                self.assertEqual(1, markup.count('class="cab-side-foot"'))
                self.assertIn(author, aside)
                self.assertIn('href="https://omnifactory.up.railway.app/studio#contact"', aside)
                self.assertLess(aside.index('id="cab-section-links"'), aside.index('class="cab-side-foot"'))

    def test_close_label_in_three_locales(self):
        for lang, label in (("ru", "Закрыть меню"), ("uk", "Закрити меню"), ("en", "Close menu")):
            with self.subTest(lang=lang):
                self.assertEqual(label, render("/account", lang).by_class("cab-drawer-close")["aria-label"])
