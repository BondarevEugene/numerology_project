"""Local, explainable discovery over reviewed learning metadata, without scraping."""

from collections import defaultdict
import json
from dataclasses import dataclass
from html import escape
from pathlib import Path
from re import compile
from unicodedata import normalize
from urllib.parse import parse_qs, urlencode

from . import learning
from .i18n import MESSAGES, current_locale, tr, translate
from .requirement_match import NEGATION, STOP, words

PATH = "/learning/find"
MAX_MATCHES = 3
FILLER = set("what which work learn material course guide able can from this that these "
             "как что или это для нужно найти изучить материал курс навчитися матеріал "
             "вміти потрібно знайти який які який".split())
CONTROL = compile(r"[\x00-\x1f\x7f]")
MAX_EXPORT = 4 * 1024 * 1024
PATTERN_WORD = compile(r"[^\W_]+(?:[+#]+)?\*?")
PATTERN = compile(r"[^\s*]+\*?(?: [^\s*]+\*?){0,7}")


@dataclass(frozen=True)
class Rule:
    actions: tuple[tuple[str, ...], ...]
    targets: tuple[tuple[str, ...], ...]
    exclude: tuple[tuple[str, ...], ...]
    context: tuple[tuple[str, ...], ...]


def _rule(data):
    if not isinstance(data, dict) or set(data) != set(Rule.__annotations__):
        raise ValueError("Expected actions, targets, exclude and context")
    parsed = {}
    for key, raw in data.items():
        if (not isinstance(raw, list) or len(raw) > 48 or
                not raw and key in {"actions", "targets"}):
            raise ValueError("Invalid search rule group")
        items = []
        for pattern in raw:
            if not isinstance(pattern, str) or len(pattern) > 140:
                raise ValueError("Invalid search pattern")
            pattern = normalize("NFKC", pattern).casefold()
            parts = pattern.split(" ")
            if (not PATTERN.fullmatch(pattern)
                    or any(not PATTERN_WORD.fullmatch(p) or (p.endswith("*") and len(p) < 4) for p in parts)):
                raise ValueError("Invalid phrase or prefix")
            items.append(tuple(parts))
        if len(set(items)) != len(items):
            raise ValueError("Duplicate search pattern")
        parsed[key] = tuple(items)
    return Rule(**parsed)


def _span(source, patterns):
    best = ()
    for parts in patterns:
        for start in range(len(source) - len(parts) + 1):
            segment = source[start:start+len(parts)]
            if all(actual.startswith(key[:-1]) if key.endswith("*") else actual == key
                   for actual, key in zip(segment, parts)):
                if (len(segment), sum(map(len, segment))) > (len(best), sum(map(len, best))):
                    best = segment
                break
    return best


@dataclass(frozen=True)
class Entry:
    key: str
    resource: learning.Resource
    skill: str
    use: str
    depth: str
    tags: tuple[str, ...] = ()
    rule: Rule | None = None


@dataclass(frozen=True)
class Finding:
    entry: Entry
    shared: tuple[str, ...]
    editorial: bool = False
    exact_title: bool = False


def _terms(text):
    return tuple(dict.fromkeys(word for word in words(normalize("NFKC", text))
                               if len(word) >= 3 and word not in STOP and word not in FILLER))


def _messages(text):
    return text, *MESSAGES.get(text, {}).values()


def _identity(resource):
    return frozenset(url.rstrip("/") for url in resource.links.values())


class Index:
    def __init__(self, entries, reviewed=None):
        self.entries = {entry.key: entry for entry in entries}
        if len(entries) != len(self.entries):
            raise ValueError("Duplicate learning resource ID")
        self.reviewed = reviewed or {}
        self.titles = defaultdict(set)
        self.object_words = defaultdict(set)
        self.object_prefixes = defaultdict(set)
        self.prefix_lengths = set()
        seen = set()
        for entry in entries:
            links = _identity(entry.resource)
            if links & seen:
                raise ValueError("Duplicate publisher link")
            seen.update(links)
            for title in _messages(entry.resource.title):
                self.titles[words(title)].add(entry.key)
            if entry.rule:
                for phrase in entry.rule.targets:
                    head = phrase[0]
                    if head.endswith("*"):
                        self.object_prefixes[head[:-1]].add(entry.key)
                        self.prefix_lengths.add(len(head) - 1)
                    else:
                        self.object_words[head].add(entry.key)

    def _candidates(self, query, exact):
        keys = set(exact)
        for term in set(query):
            keys.update(self.object_words.get(term, ()))
            for size in self.prefix_lengths:
                if size <= len(term):
                    keys.update(self.object_prefixes.get(term[:size], ()))
        return keys

    def search(self, skill, context="", *, reference=""):
        query = words(skill)
        if NEGATION.search(" ".join(query)) or not query:
            return ()
        scope = words(context)
        permitted = tuple(dict.fromkeys(self.reviewed.get(reference, ())))
        results = [Finding(self.entries[key], (), True) for key in permitted]
        if len(results) >= MAX_MATCHES or len(_terms(skill)) < 2:
            return tuple(results[:MAX_MATCHES])
        ranked = []
        exact_titles = self.titles.get(query, ())
        for key in self._candidates(query, exact_titles) - set(permitted):
            entry = self.entries[key]
            rule = entry.rule
            if rule and _span(query, rule.exclude):
                continue
            exact = key in exact_titles
            action = _span(query, rule.actions) if rule else ()
            target = _span(query, rule.targets) if rule else ()
            if not (exact or action and target):
                continue
            if action == target and len(target) == 1 and not exact:
                continue
            context_hit = bool(rule and (_span(query, rule.context) or _span(scope, rule.context)))
            evidence = tuple(dict.fromkeys((" ".join(action), " ".join(target)))) if action and target else ()
            rank = (exact, len(target), len(action), context_hit,
                    entry.depth == "section", current_locale() in entry.resource.links)
            ranked.append((rank, key, Finding(entry, evidence, exact_title=exact and not evidence)))
        ranked.sort(key=lambda row: (*(-value for value in row[0]), row[1]))
        results.extend(finding for _, _, finding in ranked)
        return tuple(results[:MAX_MATCHES])


def load_export(path):
    """Accept reviewed metadata from an operator-supplied export; never fetch payloads."""
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_EXPORT + 1)
    if len(raw) > MAX_EXPORT:
        raise ValueError("Material export is too large")
    data = json.loads(raw)
    if (not isinstance(data, dict) or set(data) != {"version", "entries"}
            or type(data["version"]) is not int or data["version"] not in (1, 2)
            or not isinstance(data["entries"], list) or len(data["entries"]) > 5000):
        raise ValueError("Invalid material export")
    result = []
    fields = {"key", "resource", "skill", "apply", "depth", "tags"}
    if data["version"] == 2:
        fields.add("match")
    for row in data["entries"]:
        if (not isinstance(row, dict) or set(row) != fields
                or not isinstance(row["key"], str) or not learning.KEY.fullmatch(row["key"])
                or row["depth"] not in ("section", "overview") or not isinstance(row["tags"], list)
                or len(row["tags"]) > 12):
            raise ValueError("Invalid material export entry")
        key = row["key"]
        resource = learning._resources({key: row["resource"]})[key]
        result.append(Entry(key, resource, learning._text(row["skill"]), learning._text(row["apply"]),
                            row["depth"], tuple(learning._text(tag) for tag in row["tags"]),
                            _rule(row["match"]) if "match" in row else None))
    return tuple(result)


def default_index(extra=()):
    data = json.loads(Path(__file__).with_name("material_match_rules.json").read_text(encoding="utf-8"))
    if set(data) != {"version", "rules"} or data["version"] != 1 or not data["rules"].keys() <= learning.LIBRARY.keys():
        raise ValueError("Invalid built-in learning match rules")
    rules = {key: _rule(row) for key, row in data["rules"].items()}
    # Existing editorial library stays the single source for the checked resources.
    entries = [
        Entry(key, item.resource, item.skill, item.apply,
              "section" if item.resource.kind in {"lesson", "chapter", "video"} else "overview",
              rule=rules.get(key))
        for key, (_, item) in learning.LIBRARY.items()
    ]
    reviewed = {key: tuple(m.key for m in link.materials) for key, link in learning.SKILL_LINKS.items()}
    # Preserve the evidence when a requirements-map node already points to a reviewed practice.
    resource_keys = {entry.resource.source[1]: entry.key for entry in entries}
    reviewed.update({"case:" + key: tuple(resource_keys[item.resource.source[1]] for item in items
                                         if item.resource.source[1] in resource_keys)
                     for key, items in learning.RECOMMENDATIONS.items()})
    return Index(tuple(entries) + tuple(extra), reviewed)


def url(*, role="", skill="", q="", context="", lab=""):
    params = {k: v for k, v in (("role", role), ("skill", skill), ("q", q), ("context", context), ("lab", lab)) if v}
    return PATH + ("?" + urlencode(params) if params else "")


def link(**kwargs):
    return (f'<p><a class="find-link lc-back" href="{escape(url(**kwargs))}">'
            f'{tr("Найти материалы по навыку")} →</a></p>')


def _params(raw):
    if len(raw) > 8192:
        raise ValueError("Search URL too long")
    values = parse_qs(raw, keep_blank_values=True, max_num_fields=6)
    limits = {"role": 120, "skill": 200, "q": 240, "context": 140, "lab": 60, "lang": 8}
    if any(k not in limits or len(v) != 1 or len(v[0]) > limits[k] or CONTROL.search(v[0])
           for k, v in values.items()):
        raise ValueError("Invalid search arguments")
    return {k: v[0].strip() for k, v in values.items()}


def render(index, catalog, reference, raw):
    args = _params(raw)
    role, skill_key, lab = (args.get(key, "") for key in ("role", "skill", "lab"))
    query, context = args.get("q", ""), args.get("context", "")
    if (skill_key and not role) or (lab and (role or skill_key or query or context)) or (skill_key and query):
        raise ValueError("Invalid search scope")
    scope = ""
    refs = ""
    if role:
        profession = (reference.esco_profession(role, current_locale()) if reference and role.startswith("esco:")
                      else catalog.get(role))
        if not profession:
            return "404 Not Found", f'<p>{tr("Профессия не найдена.")}</p>'
        if skill_key:
            skill = next((item for item in profession.skills if item.key == skill_key), None)
            if not skill:
                return "404 Not Found", f'<p>{tr("Навык не найден.")}</p>'
            query = skill.name
            from .work_practice import CASES
            key = next((key for key, case in CASES.items() if case.role == role and case.skill == skill_key), "")
            refs = "case:" + key if key else ""
        context = profession.title
        scope = (f'<p class="muted">{escape(context)} · '
                 f'{tr("Справочник профессий")}: {"ESCO" if role.startswith("esco:") else "O*NET"}</p>')
    elif lab:
        if lab not in learning.SKILL_LINKS:
            return "404 Not Found", f'<p>{tr("Навык не найден.")}</p>'
        query = translate(learning.SKILL_LINKS[lab].title)
        refs = lab
        scope = f'<p class="muted">{tr("Навык из библиотеки GEN-OS")}</p>'
    form = (
        f'<form class="find-form" method="get" action="{PATH}">'
        f'<input type="hidden" name="lang" value="{current_locale()}">'
        + (f'<input type="hidden" name="role" value="{escape(role)}">' if role else "")
        + f'<label>{tr("Навык или рабочая задача")}<input name="q" maxlength="240" '
        f'value="{escape(query)}" required></label>'
        + ("" if role else f'<label>{tr("Сфера применения (необязательно)")}'
           f'<input name="context" maxlength="140" value="{escape(context)}"></label>')
        + f'<button class="lc-action" type="submit">{tr("Найти")}</button></form>'
    )
    found = index.search(query, context, reference=refs) if query else ()
    cards = []
    for item in found:
        entry = item.entry
        resource = entry.resource
        language, href = resource.source
        kind = tr(learning.KINDS[resource.kind])
        tag = ("Подобрано редактором" if item.editorial else
               "Точное название из каталога" if item.exact_title else "Совпало по задаче и предмету")
        depth = "Конкретный раздел" if entry.depth == "section" else "Общий материал"
        reason = (f'<div class="find-evidence"><span>{tr("В запросе опознаны")}</span>'
                  + "".join(f'<strong>{escape(phrase)}</strong>' for phrase in item.shared) + '</div>'
                  if item.shared else "")
        cards.append(
            f'<article class="find-result" data-resource="{escape(entry.key)}">'
            f'<p class="eyebrow">{tr(tag)} · {tr(depth)}</p><h2>{tr(resource.title)}</h2>'
            f'<p class="muted">{escape(resource.provider)} · {kind} · {tr(learning.SOURCE_LOCALES[language])}</p>'
            f'{reason}<p>{tr(entry.use)}</p>'
            f'<a href="{escape(href)}" target="_blank" hreflang="{language}" rel="noopener noreferrer">'
            f'{tr("Открыть у источника")} ↗</a></article>'
        )
    gap = ""
    if query and not found:
        suggested = " ".join(part for part in (query, context, translate("учебное руководство или практика")) if part)
        gap = (f'<div class="find-gap"><h2>{tr("Подходящего материала пока нет")}</h2>'
               f'<p>{tr("В проверенных источниках нет достаточно близкого совпадения. Это не значит, что материала нигде нет.")}</p>'
               f'<p>{tr("Одинаковые слова могут означать разные задачи. Уточни, с чем работаешь и что хочешь сделать.")}</p>'
               f'<label>{tr("Запрос для самостоятельного поиска")}<textarea readonly rows="2">'
               f'{escape(suggested)}</textarea></label></div>')
    return "200 OK", (
        '<section class="panel find-panel"><p class="eyebrow">GEN–OS / LEARNING FINDER</p>'
        f'<h1>{tr("Найти учебный материал")}</h1>{scope}'
        f'<p class="muted">{tr("Поиск по проверенному каталогу, не по всему интернету. Результат не подтверждает навык.")}</p>'
        f'{form}<div class="find-results">{"".join(cards)}{gap}</div>'
        f'<p><a href="/learning">← {tr("Библиотека развития")}</a></p></section>'
    )
