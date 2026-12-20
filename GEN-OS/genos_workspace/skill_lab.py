"""Reusable, account-scoped practice cards for specialist skills."""

from html import escape
from urllib.parse import parse_qs, urlencode

from . import accounts, learning, material_finder
from .i18n import current_locale, tr
from .progress import profile_cookie
from .skill_lab_content import MODULES

PATH = "/learning/skill"
PREFIX = "skill-lab:v1:"
if (any(slug not in learning.SKILL_LINKS or learning.SKILL_LINKS[slug].practice != slug for slug in MODULES)
        or any(item.practice is not None and item.practice not in MODULES for item in learning.SKILL_LINKS.values())):
    raise ValueError("Invalid cross-reference between skills and lab practices")
GRAPHICS = {
    "trace": (
        '<path class="sl-axis" d="M30 22v112h310M30 104h310"/>'
        '<path class="sl-ink" d="M31 104h59Q110 104 116 87L141 38Q149 22 157 39L190 100'
        'Q202 131 230 118Q250 105 271 104h60"/>'
        '<text x="108" y="62">A</text><text x="188" y="67">B</text><text x="225" y="142">C</text>'
        '<text x="0" y="20">V</text><text x="347" y="138">t</text>'
    ),
    "compare": (
        '<path class="sl-axis" d="M30 22v112h310M30 93h310"/>'
        '<path class="sl-ink" d="M31 93h59q17 0 24-18l34-50q9-12 16 4l35 65q22 26 49 5q13-6 25-6h60"/>'
        '<path class="sl-alt" d="M31 93h59q19 0 30-13l30-29q8-6 15 6l32 47q25 44 56 0q10-11 30-11h50"/>'
        '<text x="141" y="18">I</text><text x="219" y="133">II</text>'
        '<text x="0" y="20">V</text><text x="347" y="138">t</text>'
    ),
}
_CIRCUIT_START = (
    '<g class="sl-ink"><path d="M31 61V36h49m42 0h49m34 0h62q24 0 24 22v9'
    'm0 38v11q0 12-14 12h-17M31 82v46h64M19 61h24M24 76h14M31 76v6"/>'
    '<rect x="80" y="27" width="42" height="18" fill="none"/><path d="M82 36h38"/>'
    '<circle cx="291" cy="86" r="19" fill="none"/><path d="m278 73 26 26m0-26-26 26"/>'
    '<path d="M95 128v10m-13 0h26m-21 5h16m-12 5h8"/>'
)
GRAPHICS["circuit"] = (
    _CIRCUIT_START + '<path d="M171 36l30-14m59 106H95"/>'
    '<circle cx="171" cy="36" r="2.6"/><circle cx="205" cy="36" r="2.6"/></g>'
    '<text x="95" y="21">A</text><text x="117" y="148">B</text>'
    '<text x="8" y="60">+</text><text x="10" y="84">−</text>'
)
GRAPHICS["break"] = (
    _CIRCUIT_START + '<path d="M171 36h34m55 92h-53m-18 0H95"/>'
    '<circle cx="171" cy="36" r="2.6"/><circle cx="205" cy="36" r="2.6"/>'
    '<circle cx="205" cy="128" r="2" fill="none"/><circle cx="191" cy="128" r="2" fill="none"/></g>'
    '<text x="8" y="60">+</text><text x="10" y="84">−</text>'
)


def copy(ru, uk, en):
    return escape((ru, uk, en)[{"ru": 0, "uk": 1, "en": 2}[current_locale()]])


def url(slug=""):
    return PATH + ("?" + urlencode({"skill": slug}) if slug else "")


def evidence_key(slug, step):
    return f"{PREFIX}{slug}:{step}"


def progress(attempts):
    keys = {a.case for a in attempts}
    return {slug: next((i for i in range(len(module.drills)) if evidence_key(slug, i) not in keys),
                       len(module.drills)) for slug, module in MODULES.items()}


def dashboard(attempts):
    state = progress(attempts)
    last = next((slug for a in reversed(attempts) for slug, count in state.items()
                 if count and a.case == evidence_key(slug, count - 1)), None)
    count = state[last] if last else 0
    if last:
        module = MODULES[last]
        done = count == len(module.drills)
        info = (copy("Проверки пройдены", "Перевірки пройдено", "Checks passed") if done
                else copy(*module.drills[count].title))
        heading = copy(*module.title)
        button = (copy("Открыть итог", "Відкрити підсумок", "View results") if done
                  else copy("Продолжить", "Продовжити", "Continue"))
        next_link = (f'<a href="{PATH}">{copy("Все навыки", "Усі навички", "All skills")} →</a>')
    else:
        heading = copy("Попробуй навык на деле", "Спробуй навичку на ділі", "Put a skill into practice")
        info = copy("Нейробиология или автомеханика", "Нейробіологія або автомеханіка",
                    "Neuroscience or automotive mechanics")
        button = copy("Выбрать навык", "Обрати навичку", "Choose a skill")
        next_link = ""
    marker = f"{count}/{len(MODULES[last].drills)}" if last else "02"
    return (
        '<section class="sl-card" aria-labelledby="sl-title">'
        f'<div class="sl-medal" aria-hidden="true"><span>{marker}</span></div><div>'
        f'<p class="eyebrow">{copy("Мой путь · практика навыков", "Мій шлях · практика навичок", "My path · skill practice")}</p>'
        f'<h2 id="sl-title">{heading}</h2><p>{info}</p></div><div class="sl-card-actions">'
        f'<a class="lc-action" href="{escape(url(last))}">{button} →</a>{next_link}</div></section>'
    )


def library_entry():
    return (f'<p><a class="lc-back" href="{PATH}">'
            f'{copy("Попробовать навык в лаборатории", "Спробувати навичку в лабораторії", "Try a skill in the lab")} →</a></p>')


def _index(state):
    tiles = []
    for slug, module in MODULES.items():
        tiles.append(
            f'<li><a href="{escape(url(slug))}"><span class="eyebrow">{copy(*module.field)}</span>'
            f'<strong>{copy(*module.title)}</strong><span>{copy(*module.outcome)}</span>'
            f'<b>{state[slug]}/{len(module.drills)} →</b></a></li>')
    return (
        '<section class="sl-lab"><div class="sl-hero"><p class="eyebrow">GEN–OS / PRACTICE</p>'
        f'<h1>{copy("Лаборатория навыков", "Лабораторія навичок", "Skill lab")}</h1>'
        f'<p>{copy("Два навыка из разных областей. Выбери, какой попробовать.",
                   "Дві навички з різних галузей. Обери, яку спробувати.",
                   "Two skills from different fields. Choose one to try.")}</p></div>'
        f'<ul class="sl-index">{"".join(tiles)}</ul>{_back()}</section>'
    )


def _back():
    target = "/account" if accounts.signed_in() else "/learning"
    return (f'<a class="lc-back" href="{target}">← '
            f'{copy("Вернуться", "Повернутися", "Go back")}</a>')


def knowledge_panel(slug):
    link = learning.SKILL_LINKS[slug]
    first = learning.LIBRARY[link.materials[0].key][1]
    resource = first.resource
    language, href = resource.source
    return (
        f'<div class="sl-knowledge"><div><p class="eyebrow">{tr("С чего начать")}</p>'
        f'<p>{tr(resource.title)} · {escape(resource.provider)} · {tr(learning.SOURCE_LOCALES[language])}</p>'
        f'<p>{tr(first.apply)}</p>'
        f'<a href="{escape(href)}" hreflang="{language}" target="_blank" rel="noopener noreferrer">'
        f'{tr("Материал у автора")} ↗</a></div>'
        f'<a class="lc-back" href="{escape(learning.skill_url(slug))}">{tr("Смотреть все материалы")} '
        f'({len(link.materials)}) →</a>{material_finder.link(lab=slug)}</div>'
    )


def _render(slug, count, *, wrong=False):
    module = MODULES[slug]
    total = len(module.drills)
    if count == total:
        steps = "".join(f'<li>✓ {copy(*drill.title)}</li>' for drill in module.drills)
        body = (
            f'<article class="sl-practice sl-complete"><h2>{copy("Практика пройдена", "Практику пройдено", "Practice complete")}</h2>'
            f'<ul>{steps}</ul>'
            f'<p>{copy("Результат сохранён. Это проверка на учебных примерах, не подтверждение квалификации.",
                       "Результат збережено. Це перевірка на навчальних прикладах, не підтвердження кваліфікації.",
                       "Your result is saved. This checks practice examples, not professional qualification.")}</p>'
            f'<a class="lc-action" href="{PATH}">{copy("Выбрать следующий навык", "Обрати наступну навичку", "Choose another skill")} →</a></article>'
        )
    else:
        drill = module.drills[count]
        choices = "".join(
            f'<label class="lc-choice"><input type="radio" name="answer" value="{i}" required> {copy(*option)}</label>'
            for i, option in enumerate(drill.options))
        feedback = f'<p class="error" role="alert">{copy(*drill.feedback)}</p>' if wrong else ""
        body = (
            f'<article class="sl-practice"><p class="eyebrow">{copy("Проверка", "Перевірка", "Check")} {count + 1}/{total}</p>'
            f'<h2>{copy(*drill.title)}</h2><p>{copy(*drill.prompt)}</p>'
            f'<svg class="sl-graphic" viewBox="0 0 365 156" role="img" aria-label="{copy(*drill.description)}">'
            f'{GRAPHICS[drill.graphic]}</svg>{feedback}'
            f'<form class="lc-form" method="post" action="{escape(url(slug))}">'
            f'<input type="hidden" name="step" value="{count}">{choices}'
            f'<button class="lc-action" type="submit">{copy("Проверить ответ", "Перевірити відповідь", "Check answer")} →</button></form>'
            '</article>'
        )
    return (
        '<section class="sl-lab">'
        f'<a class="lc-back" href="{PATH}">← {copy("Лаборатория навыков", "Лабораторія навичок", "Skill lab")}</a>'
        f'<header class="sl-hero"><p class="eyebrow">{copy(*module.field)} / GEN–OS</p>'
        f'<h1>{copy(*module.title)}</h1><p>{copy(*module.outcome)}</p>'
        f'<span>{copy("Пройдено проверок", "Пройдено перевірок", "Checks passed")} · {count}/{total}</span></header>'
        f'<details class="sl-method"{" open" if count == 0 and not wrong else ""}>'
        f'<summary>{copy("Метод и разбор", "Метод і розбір", "Method and example")}</summary>'
        f'<p>{copy(*module.method)}</p><p>{copy(*module.example)}</p>'
        f'{knowledge_panel(slug)}</details>{body}{_back()}</section>'
    )


def serve(store, token, environ, method, *, allowed_origin):
    args = parse_qs(environ.get("QUERY_STRING", "")[:2048], keep_blank_values=True, max_num_fields=2)
    if set(args) - {"skill", "lang"} or any(len(values) != 1 for values in args.values()):
        raise ValueError("Invalid skill parameters")
    slug = args.get("skill", [""])[0]
    state = progress(store.attempts(token))
    if not slug and method in {"GET", "HEAD"}:
        return "200 OK", _index(state), []
    if slug not in MODULES:
        return "404 Not Found", f'<p>{copy("Навык не найден.", "Навичку не знайдено.", "Skill not found.")}</p>', []
    count = state[slug]
    if method in {"GET", "HEAD"}:
        return "200 OK", _render(slug, count), []
    if method != "POST":
        return "405 Method Not Allowed", "", [("Allow", "GET, HEAD, POST")]
    if not allowed_origin:
        return "403 Forbidden", f'<p>{copy("Открой форму на этом сайте.", "Відкрий форму на цьому сайті.",
                                           "Open the form on this site.")}</p>', []
    form = accounts.read_form(environ)
    drills = MODULES[slug].drills
    if (set(form) != {"step", "answer"} or any(len(values) != 1 for values in form.values())
            or form["step"][0] not in {str(i) for i in range(len(drills))}):
        raise ValueError("Invalid skill answer")
    step = int(form["step"][0])
    drill = drills[step]
    answer = form["answer"][0]
    if answer not in {str(i) for i in range(len(drill.options))}:
        raise ValueError("Unknown answer")
    headers = [("Location", url(slug))]
    if step < count:
        return "303 See Other", "", headers
    if step > count:
        return "409 Conflict", _render(slug, count), []
    if answer != str(drill.correct):
        return "422 Unprocessable Entity", _render(slug, count, wrong=True), []
    saved = store.save_badge_once(token, evidence_key(slug, step), answer)
    if isinstance(saved, str) and saved != token:
        headers.append(("Set-Cookie", profile_cookie(saved)))
    return "303 See Other", "", headers
