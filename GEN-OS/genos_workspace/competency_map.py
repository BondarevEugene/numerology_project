"""Read-only evidence graph. Editorial edges are distinct from source evidence."""

from contextlib import closing
from dataclasses import dataclass
from html import escape
import json
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlencode

from . import learning, material_finder, work_practice
from .i18n import current_locale, tr
from .requirement_match import APP_ID, KEY, VERSION

PATH = "/competency-map"
ROOT = Path(__file__).parent
DATA = json.loads((ROOT / "competency_map.json").read_text(encoding="utf-8"))
STYLE = (ROOT / "competency_map.css").read_text(encoding="utf-8")
EXAMPLES = {r["id"]: r for r in
            (json.loads(line) for line in (ROOT / "requirement_examples.jsonl").read_text(encoding="utf-8").splitlines())}

KINDS = ("requirement", "skill", "competency", "practice", "material", "search")
LABELS = ("Фраза вакансии", "Навыки и инструменты", "Компетенция", "Практика", "Материал", "Что искать")


@dataclass(frozen=True)
class Node:
    key: str
    kind: str
    title: str
    detail: str
    href: str = ""
    source: str = ""


@dataclass(frozen=True)
class Edge:
    start: str
    end: str
    why: str
    origin: str


def link(role="", node=""):
    args = {k: v for k, v in (("role", role), ("node", node)) if v}
    return PATH + ("?" + urlencode(args) if args else "")


def load_approved(db_path, decisions_path):
    """Admit only explicitly approved candidates from a separate review snapshot."""
    file = Path(decisions_path)
    if file.stat().st_size > 1024 * 1024:
        raise ValueError("Approved mapping file is too large")
    data = json.loads(file.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) != {"allow_internal_display", "requirements"}
            or data["allow_internal_display"] is not True or not isinstance(data["requirements"], dict)
            or not 1 <= len(data["requirements"]) <= 100):
        raise ValueError("Expected explicit permission and 1–100 reviewed requirements")
    out = {}
    address = Path(db_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(address, uri=True)) as db:
        if (db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or
                db.execute("PRAGMA user_version").fetchone()[0] != VERSION):
            raise ValueError("Expected the GEN‑OS requirement review database")
        for rid, approved in data["requirements"].items():
            if (not KEY.fullmatch(rid) or not isinstance(approved, dict) or not 1 <= len(approved) <= 10
                    or any(not isinstance(reason, str) or not 8 <= len(reason.strip()) <= 280
                           for reason in approved.values())):
                raise ValueError("Invalid approved requirement binding")
            r = db.execute("SELECT source,role,area,original_text,status FROM requirement WHERE id=?", (rid,)).fetchone()
            if not r or r[-1] != "needs_review" or r[1].removeprefix("onet:") not in DATA or not r[1].startswith("onet:"):
                raise ValueError("Requirement is not eligible for this graph")
            candidates = {sid for sid, in db.execute("SELECT skill_id FROM candidate WHERE requirement_id=?", (rid,))}
            if not approved.keys() <= candidates:
                raise ValueError("Approved skill is absent from the candidate list")
            source, role, area, text, _ = r
            bucket = out.setdefault(role.removeprefix("onet:"), [])
            if len(bucket) >= 3 or len(set(approved) | {sid for _,_,old in bucket for sid in old}) > 3:
                raise ValueError("This pilot shows up to three requirements and three distinct skills per profession")
            # The graph only uses text, source ID and application area, never a full posting.
            bucket.append((rid, {"source": source, "role": role, "area": area, "text": text}, approved))
    for bucket in out.values():
        if any(t["source"] == "synthetic" for _,t,_ in bucket) and not all(t["source"] == "synthetic" for _,t,_ in bucket):
            raise ValueError("Do not mix synthetic and real evidence within a map")
    return out


def build(role, skills, evidence=()):
    row = DATA[role]
    case = work_practice.CASES[row["practice"]]
    base = "competency"
    nodes = {}
    edges = []
    requirements = evidence or tuple((rid, EXAMPLES[rid], decisions) for rid,decisions in row["reviewed"].items())
    for rid, text, decisions in requirements:
        selected = {sid: why for sid, why in decisions.items() if sid in skills}
        if not selected or text["role"] != "onet:" + role:
            continue
        start = "requirement:" + rid
        example = text["source"] == "synthetic"
        description = ("Учебный пример формулировки, не действующая вакансия." if example else
                       "Проверенный фрагмент из разрешённой выгрузки вакансий.")
        nodes[start] = Node(start, "requirement", text["text"], description,
                            source=" · ".join(filter(None,(text["source"],text["area"]))))
        for sid, why in selected.items():
            item = skills[sid]
            nodes.setdefault(sid, Node(sid, "skill", item.name, "Навык или инструмент из справочника профессии.",
                                       source=sid))
            edges.append(Edge(start, sid, why, "Разбор GEN‑OS"))
            if not any(edge.start == sid and edge.end == base for edge in edges):
                edges.append(Edge(sid, base, "Навык помогает выполнить часть рабочего действия.", "Связь GEN‑OS"))
    if not nodes or case.role != role:
        return {}, ()
    nodes[base] = Node(base, "competency", row["competency"], row["note"], source="GEN‑OS")
    nodes["practice"] = Node("practice", "practice", case.title, "Вымышленная сверка с проверяемыми расхождениями.",
                             work_practice.link(row["practice"]), source="O*NET · " + case.task)
    edges.append(Edge(base, "practice", "Практика проверяет часть компетенции, не весь уровень.", "Учебная связь"))
    for i, item in enumerate(learning.RECOMMENDATIONS.get(row["practice"], ())):
        resource = item.resource
        lang, url = resource.source
        key = "material:" + str(i)
        nodes[key] = Node(key, "material", resource.title, item.apply, url,
                          resource.provider + " · " + tr(learning.SOURCE_LOCALES[lang]))
        edges.append(Edge(base, key, "Материал помогает подготовиться к одному из действий.", "Выбор GEN‑OS"))
    nodes["search"] = Node("search", "search", row["search"],
                           "Дополнительный материал по этому вопросу пока не проверен. Это запрос для самостоятельного поиска.")
    edges.append(Edge(base, "search", "Отдельный запрос для части задачи без подобранного материала.", "Пробел"))
    return nodes, tuple(edges)


def positions(nodes):
    layers = tuple(tuple(n for n in nodes.values() if n.kind in kinds)
                   for kinds in (("requirement",), ("skill",), ("competency",), ("practice","material","search")))
    places = {}
    for col, layer in enumerate(layers):
        for i, node in enumerate(layer):
            places[node.key] = (125 + col*250, 40 + 320 * (i + .5) / len(layer))
    return places


def title(node):
    if node.kind == "requirement":
        return escape(node.title)
    if node.kind == "skill" and current_locale() == "ru":
        return escape({"Critical Thinking": "Критическое мышление", "Monitoring": "Мониторинг",
                       "Inventory management systems": "Системы учёта запасов"}.get(node.title,node.title))
    return tr(node.title)


def board(role, nodes, edges, selected):
    xy = positions(nodes)
    paths = []
    for edge in edges:
        x1, y1 = xy[edge.start]
        x2, y2 = xy[edge.end]
        mid = (x1 + x2) / 2
        active = selected in {edge.start, edge.end}
        css = (" on" if active else "") + (" dashed" if edge.end == "search" else "")
        paths.append(f'<path class="cm-line{css}" d="M{x1:g},{y1:g} C{mid:g},{y1:g} {mid:g},{y2:g} {x2:g},{y2:g}"/>')
    cards = []
    for node in nodes.values():
        x,y=xy[node.key]
        active = ' aria-current="true"' if node.key == selected else ""
        cards.append(
            f'<a class="cm-node cm-{node.kind}" style="--x:{x/10:.1f}%;--y:{y/4:.1f}%" '
            f'href="{escape(link(role,node.key))}#map-inspector"{active}>'
            f'<small>{tr(LABELS[KINDS.index(node.kind)])}</small><strong>{title(node)}</strong></a>'
        )
    return (
        f'<p class="muted cm-hint">{tr("Выбери узел, чтобы увидеть основание связи. На телефоне карту можно листать вбок.")}</p>'
        '<div class="cm-scroll" tabindex="0" aria-label="GEN‑OS">'
        '<div class="cm-board"><svg viewBox="0 0 1000 400" preserveAspectRatio="none" aria-hidden="true">'
        + "".join(paths) + "</svg>" + "".join(cards) + "</div></div>"
    )


def render(profession, args, history=(), attempts=(), *, available=(), evidence_by_role=None):
    role = profession.key
    evidence_by_role = evidence_by_role or {}
    evidence = evidence_by_role.get(role, ())
    nodes, edges = build(role, {s.key:s for s in profession.skills}, evidence)
    if not nodes:
        return "404 Not Found", f'<p>{tr("Карта для этой профессии пока не собрана.")}</p>'
    selected = args.get("node", ["competency"])[0]
    if selected not in nodes:
        return "404 Not Found", f'<p>{tr("Этот узел карты не найден.")}</p>'
    node = nodes[selected]
    nav = " ".join(
        f'<a href="{link(key)}"{" aria-current=true" if key==role else ""}>{tr(row["title"])}</a>'
        for key,row in DATA.items() if not available or key in available
    )
    nearby = "".join(
        f'<li><strong>{title(nodes[e.start if e.end == selected else e.end])}</strong> · {tr(e.origin)}'
        f'<p>{tr(e.why)}</p></li>' for e in edges if selected in {e.start,e.end}
    )
    transfer = ""
    if node.kind == "skill":
        others = []
        for key, item in DATA.items():
            if key == role or available and key not in available:
                continue
            reviewed = tuple(a for _,_,a in evidence_by_role[key]) if key in evidence_by_role else item["reviewed"].values()
            if any(selected in skills for skills in reviewed):
                others.append(f'<li><a href="{escape(link(key,selected))}#map-inspector">{tr(item["title"])}</a></li>')
        if others:
            transfer = f'<h3>{tr("Тот же навык в другой профессии")}</h3><ul>{"".join(others)}</ul>'
    known = set(history[-1].skills) if history else set()
    candidate_skills = {n.key for n in nodes.values() if n.kind == "skill"}
    notes = (
        f'<p>{tr("Не отмечено в самооценке:")} <strong>{len(candidate_skills-known)}</strong> / {len(candidate_skills)}.</p>'
        if history else f'<p>{tr("Сначала сохрани самооценку: без неё пробелы неизвестны.")}</p>'
    )
    if any(a.case == work_practice.PREFIX + DATA[role]["practice"] for a in attempts):
        notes += f'<p>{tr("Практика сохранена. Это не означает, что компетенция подтверждена.")}</p>'
    elif history and candidate_skills - known:
        href = work_practice.link(DATA[role]["practice"])
        notes += f'<p><a class="cm-inspect-link" href="{href}">{tr("Начать с рабочей сверки")} ↗</a></p>'
    cta = (f'<p><a class="cm-inspect-link" href="{escape(node.href)}">'
           f'{tr("Открыть практику" if node.kind=="practice" else "Открыть материал")} ↗</a></p>' if node.href else "")
    if node.kind == "skill":
        cta += material_finder.link(role=role, skill=selected)
    status = f'<p class="muted">{escape(node.source)}</p>' if node.source else ""
    warning = ("Проверенные фрагменты вакансий. Связи GEN‑OS не являются официальным соответствием или оценкой спроса."
               if evidence and all(t["source"]!="synthetic" for _,t,_ in evidence)
               else "Учебные примеры. Связи GEN‑OS не являются официальным соответствием справочников или оценкой спроса.")
    return "200 OK", (
        '<section class="panel cm-intro"><p class="eyebrow">GEN–OS / EVIDENCE MAP</p>'
        f'<h1>{tr("Карта требований и компетенций")}</h1><p>{tr(DATA[role]["title"])}</p>'
        f'<p class="muted">{tr(warning)}</p>'
        f'<nav class="cm-roles">{nav}</nav></section>'
        + board(role, nodes, edges, selected)
        + f'<section id="map-inspector" class="panel cm-inspector"><p class="eyebrow">{tr(LABELS[KINDS.index(node.kind)])}</p>'
        f'<h2>{title(node)}</h2><p>{tr(node.detail)}</p>{status}{cta}'
        f'<h3>{tr("Почему узлы связаны")}</h3><ul>{nearby}</ul>{transfer}</section>'
        f'<section class="panel cm-inspector"><h2>{tr("Что это меняет в твоём маршруте")}</h2>{notes}'
        f'<p><a href="/?{urlencode({"role":role})}#baseline">{tr("Сверить свои навыки")}</a> · '
        f'<a href="/growth?{urlencode({"role":role})}">{tr("Открыть план развития")}</a> · '
        f'<a href="{learning.PATH}?topic=mind">{tr("Открыть библиотеку развития")}</a></p></section>'
    )


def args(raw):
    rows = parse_qs(raw[:2048], max_num_fields=4)
    if any(len(v) != 1 for v in rows.values()):
        raise ValueError("Duplicate graph arguments")
    return rows
