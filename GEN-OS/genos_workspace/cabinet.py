"""Shared cabinet chrome and same-origin browser assets."""
from pathlib import Path

from . import section_guide
from .i18n import current_locale, current_path, relative_switch_links, tr

ROOT = Path(__file__).parent
STYLE = (ROOT / "cabinet.css").read_text(encoding="utf-8")
ENTRY_STYLE = (ROOT / "entry.css").read_text(encoding="utf-8")
ASSETS = {
    "/assets/genos-cabinet-nav.js": (ROOT / "cabinet_nav.js").read_bytes(),
    "/assets/genos-board.js": (ROOT / "vector_board.js").read_bytes(),
    "/assets/genos-week.js": (ROOT / "week_zone.js").read_bytes(),
}

SECTIONS = (
    ("/account", "Обзор", "home"),
    ("/start", "Начать развитие", "compass"),
    ("/start/baseline", "Личные замеры", "pulse"),
    ("/start/week", "Неделя практики", "route"),
    ("/start/body", "Тело: движение", "pulse"),
    ("/opportunities", "Дерево возможностей", "branch"),
    ("/growth", "План развития", "graph"),
    ("/competency-map", "Карта компетенций", "graph"),
    ("/", "Профессии и навыки", "compass"),
    ("/practice", "Практика", "layers"),
    ("/learning", "Библиотека развития", "book"),
    ("/progress", "Мой прогресс", "pulse"),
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
    "book": "M12 6v15m0-15a9 9 0 0 0-9-2v15a9 9 0 0 1 9 2 9 9 0 0 1 9-2V4a9 9 0 0 0-9 2Z",
    "menu": "M4 6h16M4 12h16M4 18h16",
    "close": "m6 6 12 12M18 6 6 18",
}


def icon(name):
    return ('<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor"'
            f' stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="{ICONS[name]}"/></svg>')


MARK = ('<svg class="cab-mark" viewBox="0 0 40 40" fill="none" aria-hidden="true">'
        '<path d="m20 3 16 9v16l-16 9-16-9V12Z M4 28l16-9 16 9M20 19V3m0 16v18" stroke="currentColor"/>'
        '<circle cx="20" cy="19" r="3" fill="currentColor"/></svg>')


ENTRY_ORBIT = (
    '<svg viewBox="0 0 440 420" fill="none" aria-hidden="true" focusable="false">'
    '<circle cx="220" cy="210" r="153" class="entry-orbit-faint"/>'
    '<circle cx="220" cy="210" r="120" class="entry-orbit-faint"/>'
    '<path d="M34 210h372m-186-184v368M94 84l252 252M94 336 346 84" class="entry-orbit-grid"/>'
    '<ellipse cx="220" cy="210" rx="173" ry="56" transform="rotate(-34 220 210)" class="entry-orbit-gold"/>'
    '<ellipse cx="220" cy="210" rx="169" ry="68" transform="rotate(38 220 210)" class="entry-orbit-green"/>'
    '<ellipse cx="220" cy="210" rx="83" ry="157" transform="rotate(18 220 210)" class="entry-orbit-green"/>'
    '<path d="m220 174 31 18v36l-31 18-31-18v-36zm-31 18 31 18 31-18m-31 18v36" class="entry-orbit-core"/>'
    '<circle cx="220" cy="210" r="4" class="entry-orbit-node"/>'
    '<circle cx="99" cy="308" r="4" class="entry-orbit-node"/>'
    '<circle cx="342" cy="309" r="4" class="entry-orbit-node"/>'
    '<circle cx="304" cy="102" r="3" class="entry-orbit-node"/>'
    '</svg>'
)


def render_entry(content):
    """The closed-pilot entry has its own chrome, not a dashboard or signup menu."""
    return (
        '<div class="pilot-entry"><header class="pilot-entry-head">'
        f'<div class="pilot-entry-brand">{MARK}<strong>GEN–OS</strong></div>'
        f'<nav class="language-nav" aria-label="{tr("Язык интерфейса")}">{relative_switch_links()}</nav>'
        '</header><main class="pilot-entry-main">'
        f'{content}<div class="pilot-entry-art" aria-hidden="true">{ENTRY_ORBIT}</div>'
        '</main></div>'
    )


NAV_PARENT = {
    "/history": "/progress",
    "/progress/courses": "/progress",
    "/tasks": "/",
    "/esco": "/competency-map",
    "/digital": "/competency-map",
    "/work-practice": "/practice",
    "/skill-route": "/route",
    "/design-route": "/route",
}
CLOSE_MENU = {"ru": "Закрыть меню", "uk": "Закрити меню", "en": "Close menu"}


SIDEBAR_SIGNATURE = {
    "ru": ("Автор и архитектор", "Евгений Бондарев", "Связаться по GEN-OS"),
    "uk": ("Автор та архітектор", "Євгеній Бондарєв", "Зв’язатися щодо GEN-OS"),
    "en": ("Author and architect", "Yevhenii Bondariev", "Contact us about GEN-OS"),
}
CONTACT_URL = "https://omnifactory.up.railway.app/studio#contact"


def sidebar_footer():
    role, author, contact = SIDEBAR_SIGNATURE.get(current_locale(), SIDEBAR_SIGNATURE["ru"])
    return (
        '<footer class="cab-side-foot">'
        '<svg viewBox="0 0 32 36" width="32" height="36" fill="none" aria-hidden="true" focusable="false">'
        '<path d="M7 3c0 14 18 16 18 30M25 3C25 17 7 19 7 33M8 7h16M11 13h10M11 23h10M8 29h16"'
        ' stroke="currentColor" stroke-width="1.25" stroke-linecap="round"/>'
        '<circle cx="16" cy="18" r="2" fill="currentColor"/></svg>'
        f'<div><span>{role}</span><strong>{author}</strong>'
        f'<a href="{CONTACT_URL}">{contact}'
        '<svg viewBox="0 0 16 16" width="12" height="12" fill="none" aria-hidden="true" focusable="false">'
        '<path d="M4 12 12 4M6 4h6v6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'
        '</svg></a></div></footer>'
    )


def link(path, label, glyph, selected, section):
    active = ' aria-current="page"' if path == selected else ' aria-current="location"' if path == section else ""
    return f'<a href="{path}"{active}>{icon(glyph)}<span>{tr(label)}</span></a>'


def render(content, *, signed_in, current_account):
    selected = current_path()
    section = "/learning" if selected.startswith("/learning/") else NAV_PARENT.get(selected, selected)
    title = next((label for path, label, _ in SECTIONS if path == section), "Рабочее пространство")
    nav = "".join(link(path, label, glyph, selected, section) for path, label, glyph in SECTIONS
                  if signed_in or not path.startswith("/start"))
    brand = "/account" if signed_in else "/"
    if signed_in:
        current_account = current_account.replace('href="/account"', 'href="/account#account-settings"', 1)
    close_menu = CLOSE_MENU.get(current_locale(), CLOSE_MENU["ru"])
    return (
        f'<a class="cab-skip" href="#cab-main">{tr("К рабочей области")}</a>'
        '<div class="cab-shell"><header class="cab-top">'
        '<div class="cab-brand-group">'
        f'<a class="cab-brand" href="{brand}">{MARK}<span>GEN–OS'
        f'<small class="cab-brand-description">{tr("Рабочее пространство")}</small>'
        f'<small class="cab-mobile-current">{tr(title)}</small></span></a></div>'
        f'<div class="cab-crumb"><span>GEN–OS</span><i aria-hidden="true">/</i><strong>{tr(title)}</strong></div>'
        '<div class="cab-actions"><details class="cab-locale">'
        f'<summary aria-label="{tr("Язык интерфейса")}">{current_locale().upper()}</summary>'
        f'<nav class="language-nav" aria-label="{tr("Язык интерфейса")}">{relative_switch_links()}</nav></details>'
        f'{current_account}</div>'
        '<div class="cab-mobile-menu">'
        f'<button type="button" class="cab-drawer-launch"'
        f' aria-controls="cab-drawer" aria-expanded="false" aria-haspopup="dialog" hidden>'
        f'{icon("menu")}<span>{tr("Разделы кабинета")}</span></button>'
        '</div></header>'
        '<div class="cab-body"><aside class="cab-sidebar">'
        f'<details class="cab-navigation" open><summary>{icon("menu")}{tr("Разделы кабинета")}</summary>'
        '<div class="cab-side-panel">'
        f'<nav class="cab-nav" id="cab-section-links" aria-label="{tr("Разделы кабинета")}">'
        f'<p>{tr("РАЗВИТИЕ")}</p>{nav}</nav>{sidebar_footer()}</div></details></aside>'
        f'<main id="cab-main" class="cab-main">{section_guide.render(selected) if signed_in else ""}{content}</main></div>'
        '<footer class="cab-footer"><div class="cab-evolution">'
        f'<div class="cab-evolution-copy"><p><i aria-hidden="true"></i> GEN–OS / {tr("ЛИНИЯ РОСТА")}</p>'
        f'<h2>{tr("Развитие не по прямой.")}</h2>'
        f'<p>{tr("От первой оценки до нового направления: практика превращает шаги в опыт.")}</p>'
        f'<ol aria-label="{tr("Этапы развития")}"><li><b>01</b> {tr("Отправная точка")}</li>'
        f'<li><b>02</b> {tr("Практика")}</li><li><b>03</b> {tr("Новые возможности")}</li></ol></div>'
        + footer_art() + '</div><div class="cab-foot-identity">'
        f'{MARK}<div><strong>GEN–OS</strong><p>{tr("Операционная система развития")}</p>'
        f'<small>{tr("Маршрут растёт вместе с тобой.")}</small></div></div>'
        f'<section><h2>{tr("Твой маршрут")}</h2><a href="/opportunities">{tr("Дерево возможностей")}</a>'
        f'<a href="/growth">{tr("План развития")}</a>'
        f'<a href="/progress">{tr("Мой прогресс")}</a><a href="/history">{tr("История")}</a></section>'
        f'<section><h2>{tr("Справочники навыков")}</h2><a href="/learning">{tr("Библиотека развития")}</a><a href="/esco">ESCO</a><a href="/digital">DigComp</a><a href="/competency-map">{tr("Карта компетенций")}</a></section>'
        '<div class="cab-foot-line"><span>GEN–OS / GENESIS</span>'
        f'<span>{tr("Закрытый пилот")}</span></div></footer>'
        '<dialog class="cab-drawer" id="cab-drawer" aria-labelledby="cab-drawer-title">'
        '<header class="cab-drawer-head">'
        f'<div>{MARK}<div><strong>GEN–OS</strong><span id="cab-drawer-title">{tr("Разделы кабинета")}</span></div></div>'
        f'<button type="button" class="cab-drawer-close" aria-label="{close_menu}" autofocus>{icon("close")}</button>'
        '</header><div class="cab-drawer-links"></div></dialog></div>'
        '<script src="/assets/genos-cabinet-nav.js" defer></script><script src="/assets/genos-board.js" defer></script>'
    )


def footer_art():
    """Cell -> connection -> branching chain, drawn as an accessible decorative vector."""
    sites = ((98, 164, 59), (269, 72, 51), (438, 152, 65), (624, 55, 44), (786, 129, 54))
    cells = []
    for i,(x,y,r) in enumerate(sites):
        cells.append(
            f'<g transform="translate({x} {y})">'
            f'<path class="cell-edge" d="M0 {-r} C{r*.53} {-r} {r} {-r*.45} {r} 0'
            f'C{r} {r*.55} {r*.56} {r} 0 {r}S{-r} {r*.50} {-r} 0S{-r*.55} {-r} 0 {-r}Z"/>'
            f'<circle r="{r-8}" class="cell-inner"/><circle r="{r*.40}" class="cell-nucleus"/>'
            '<path class="chromosome" d="M-12-20c0 16 25 21 25 40m0-40c0 16-25 21-25 40'
            'M6-25c0 14 14 22 16 34m0-37C20-14 6-7 5 2"/>'
            f'<circle cx="{-r*.64}" cy="{r*.45}" r="3" class="synapse"/>'
            f'<circle cx="{r*.51}" cy="{-r*.55}" r="{2+i%3}" class="synapse"/>'
            '</g>'
        )
    return (
        '<svg class="cab-foot-art" viewBox="0 0 900 260" aria-hidden="true" fill="none">'
        '<path class="neural-wire" d="M0 216Q66 215 98 164T269 72Q340 23 438 152T624 55Q689 44 786 129T900 82'
        'M0 247 98 164 203 244 438 152 558 217 786 129 887 218M44 30 98 164 200 18 269 72 366 15'
        'M269 72 366 15 438 152 509 27 624 55 721 15 786 129M558 217 624 55 786 129 805 18'
        'M98 164 33 110 5 137m198 107 43-59 91 7m221 25-79 23m242-225 23 34 61-31"/>'
        '<path class="neural-wire accent" d="M0 216Q66 215 98 164T269 72Q340 23 438 152T624 55Q689 44 786 129T900 82"/>'
        '<g class="synapse"><circle cx="203" cy="244" r="4"/><circle cx="366" cy="15" r="3"/>'
        '<circle cx="558" cy="217" r="5"/><circle cx="721" cy="15" r="3"/><circle cx="805" cy="18" r="4"/>'
        '<circle cx="887" cy="218" r="3"/><circle cx="44" cy="30" r="3"/></g>'
        + "".join(cells) + '</svg>'
    )
