"""Curated reference links, not imported statistics or ranking inputs."""

from html import escape
from urllib.parse import quote

from .i18n import tr

WORK_STAT = "https://www.work.ua/stat/"
ROBOTA_STAT = "https://prozora.robota.ua/salary/ukraine/all-positions/all-rubrics"
LINKEDIN_TRENDS = "https://news.linkedin.com/2026/Skills-on-the-rise-2026"
LINKEDIN_EUROPE = "https://www.linkedin.com/pulse/linkedin-skills-rise-2026-fastest-growing-europe-5f4je"

# These are reviewed links to the provider's closest named report, not
# equivalences between their job-title categories and O*NET occupations.
KYIV_ROLES = {
    "onet:13-2011.00": ("Бухгалтер", "бухгалтер", "accountant"),
    "onet:27-1024.00": ("Графический дизайнер", "графічний+дизайнер", "graphic-designer"),
}


def source_card(name, address, detail, title):
    return (
        '<li class="market-source-card">'
        f'<strong>{escape(name)}</strong><p>{tr(detail)}</p>'
        f'<a href="{escape(address, quote=True)}" target="_blank" rel="noopener noreferrer">'
        f'{tr(title)} <span aria-hidden="true">↗</span></a></li>'
    )


def salary_sources(scope, role=""):
    if scope not in {"UA", "UA-30"}:
        return ""
    match = KYIV_ROLES.get(role)
    if match:
        title, work_slug, robota_slug = match
        work = "https://www.work.ua/salary-kyiv-" + quote(work_slug, safe="") + "/"
        robota = f"https://prozora.robota.ua/salary/kyiv/{robota_slug}/all-rubrics"
        subject = f'{tr(title)} · {tr("Киев")}'
        categories = tr("Тема сводок на площадках:")
    else:
        work, robota = WORK_STAT, ROBOTA_STAT
        subject = tr("Украина · выберите профессию и город на сайте источника")
        categories = tr("Общие сводки:")
    return (
        '<section class="panel market-sources" aria-labelledby="salary-sources-title">'
        f'<p class="eyebrow">MARKET / UKRAINE</p><h2 id="salary-sources-title">{tr("Зарплатные ориентиры")}</h2>'
        f'<p>{categories} <strong>{subject}</strong></p>'
        '<ul class="market-source-cards">'
        + source_card("Work.ua", work, "Медиана по вакансиям за 3 месяца.", "Открыть Work.ua")
        + source_card("robota.ua", robota, "Медиана по вакансиям за 30 дней. Смотрите предложения работодателей, не ожидания кандидатов.",
                      "Открыть robota.ua")
        + '</ul>'
        f'<p class="muted">{tr("На сайтах источников видны объём выборки и дата. Мы не складываем выборки и не усредняем медианы.")}</p>'
        f'<p class="muted">{tr("Периоды этих отчётов не зависят от дат выборки GEN‑OS.")}</p></section>'
    )


def skill_trends():
    return (
        '<section class="panel market-sources" aria-labelledby="skill-trends-title">'
        f'<p class="eyebrow">MARKET / SKILLS</p><h2 id="skill-trends-title">{tr("Тренды навыков")}</h2>'
        f'<p>{tr("Публичные отчёты LinkedIn показывают растущие навыки на своих рынках. Это не требования украинских работодателей и не часть оценки навыков GEN‑OS.")}</p>'
        '<ul class="market-source-cards">'
        + source_card("LinkedIn", LINKEDIN_TRENDS, "2026 · 12 рынков", "Открыть международный обзор")
        + source_card("LinkedIn", LINKEDIN_EUROPE, "2026 · Европа", "Открыть европейский обзор")
        + '</ul></section>'
    )
