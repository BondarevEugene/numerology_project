"""Read-only browser view; refreshing the page never contacts a job board."""

from datetime import date, timedelta
from html import escape
from urllib.parse import parse_qs, urlencode

from .i18n import current_locale, tr
from . import trial
from .market import MARKET
from .market_sources import salary_sources, skill_trends

DECISIONS = {"reviewed": "Проверено вручную", "suggested": "Совпало по названию",
             "ambiguous": "Есть несколько вариантов", "unmapped": "Профессия не определена"}
PERIODS = {"hour": "в час", "week": "в неделю", "month": "в месяц", "year": "в год"}
BASIS = {"gross": "до налогов", "net": "после налогов", "unspecified": "налоги не указаны"}


def fields(query):
    today = date.today()
    pairs = parse_qs(query[:2048], max_num_fields=6)
    scope = pairs.get("market", ["UA"])[0]
    start = date.fromisoformat(pairs.get("since", [(today - timedelta(days=90)).isoformat()])[0])
    end = date.fromisoformat(pairs.get("until", [today.isoformat()])[0])
    role = pairs.get("role", [""])[0]
    if not MARKET.fullmatch(scope) or start > end or len(role) > 80:
        raise ValueError("Invalid market selection")
    return scope, start.isoformat(), end.isoformat(), role


def label(row, field="name"):
    locale = current_locale()
    if locale != "en" and row.get(field+"_uk"):
        return f'<span lang="uk">{escape(row[field+"_uk"])}</span>'
    return f'<span lang="en">{escape(row.get(field+"_en",""))}</span>'


def url(scope, since, until, role=""):
    return escape("/market?" + urlencode({"market":scope,"since":since,"until":until,**({"role":role} if role else {})}))


def render(snapshot, query, *, growth_enabled=False):
    scope, since, until, role = fields(query)
    overview = snapshot.overview(scope, since, until)
    options = "".join(
        f'<option value="{code}"{" selected" if scope == code else ""}>'
        f'{tr("Рынок не подтверждён") if code=="ZZ" else code}</option>'
        for code in sorted(set(overview["markets"]) | {scope})
    )
    header = (
        f'<section class="personal-hero transfer-hero"><p class="eyebrow">GEN–OS / MARKET</p>'
        f'<h1>{tr("Каталог рынка труда")}</h1>'
        f'<p>{tr("Вакансии показывают спрос, справочники описывают профессию. Это разные источники.")}</p>'
        '<span class="route-ornament personal-ornament" aria-hidden="true"></span></section>'
        f'<form class="panel market-filters" method="get" action="/market">'
        f'<label>{tr("Рынок")}<select name="market">{options}</select></label>'
        f'<label>{tr("Наблюдали с")}<input type="date" name="since" value="{since}" required></label>'
        f'<label>{tr("По дату")}<input type="date" name="until" value="{until}" required></label>'
        f'<button>{tr("Показать")}</button></form>'
    )
    if not role:
        results = "".join(
            f'<li><a href="{url(scope,since,until,job["id"])}">{label(job)}</a> '
            f'<strong>{job["count"]}</strong></li>' for job in overview["roles"]
        )
        classifications = "".join(
            f'<li>{tr(DECISIONS[decision])}: {n}</li>' for decision,n in sorted(overview["decisions"].items())
        )
        notes = (
            f'<section class="panel"><h2>{tr("Как определены профессии")}</h2><ul>{classifications}</ul>'
            f'<p>{tr("Неоднозначные вакансии не попадают в показатели профессии.")}</p></section>'
            if classifications else ""
        )
        return header + (
            f'<section class="panel"><h2>{tr("Профессии в этой выборке")}</h2>'
            + (f'<ol class="market-list">{results}</ol>' if results else
               f'<p>{tr("Для выбранного рынка и периода ещё нет сопоставленных вакансий.")}</p>')
            + '</section>' + notes + salary_sources(scope) + skill_trends()
        )

    data = snapshot.detail(role, scope, since, until)
    salary_rows = "".join(
        f'<li><strong>{item["currency"]} · {tr(PERIODS[item["period"]])}</strong>'
        f'<span>{tr(BASIS[item["basis"]])} · {tr(DECISIONS[item["match"]])} · n={item["n"]}</span>'
        + (f'<span>{item["median_min"]:,.0f} – {item["median_max"]:,.0f}</span>'
           if item["median_min"] is not None else f'<span>{tr("Недостаточно данных")}</span>')
        + '</li>' for item in data["salary"]
    )
    cover = data.get("pay_coverage")
    coverage = (
        f'<p class="muted">{tr("Сумму указали:")} <strong>{cover["disclosed"]} / {data["vacancies"]}</strong>'
        f' · {tr("Сопоставимая оплата:")} <strong>{cover["comparable"]}</strong></p>'
        if cover is not None else ""
    )
    def vacancy_meta(row):
        parts = [row["source"], row["observed"], tr(DECISIONS[row["decision"]])]
        if row.get("employment"):
            parts.append(row["employment"])
        if row.get("source_updated"):
            parts.append(tr("Обновлено у источника:") + " " + row["source_updated"])
        return escape(" · ".join(parts))

    observed = "".join(
        f'<li>{label(skill)} <strong>{skill["mentions"]}</strong></li>' for skill in data["observed_skills"][:20]
    )
    related = "".join(
        f'<li>{label(row["role"])} · <code>{escape(row["row_relation"])}</code></li>'
        for row in data["related"][:25]
    )
    standards = "".join(f'<li>{label(row)}</li>' for row in data["reference_skills"][:35])
    listing = "".join(
        f'<li><a href="{escape(row["url"])}" target="_blank" rel="noopener noreferrer">{escape(row["title"])} ↗</a>'
        f'<span>{vacancy_meta(row)}</span></li>'
        for row in data["examples"]
    )
    self_check = "/?" + urlencode({"role": role.removeprefix("onet:")})
    label_for_action = "Сверить свои навыки"
    if growth_enabled:
        from .growth import link
        self_check = link(role, (scope, since, until))
        label_for_action = "Открыть план развития"
    return (
        header + f'<p><a href="{url(scope,since,until)}">{tr("К списку профессий")}</a></p>'
        f'<section class="panel"><h2>{label(data)}</h2><p>{label(data,"about")}</p>'
        f'<p>{tr("Вакансий в выборке:")} <strong>{data["vacancies"]}</strong> · '
        f'{tr("Проверено вручную")}: {data["reviewed"]} · {tr("Совпало по названию")}: {data["suggested"]}</p>'
        f'<p><a class="route-cta" href="{escape(self_check)}">{tr(label_for_action)}</a></p>'
        + (trial.teaser(context="market") if growth_enabled and role == "onet:" + trial.ROLE else "")
        + '</section>'
        f'<div class="market-grid"><section class="panel"><h2>{tr("Что упоминают работодатели")}</h2>'
        f'<p class="muted">{tr("Совпадения терминов, а не обязательные требования.")}</p>'
        + (f'<ul class="market-list">{observed}</ul>' if observed else f'<p>{tr("Совпадений пока нет.")}</p>')
        + f'</section><section class="panel"><h2>{tr("Зарплаты в объявлениях")}</h2>'
        f'<p class="muted">{tr("Медианы нижних и верхних границ по сопоставимым объявлениям. Не оценка всей профессии.")}</p>'
        + coverage + (f'<ul class="market-list">{salary_rows}</ul>' if salary_rows else
           f'<p>{tr("Нет сопоставимых раскрытых зарплат.")}</p>')
        + '</section></div>' + salary_sources(scope, role)
        + f'<section class="panel"><h2>{tr("Ориентиры справочников")}</h2>'
        f'<details><summary>{tr("Навыки из справочника")}</summary><ul>{standards}</ul></details>'
        + (f'<details><summary>ESCO ↔ O*NET</summary><ul>{related}</ul></details>' if related else "")
        + '</section>' + skill_trends()
        + f'<section class="panel"><h2>{tr("Примеры вакансий")}</h2><ul class="market-list">{listing}</ul></section>'
    )
