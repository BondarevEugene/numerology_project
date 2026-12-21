"""Editorial links to outside learning, never a source of course completions."""

import json
import re
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from .i18n import LANGUAGES, current_locale, tr

KEY = re.compile(r"[a-z0-9-]{1,60}")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}")
STAGES = {"start": "С чего начать", "deeper": "Глубже в тему", "practice": "Ещё практика"}
KINDS = {"guide": "Руководство", "lesson": "Раздел курса", "course": "Курс",
         "chapter": "Глава книги", "video": "Видео", "method": "Методика"}
PATH = "/learning"
ROOT = Path(__file__).parent
TOPICS = {"mind": "Мышление и профессия", "people": "Отношения и сотрудничество",
          "body": "Движение и привычки"}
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
            language = "en" if "en" in self.links else next(iter(self.links))
        return language, self.links[language]


@dataclass(frozen=True)
class Recommendation:
    resource: Resource
    skill: str
    apply: str


@dataclass(frozen=True)
class SkillMaterial:
    key: str
    stage: str


@dataclass(frozen=True)
class SkillLink:
    title: str
    practice: str | None
    topic: str
    materials: tuple[SkillMaterial, ...]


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


def _resources(data):
    resources = {}
    for key, row in data.items():
        if (not KEY.fullmatch(key) or not isinstance(row, dict)
                or set(row) != {"provider", "kind", "title", "links"}
                or not isinstance(row["kind"], str) or row["kind"] not in KINDS):
            raise ValueError("Invalid learning resource")
        sources = row["links"]
        if not isinstance(sources, dict) or not sources or not sources.keys() <= LANGUAGES.keys():
            raise ValueError("Expected at least one known source language")
        resources[key] = Resource(_text(row["provider"]), row["kind"], _text(row["title"]),
                                  {lang: _url(url) for lang, url in sources.items()})
    return resources


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"resources", "practices"}:
        raise ValueError("Invalid learning catalogue")
    if not all(isinstance(data[k], dict) for k in data):
        raise ValueError("Expected resource and practice objects")
    resources = _resources(data["resources"])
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


def load_library(path, resources):
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) != {"version", "entries"}
            or type(data["version"]) is not int or data["version"] != 1
            or not isinstance(data["entries"], dict) or not data["entries"]):
        raise ValueError("Invalid learning library")
    library = {}
    for key, row in data["entries"].items():
        if (key not in resources or not isinstance(row, dict)
                or set(row) != {"topic", "skill", "apply"}
                or not isinstance(row["topic"], str) or row["topic"] not in TOPICS):
            raise ValueError("Unknown resource or direction")
        library[key] = (row["topic"], Recommendation(resources[key], _text(row["skill"]), _text(row["apply"])))
    return library


def load_skill_links(path, library):
    """A resource has one catalogue entry and can be reused across several skills."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) != {"version", "skills"}
            or type(data["version"]) is not int or data["version"] != 1
            or not isinstance(data["skills"], dict)):
        raise ValueError("Invalid skill link manifest")
    linked = {}
    for key, row in data["skills"].items():
        if (not KEY.fullmatch(key) or not isinstance(row, dict)
                or set(row) != {"title", "practice", "materials"}):
            raise ValueError("Invalid skill link definition")
        practice, materials = row["practice"], row["materials"]
        if practice is not None and (not isinstance(practice, str) or not KEY.fullmatch(practice)):
            raise ValueError("Invalid skill practice reference")
        if not isinstance(materials, list) or not 1 <= len(materials) <= 6:
            raise ValueError("Expected one to six resources")
        used, topics, links = set(), set(), []
        for i, material in enumerate(materials):
            if not isinstance(material, dict) or set(material) != {"resource", "stage"}:
                raise ValueError("Invalid skill material")
            rid, stage = material["resource"], material["stage"]
            if (not isinstance(rid, str) or rid not in library or rid in used
                    or not isinstance(stage, str) or stage not in STAGES or (stage == "start") != (i == 0)):
                raise ValueError("Invalid resource or learning stage")
            used.add(rid)
            topics.add(library[rid][0])
            links.append(SkillMaterial(rid, stage))
        if len(topics) != 1:
            raise ValueError("Materials must be in one direction")
        linked[key] = SkillLink(_text(row["title"]), practice, topics.pop(), tuple(links))
    return linked


CATALOG = ROOT / "learning.json"
RECOMMENDATIONS = load(CATALOG)
LIBRARY = load_library(ROOT / "learning_library.json", _resources(json.loads(CATALOG.read_text(encoding="utf-8"))["resources"]))


SKILL_LINKS = load_skill_links(ROOT / "learning_skills.json", LIBRARY)


def skill_url(key):
    return PATH + "?" + urlencode({"skill": key})


def practice_link(link):
    if link.practice is None:
        return f'<p>{tr("Для этого навыка оставлено только чтение: проверенной практики пока нет.")}</p>'
    return (f'<a class="lc-back" href="/learning/skill?{urlencode({"skill": link.practice})}">'
            f'{tr("К упражнению")} →</a>')


def catalogue(raw_query, *, chapter_entry="", finder_entry=""):
    args = parse_qs(raw_query[:2048], keep_blank_values=True, max_num_fields=8)
    topics = args.get("topic", [""])
    if len(topics) != 1 or (topics[0] and topics[0] not in TOPICS):
        raise ValueError("Unknown learning direction")
    skill = args.get("skill", [""])
    if len(skill) != 1 or (skill[0] and skill[0] not in SKILL_LINKS):
        raise ValueError("Unknown learning skill")
    link = SKILL_LINKS.get(skill[0])
    if link and topics[0] and topics[0] != link.topic:
        raise ValueError("Incompatible skill direction")
    topic = topics[0] or (link.topic if link else "")
    options = {"": "Все направления", **TOPICS}
    filters = "".join(
        f'<a href="{PATH + ("?" + urlencode({"topic": key}) if key else "")}"'
        + (' aria-current="page"' if key == topic else "") + f'>{tr(label)}</a>'
        for key, label in options.items()
    )
    skill_nav = "".join(
        f'<a href="{escape(skill_url(key))}"'
        + (' aria-current="page"' if key == skill[0] else "") + f'>{tr(entry.title)}</a>'
        for key, entry in SKILL_LINKS.items() if not topic or entry.topic == topic
    )
    picked = [(transition.key, transition.stage) for transition in link.materials] if link else [
        (key, "") for key, (direction, _) in LIBRARY.items() if not topic or direction == topic
    ]
    # A triggered skill preserves editorial order. General browsing favors the requested language.
    if not link:
        picked.sort(key=lambda row: current_locale() not in LIBRARY[row[0]][1].resource.links)
    cards = []
    for index, (key, stage) in enumerate(picked, 1):
        direction, item = LIBRARY[key]
        resource = item.resource
        language, url = resource.source
        cards.append(
            f'<article class="gl-card"><span class="gl-stamp" aria-hidden="true">{index:02}</span>'
            f'<p class="eyebrow gl-kind">{tr(STAGES[stage] if stage else TOPICS[direction])} · {tr(KINDS[resource.kind])}</p>'
            f'<h2>{tr(resource.title)}</h2><p class="muted">{escape(resource.provider)} · {tr(SOURCE_LOCALES[language])}</p>'
            f'<p><strong>{tr("Зачем это тебе")}:</strong> {tr(item.skill)}</p>'
            f'<p><strong>{tr("Что попробовать")}:</strong> {tr(item.apply)}</p>'
            f'<a href="{escape(url)}" hreflang="{language}" target="_blank" rel="noopener noreferrer">'
            f'{tr("Открыть материал")} ↗</a></article>'
        )
    body = "".join(cards) or f'<p>{tr("Для этого направления материалы пока не подобраны.")}</p>'
    hero = (f'<h1>{tr(link.title)}</h1><p class="muted">{tr("Материалы по навыку")}</p>' + practice_link(link)
            if link else f'<h1>{tr("Библиотека развития")}</h1>')
    return (
        '<section class="panel gl-hero"><p class="eyebrow">GEN–OS / KNOWLEDGE</p>'
        f'{hero}'
        f'<p class="muted">{tr("Выбирай, что попробовать дальше. Материалы остаются у авторов; переход по ссылке не меняет твой прогресс.")}</p></section>'
        f'{finder_entry}<nav class="gl-filters" aria-label="{tr("Все направления")}">{filters}</nav>'
        + (f'<nav class="gl-filters gl-skills" aria-label="{tr("Навыки")}">{skill_nav}</nav>' if skill_nav else "")
        + (chapter_entry if topic in ("", "people") and not link else "")
        + f'<div class="gl-grid">{body}</div>'
    )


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
        + "".join(rows) + f'<p><a href="{PATH}">{tr("Открыть библиотеку развития")} →</a></p></section>'
    )
