"""Editorial links to outside learning, never a source of course completions."""

import json
import re
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .i18n import LANGUAGES, current_locale, tr

KEY = re.compile(r"[a-z0-9-]{1,60}")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}")
KINDS = {"guide": "Руководство", "lesson": "Раздел курса", "course": "Курс"}
SOURCE_LOCALES = {"ru": "На русском", "uk": "На украинском", "en": "На английском"}


@dataclass(frozen=True)
class Resource:
    provider: str
    kind: str
    title: str
    links: dict[str, str]

    @property
    def source(self):
        # Display the actual language of the resource, not the interface language.
        language = current_locale()
        if language not in self.links:
            language = "en"
        return language, self.links[language]


@dataclass(frozen=True)
class Recommendation:
    resource: Resource
    skill: str
    apply: str


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 360:
        raise ValueError("Invalid catalogue text")
    return value


def _url(value):
    if (not isinstance(value, str) or len(value) > 1024
            or any(ord(c) <= 32 or ord(c) >= 127 or c == "\\" for c in value)):
        raise ValueError("Invalid catalogue URL")
    parts = urlsplit(value)
    if parts.scheme != "https" or not HOST.fullmatch(parts.netloc) or not parts.path.startswith("/"):
        raise ValueError("Expected a public HTTPS publisher URL")
    return value


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"resources", "practices"}:
        raise ValueError("Invalid learning catalogue")
    if not all(isinstance(data[k], dict) for k in data):
        raise ValueError("Expected resource and practice objects")
    resources = {}
    for key, row in data["resources"].items():
        if (not KEY.fullmatch(key) or not isinstance(row, dict)
                or set(row) != {"provider", "kind", "title", "links"}
                or not isinstance(row["kind"], str) or row["kind"] not in KINDS):
            raise ValueError("Invalid learning resource")
        sources = row["links"]
        if not isinstance(sources, dict) or "en" not in sources or not sources.keys() <= LANGUAGES.keys():
            raise ValueError("Expected known source languages and an English fallback")
        resources[key] = Resource(_text(row["provider"]), row["kind"], _text(row["title"]),
                                  {lang: _url(url) for lang, url in sources.items()})
    result = {}
    for case, rows in data["practices"].items():
        if not KEY.fullmatch(case) or not isinstance(rows, list) or not 1 <= len(rows) <= 3:
            raise ValueError("Expected one to three resources for a practice")
        recommendations = []
        used = set()
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {"resource", "skill", "apply"}
                    or not isinstance(row["resource"], str) or row["resource"] not in resources
                    or row["resource"] in used):
                raise ValueError("Invalid practice recommendation")
            used.add(row["resource"])
            recommendations.append(Recommendation(resources[row["resource"]], _text(row["skill"]),
                                                  _text(row["apply"])))
        result[case] = tuple(recommendations)
    return result


RECOMMENDATIONS = load(Path(__file__).with_name("learning.json"))


def panel(case, *, heading="Что посмотреть перед заданием"):
    recommendations = RECOMMENDATIONS.get(case, ())
    if not recommendations:
        return ""
    rows = []
    for item in recommendations:
        resource = item.resource
        language, url = resource.source
        rows.append(
            '<article class="learning-source">'
            f'<p class="learning-meta">{escape(resource.provider)} · {tr(KINDS[resource.kind])} · '
            f'{tr(SOURCE_LOCALES[language])}</p>'
            f'<h3>{tr(resource.title)}</h3><p>{tr(item.skill)}</p>'
            f'<p><strong>{tr("В этой практике:")}</strong> {tr(item.apply)}</p>'
            f'<a href="{escape(url)}" hreflang="{language}" target="_blank" rel="noopener noreferrer" '
            f'aria-label="{tr("Открыть во внешней вкладке")}: {tr(resource.title)}">'
            f'{tr("Открыть материал")} <span aria-hidden="true">↗</span></a></article>'
        )
    return (
        '<section class="learning-panel" id="study-for-practice" aria-labelledby="learning-heading">'
        f'<p class="eyebrow">{tr("УЧЁБА → ПРАКТИКА")}</p><h2 id="learning-heading">{tr(heading)}</h2>'
        f'<p class="muted">{tr("Материалы необязательны. В прогресс засчитывается сохранённая работа, а не переход по ссылке.")}</p>'
        + "".join(rows) + '</section>'
    )
