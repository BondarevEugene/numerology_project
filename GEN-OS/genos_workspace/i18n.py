"""GEN-OS UI vocabulary and source-aware, reviewed content translations."""

import json
from contextvars import ContextVar
from html import escape
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlencode

LANGUAGES = {"uk": "Українська", "ru": "Русский", "en": "English"}
COOKIE = "genos_lang"
PATHS = {"/account": (), "/": ("role", "from_growth", "market", "since", "until"), "/history": (), "/route": (), "/transfer": (), "/design-route": (), "/skill-route": ("track",), "/practice": ("case", "attempt"),
         "/tasks": ("role", "offset"), "/esco": ("q",), "/digital": ("competence",)}
PATHS["/competency-map"] = ("role", "node")
PATHS["/growth"] = ("role", "market", "since", "until", "vector")
PATHS["/opportunities"] = ("role", "skill", "scenario")
PATHS["/work-practice"] = ("case", "attempt")
PATHS["/learning/find"] = ("role", "skill", "q", "context", "lab")
PATHS["/learning"] = ("topic", "skill")
PATHS["/learning/skill"] = ("skill",)
PATHS["/learning/chapter"] = ("chapter", "branch")
PATHS["/progress"] = ()
PATHS["/progress/courses"] = ()
PATHS["/start"] = ()
PATHS["/start/baseline"] = ("page",)
PATHS["/start/week"] = ("day",)
PATHS["/market"] = ("market", "since", "until", "role")
MESSAGES = json.loads(Path(__file__).with_name("messages.json").read_text(encoding="utf-8"))
EDITORIAL = json.loads(Path(__file__).with_name("editorial.json").read_text(encoding="utf-8"))
_LOCALE = ContextVar("genos_locale", default="ru")
_PATH = ContextVar("genos_path", default="/")
_LINKS = ContextVar("genos_locale_links", default={})


def current_locale():
    return _LOCALE.get()


def current_path():
    return _PATH.get()


def translate(message):
    if _LOCALE.get() == "ru":
        return message
    prefix = "«" if message.startswith("«") else ""
    return prefix + MESSAGES.get(message.removeprefix(prefix), {}).get(_LOCALE.get(), message.removeprefix(prefix))


def tr(message):
    """Escape UI copy at the HTML boundary. Never use for saved user text."""
    return escape(translate(message))


def source_text(key, english):
    language = _LOCALE.get()
    value = EDITORIAL.get(key, {}).get(language) if language != "en" else None
    if value is None:
        return f'<span lang="en">{escape(english)}</span>'
    return (
        f'<span lang="{language}">{escape(value)}</span>'
        f' <small class="source-language">{tr("Перевод GEN-OS")}</small>'
    )


def relative_switch_links():
    links = _LINKS.get()
    return "".join(
        f'<a href="{escape(links.get(lang, "/?" + urlencode({"lang": lang})))}" '
        f'lang="{lang}" hreflang="{lang}"'
        + (' aria-current="true"' if lang == current_locale() else "")
        + f'>{label}</a>'
        for lang, label in LANGUAGES.items()
    )


def _accepted(header):
    options = []
    for part in header[:512].split(","):
        locale, _, weight = part.strip().lower().partition(";")
        key = locale.split("-")[0]
        if key not in LANGUAGES:
            continue
        try:
            quality = float(weight.partition("=")[2]) if weight else 1.0
        except ValueError:
            continue
        if 0 < quality <= 1:
            options.append((quality, key))
    return max(options, default=(0, "ru"), key=lambda choice: choice[0])[1]


def localize_request(app):
    def localized(environ, start_response):
        try:
            bag = parse_qs(environ.get("QUERY_STRING", "")[:8192], max_num_fields=32)
        except ValueError:
            bag = {}
        try:
            cookie = SimpleCookie(environ.get("HTTP_COOKIE", "")).get(COOKIE)
            saved = cookie.value if cookie and cookie.value in LANGUAGES else None
        except CookieError:
            saved = None
        requested = bag.get("lang", [""])[0]
        selected = requested if requested in LANGUAGES else None
        locale = selected or saved or _accepted(environ.get("HTTP_ACCEPT_LANGUAGE", ""))
        path = environ.get("PATH_INFO", "/")
        path_token = _PATH.set(path)
        path = path if path in PATHS else "/"
        kept = {key: bag[key][0][:120] for key in PATHS[path] if key in bag}
        lang_token = _LOCALE.set(locale)
        links_token = _LINKS.set({
            lang: path + "?" + urlencode({**kept, "lang": lang}) for lang in LANGUAGES
        })

        def headers(status, values):
            values = [*values, ("Content-Language", locale)]
            if selected and selected != saved:
                values.append(("Set-Cookie", f"{COOKIE}={locale}; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly"))
            return start_response(status, values)

        try:
            return app(environ, headers)
        finally:
            _LOCALE.reset(lang_token)
            _LINKS.reset(links_token)
            _PATH.reset(path_token)
    return localized
