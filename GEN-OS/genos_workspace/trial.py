"""A short task-first entrance; it does not grade or infer career fit."""

from html import escape
from urllib.parse import parse_qs, urlencode

from .i18n import current_locale, tr

CASE = "design"
ROLE = "27-1024.00"
ENTRY = "banner"
PATH = "/practice"
ONET_TASK = "https://www.onetonline.org/search/task/compare/27-1024.00?d=305"


def link(*, localized=False):
    params = {"case": CASE, "trial": ENTRY}
    if localized:
        params["lang"] = current_locale()
    return PATH + "?" + urlencode(params)


def query_has_trial(query):
    return query.get("case") == [CASE] and query.get("trial") == [ENTRY]


def account_resume(raw):
    """Allow one fixed destination; a caller cannot submit a return URL."""
    try:
        return parse_qs(raw[:1024], max_num_fields=6).get("resume") == [ENTRY]
    except ValueError:
        return False


def account_redirect(path, raw):
    params = {"lang": current_locale()}
    if path == PATH and len(raw) <= 1024:
        try:
            if query_has_trial(parse_qs(raw, max_num_fields=8)):
                params["resume"] = ENTRY
        except ValueError:
            pass
    return "/account?" + urlencode(params)


def account_action(resume):
    return "/account?" + urlencode({"resume": ENTRY, "lang": current_locale()}) if resume else "/account"


def teaser(*, context="home"):
    action = escape(link(), quote=True)
    if context == "market":
        return (f'<p><a class="trial-secondary" href="{action}">'
                f'{tr("Попробовать рабочую задачу")}</a></p>')
    return (
        '<section class="panel trial-card" aria-labelledby="trial-title">'
        f'<p class="eyebrow"><span class="trial-dot" aria-hidden="true"></span>{tr("ПРОБА ПРОФЕССИИ · 01")}</p>'
        f'<h2 id="trial-title">{tr("«Нужен современный баннер».")}</h2>'
        f'<p>{tr("Что ты уточнишь первым, прежде чем браться за работу?")}</p>'
        f'<a class="route-cta" href="{action}">{tr("Попробовать рабочую задачу")}</a>'
        '</section>'
    )


def result_links(*, graph="", market=""):
    primary = f'<p><a class="route-cta" href="{escape(graph, quote=True)}">{tr("Открыть карту развития")}</a></p>' if graph else ""
    secondary = (
        f'<p><a href="{escape(market, quote=True)}">{tr("Вакансии и зарплатные ориентиры")}</a></p>'
        if market else ""
    )
    return (
        '<div class="trial-reveal">'
        f'<h3>{tr("За этой задачей — графический дизайн")}</h3>'
        f'<p>{tr("Ты собрал первый бриф: что известно, какой вопрос меняет решение и что делать до согласования. Так уточняют задачу перед работой над макетом.")}</p>'
        f'{primary}{secondary}'
        f'<p class="muted">{tr("Сценарий вымышленный. Связь с профессией:")} '
        f'<a href="{ONET_TASK}">O*NET · {tr("согласование макета")}</a>.</p></div>'
    )
