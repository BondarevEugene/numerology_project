"""Shared cabinet chrome and same-origin browser assets."""
from pathlib import Path

from .i18n import current_locale, current_path, relative_switch_links, tr

ROOT = Path(__file__).parent
STYLE = (ROOT / "cabinet.css").read_text(encoding="utf-8")
ASSETS = {"/assets/genos-board.js": (ROOT / "vector_board.js").read_bytes()}

SECTIONS = (
    ("/account", "Обзор", "home"),
    ("/growth", "Карта развития", "graph"),
    ("/", "Профессии и навыки", "compass"),
    ("/practice", "Практика", "layers"),
    ("/history", "Мой прогресс", "pulse"),
    ("/route", "Личный маршрут", "route"),
    ("/transfer", "Смежные профессии", "branch"),
)

ICONS = {
    "home": "M3 10l9-7 9 7v10H3Z M9 20v-7h6v7",
    "graph": "M5 12h5m4-2 4-5m-4 9 4 5M5 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6m7 0a3 3 0 1 0 0 6 3 3 0 1 0 0-6m7-6a2 2 0 1 0 0 4 2 2 0 1 0 0-4m0 14a2 2 0 1 0 0 4 2 2 0 1 0 0-4",
    "compass": "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18m4 5-2 6-6 2 2-6Z",
    "layers": "m3 8 9-5 9 5-9 5Z M3 12l9 5 9-5M3 16l9 5 9-5",
    "pulse": "M3 18V6m0 12h18M6 14l4-4 4 2 6-6",
    "route": "M5 7h10a4 4 0 0 1 0 8h-3a3 3 0 0 0 0 6h7m-3-3 3 3-3 2M5 4a3 3 0 1 0 0 6 3 3 0 1 0 0-6",
    "branch": "M5 19V7m0 6h7m0 0 5-6m-5 6 5 6M5 7V4m12 3h3m-3 12h3",
    "menu": "M4 6h16M4 12h16M4 18h16",
}


def icon(name):
    return ('<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor"'
            f' stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="{ICONS[name]}"/></svg>')


MARK = ('<svg class="cab-mark" viewBox="0 0 40 40" fill="none" aria-hidden="true">'
        '<path d="m20 3 16 9v16l-16 9-16-9V12Z M4 28l16-9 16 9M20 19V3m0 16v18" stroke="currentColor"/>'
        '<circle cx="20" cy="19" r="3" fill="currentColor"/></svg>')


def link(path, label, glyph, selected):
    active = ' aria-current="page"' if path == selected else ""
    return f'<a href="{path}"{active}>{icon(glyph)}<span>{tr(label)}</span></a>'


def render(content, *, signed_in, current_account):
    selected = current_path()
    title = next((label for path, label, _ in SECTIONS if path == selected), "Рабочее пространство")
    nav = "".join(link(path, label, glyph, selected) for path, label, glyph in SECTIONS)
    brand = "/account" if signed_in else "/"
    return (
        f'<a class="cab-skip" href="#cab-main">{tr("К рабочей области")}</a>'
        '<div class="cab-shell"><header class="cab-top">'
        f'<a class="cab-brand" href="{brand}">{MARK}<span>GEN–OS<small>{tr("Рабочее пространство")}</small></span></a>'
        f'<div class="cab-crumb"><span>GEN–OS</span><i aria-hidden="true">/</i><strong>{tr(title)}</strong></div>'
        '<div class="cab-actions"><details class="cab-locale">'
        f'<summary aria-label="{tr("Язык интерфейса")}">{current_locale().upper()}</summary>'
        f'<nav class="language-nav" aria-label="{tr("Язык интерфейса")}">{relative_switch_links()}</nav></details>'
        f'{current_account}</div></header>'
        '<div class="cab-body"><aside class="cab-sidebar">'
        f'<details class="cab-navigation"><summary>{icon("menu")}{tr("Разделы кабинета")}</summary>'
        f'<nav class="cab-nav" aria-label="{tr("Разделы кабинета")}">'
        f'<p>{tr("РАЗВИТИЕ")}</p>{nav}</nav></details></aside>'
        f'<main id="cab-main" class="cab-main">{content}</main></div>'
        '<footer class="cab-footer"><div class="cab-foot-identity">'
        f'{MARK}<div><strong>GEN–OS</strong><p>{tr("Операционная система развития")}</p>'
        f'<small>{tr("Маршрут растёт вместе с тобой.")}</small></div></div>'
        f'<section><h2>{tr("Твой маршрут")}</h2><a href="/growth">{tr("Карта развития")}</a>'
        f'<a href="/history">{tr("Мой прогресс")}</a></section>'
        f'<section><h2>{tr("Справочники навыков")}</h2><a href="/esco">ESCO</a><a href="/digital">DigComp</a></section>'
        '<svg class="cab-foot-art" viewBox="0 0 360 132" aria-hidden="true" fill="none">'
        '<path d="M2 129 110 75l75 27L292 37l68 10M39 132l71-57 59-43 75 18 48-13 35-34M110 75l134-25 41 61 75-64'
        'M185 102l59-52m-75-18 16 70m107-65-7 74" stroke="currentColor"/>'
        '<g fill="currentColor"><circle cx="110" cy="75" r="4"/><circle cx="185" cy="102" r="3"/>'
        '<circle cx="244" cy="50" r="5"/><circle cx="292" cy="37" r="3"/><circle cx="327" cy="3" r="3"/></g></svg>'
        '<div class="cab-foot-line"><span>GEN–OS / GENESIS</span>'
        f'<span>{tr("Закрытый пилот")}</span></div></footer></div><script src="/assets/genos-board.js" defer></script>'
    )
