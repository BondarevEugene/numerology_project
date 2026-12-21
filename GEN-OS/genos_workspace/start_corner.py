"""Authenticated entry for measurements, weekly practice and demonstrated skills."""

from html import escape
from hashlib import sha256
from hmac import compare_digest, new
from urllib.parse import parse_qs, urlencode

from . import body_plan, start_baseline, start_week
from .i18n import current_locale, tr
from .progress import cookie_token

PATH = "/start"
ROUTES = {start_baseline.PATH: start_baseline, start_week.PATH: start_week, body_plan.PATH: body_plan}
START_PATHS = {PATH, *ROUTES}


def _token(environ, auth, path):
    cookie = cookie_token(environ, auth.cookie_name)
    if not cookie:
        raise ValueError("Missing session")
    return new(cookie.encode("ascii"), ("genos-start:" + path).encode("ascii"), sha256).hexdigest()


def _form(environ):
    length = int(environ.get("CONTENT_LENGTH") or 0)
    if (not 0 < length <= 4096
            or environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
            != "application/x-www-form-urlencoded"):
        raise ValueError("Invalid form")
    return parse_qs(environ["wsgi.input"].read(length).decode("utf-8"),
                    max_num_fields=28, keep_blank_values=True, errors="strict")


ICON = ('<svg viewBox="0 0 118 118" fill="none" aria-hidden="true">'
        '<circle cx="59" cy="59" r="47" stroke="#8eab8170" stroke-dasharray="2 5"/>'
        '<ellipse cx="59" cy="59" rx="42" ry="20" transform="rotate(32 59 59)" stroke="#98c083"/>'
        '<ellipse cx="59" cy="59" rx="42" ry="20" transform="rotate(-38 59 59)" stroke="#789bb3"/>'
        '<ellipse cx="59" cy="59" rx="42" ry="20" transform="rotate(91 59 59)" stroke="#bea378"/>'
        '<circle cx="59" cy="59" r="8" fill="#ccdbab"/><circle cx="27" cy="34" r="3" fill="#a0c88a"/>'
        '<circle cx="91" cy="32" r="3" fill="#8cb6cb"/><circle cx="61" cy="101" r="3" fill="#c9ac7e"/>'
        '</svg>')


def entry():
    return (
        '<section class="panel start-welcome"><div>'
        f'<p class="eyebrow">{tr("Личный маршрут")}</p>'
        f'<h1>{tr("С чего начать развитие?")}</h1>'
        f'<p>{tr("Выбери, что сейчас важнее. Отметь отправную точку, если хочешь, и попробуй один шаг на этой неделе.")}</p>'
        f'<a class="lc-action start-cta" href="{start_week.PATH}">{tr("Собрать неделю")}</a>'
        f'<a class="start-secondary" href="{start_baseline.PATH}">{tr("Личные замеры")}</a></div>{ICON}</section>'
    )


_TRACKS = (
    ("mind", ("Разум", "Розум", "Mind"),
     ("Выбери один навык. Попробуй применить его на практике и сохрани результат.",
      "Обери одну навичку. Спробуй застосувати її на практиці та збережи результат.",
      "Pick one skill. Try it in practice and save the result."),
     "/learning?topic=mind", ("Материалы для навыков", "Матеріали для навичок", "Resources for skills")),
    ("body", ("Тело", "Тіло", "Body"),
     ("Выбери привычку движения, которую удобно повторять. Сравнивай только свои записи.",
      "Обери звичку руху, яку зручно повторювати. Порівнюй лише власні записи.",
      "Choose a movement habit you feel comfortable repeating. Compare only your own records."),
     "/learning?topic=body", ("Материалы о движении", "Матеріали про рух", "Movement resources")),
    ("soul", ("Душа", "Душа", "Soul"),
     ("Выбери небольшую практику: например, перескажи услышанное и спроси, верно ли понял собеседника.",
      "Обери невелику практику: наприклад, перекажи почуте й запитай, чи правильно зрозумів співрозмовника.",
      "Try a small practice: for example, summarize what you heard and ask whether you understood correctly."),
     "/learning?topic=people", ("Материалы об общении", "Матеріали про спілкування", "Communication resources")),
)


def _track_picker():
    index = {"ru": 0, "uk": 1, "en": 2}.get(current_locale(), 0)
    title = ("Три направления развития", "Три напрями розвитку", "Three development tracks")[index]
    open_week = ("Открыть неделю", "Відкрити тиждень", "Open practice week")[index]
    cards = []
    for number, (key, name, hint, resource, label) in enumerate(_TRACKS, 1):
        target = body_plan.PATH if key == "body" else f"/start/week?focus={key}"
        action = tr("Открыть план движения") if key == "body" else open_week
        cards.append(
            f'<article class="panel start-lane start-track-{key}"><small>0{number}</small>'
            f'<h3>{escape(name[index])}</h3><p>{escape(hint[index])}</p>'
            f'<a class="cab-action lc-action" href="{target}">{action}</a>'
            f'<a class="lc-back" href="{escape(resource)}">{escape(label[index])}</a></article>'
        )
    return f'<section id="start-tracks"><h2>{escape(title)}</h2><div class="start-lanes">' + "".join(cards) + "</div></section>"


def overview():
    tracks = (
        (start_baseline.PATH, "01", "Личные замеры",
         "Запиши то, что хочешь отслеживать. Записи остаются в твоём кабинете и не начисляют очки."),
        (start_week.PATH, "02", "Неделя практики",
         "Один приоритет и до трёх небольших шагов в день. Можно выбрать, заменить или пропустить."),
        ("/competency-map", "03", "Карта компетенций",
         "Посмотри, какое умение связано с результатом. Отметка о выполнении не подтверждает мастерство."),
    )
    return entry() + _track_picker() + '<div class="start-lanes">' + "".join(
        f'<section class="panel start-lane"><small>{number}</small><h2>{tr(title)}</h2>'
        f'<p>{tr(text)}</p><a class="lc-back" href="{url}">{tr("Открыть раздел")} →</a></section>'
        for url, number, title, text in tracks
    ) + '</div>'


def serve(path, store, auth, identity, environ, method, selector):
    if not identity or not auth:
        if method in {"GET", "HEAD"}:
            return "303 See Other", "", [("Location", "/account?" + urlencode({"lang": current_locale()}))]
        return "401 Unauthorized", tr("Войти в GEN-OS"), []
    if path == PATH:
        if method not in {"GET", "HEAD"}:
            return "405 Method Not Allowed", tr("Метод не поддерживается."), []
        return "200 OK", overview(), []
    if method not in {"GET", "HEAD", "POST"}:
        return "405 Method Not Allowed", tr("Метод не поддерживается."), []
    module = ROUTES[path]
    try:
        csrf = _token(environ, auth, path)
        if method == "POST":
            if environ.get("HTTP_ORIGIN") != auth.origin:
                return "403 Forbidden", tr("Открой форму на этом сайте и попробуй ещё раз."), []
            fields = _form(environ)
            token = fields.pop("csrf", [])
            if len(token) != 1 or not token[0].isascii() or not compare_digest(token[0], csrf):
                return "403 Forbidden", tr("Открой форму на этом сайте и попробуй ещё раз."), []
            if module is start_week:
                module.submit(store, identity.profile, fields, selector=selector)
            else:
                module.submit(store, identity.profile, fields)
            return "303 See Other", "", [("Location", path + "?" + urlencode({"lang": current_locale()}))]
        kwargs = {"ai_available": selector is not None} if module is start_week else {}
        content = module.render(store, identity.profile, environ.get("QUERY_STRING", ""), csrf=csrf, **kwargs)
        return "200 OK", content, []
    except (UnicodeError, ValueError):
        return "400 Bad Request", tr("Проверь значения и попробуй ещё раз."), []
