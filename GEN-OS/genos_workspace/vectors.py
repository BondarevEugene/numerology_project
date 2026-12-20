"""Choose and render a small directed development graph, not a competence score."""

from dataclasses import dataclass
from html import escape
from itertools import product
import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlencode

from .catalog import Skill
from .i18n import tr

MODES = {"balance": "Баланс навыков", "market": "Спрос в вакансиях", "practice": "Больше практики"}
WEIGHTS = {
    # Market signal, ESCO essential, prepared method, joint practice.
    "balance": (50, 20, 12, 12),
    "market": (100, 10, 4, 0),
    "practice": (24, 14, 42, 38),
}
ESCO_LANES = {
    "esco:skill:ccd0a1d9-afda-43d9-b901-96344886e14d": "hard",  # Python
    "esco:skill:598de5b0-5b58-4ea7-8058-a4bc4d18c742": "hard",  # SQL
    "esco:skill:a17286c5-238d-4f0b-bc24-29e9121345de": "soft",  # Listen actively
    "esco:skill:60c78287-22eb-4103-9c8c-28deaa460da0": "soft",  # Work in teams
}
LANES = ("hard", "soft")
LANE_TITLE = {"hard": "Hard skills", "soft": "Soft skills"}


def lane(skill):
    if skill.key.startswith("onet:tool:"):
        return "hard"
    if skill.key.startswith("onet:skill:"):
        code = skill.key.removeprefix("onet:skill:")
        if code.startswith("2.B.3.") or code in {"2.A.1.e", "2.A.1.f"}:
            return "hard"
        if code.startswith("2.B.1.") or code in {"2.A.1.b", "2.A.1.c", "2.A.1.d"}:
            return "soft"
    return ESCO_LANES.get(skill.key)


@dataclass(frozen=True)
class JointPractice:
    title: str
    activity: str


def load_pairs(path):
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or len(rows) > 600:
        raise ValueError("Invalid cross-skill practice registry")
    pairs = {}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"hard", "soft", "title", "activity"}
                or any(not isinstance(row[k], str) or not 1 <= len(row[k].strip()) <= 420
                       for k in ("title", "activity"))
                or any(not isinstance(row[k], list) or not 1 <= len(row[k]) <= 12 for k in LANES)):
            raise ValueError("Invalid cross-skill practice")
        for group in LANES:
            for skill in row[group]:
                if not isinstance(skill, str) or len(skill) > 150 or lane(Skill(skill, "", "")) != group:
                    raise ValueError("Incorrect skill lane in cross-skill practice")
        for ids in product(row["hard"], row["soft"]):
            if ids in pairs:
                raise ValueError("Duplicate cross-skill practice")
            pairs[ids] = JointPractice(row["title"], row["activity"])
    return pairs


PAIRS = load_pairs(Path(__file__).with_name("vector_pairs.json"))


@dataclass(frozen=True)
class Cycle:
    hard: Skill | None
    soft: Skill | None
    joint: JointPractice | None

    def nodes(self):
        return tuple((k, skill) for k in LANES if (skill := getattr(self, k)) is not None)


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    relation: Literal["proposal", "joint-practice", "review", "target"]


@dataclass(frozen=True)
class Vector:
    mode: str
    cycles: tuple[Cycle, ...]
    edges: tuple[Edge, ...]
    unclassified: int
    hard_marked: int
    soft_marked: int


def selected_mode(mode, advertisements):
    return mode if mode in MODES and (mode != "market" or advertisements > 0) else "balance"


def _network(cycles):
    edges = []
    tail = "baseline"
    for i, cycle in enumerate(cycles, 1):
        destination = f"practice-{i}" if cycle.joint else f"checkpoint-{i}"
        for group, _ in cycle.nodes():
            node = f"{group}-{i}"
            edges.extend((Edge(tail, node, "proposal"),
                          Edge(node, destination, "joint-practice" if cycle.joint else "review")))
        tail = destination
    if cycles:
        edges.append(Edge(tail, "target", "target"))
    return tuple(edges)


def build(missing, known, mentions, advertisements, focus, methods, mode="balance"):
    mode = selected_mode(mode, advertisements)
    demand_w, essential_w, material_w, joint_w = WEIGHTS[mode]
    by_lane = {k: tuple(skill for skill in missing if lane(skill) == k) for k in LANES}
    # Use scaled integers so equal evidence is ordered by stable taxonomy ID, not UI language.
    scores = {}
    for skills in by_lane.values():
        for skill in skills:
            count = min(max(mentions.get(skill.key, 0), 0), advertisements)
            scores[skill.key] = (100 * demand_w * count // max(advertisements, 1)
                                 + 100 * essential_w * int(skill.kind == "essential")
                                 + 100 * material_w * int(skill.key in methods))
    def ids(pair):
        return tuple(skill.key if skill else "" for skill in pair)

    def pair_score(pair):
        return sum(scores[skill.key] for skill in pair if skill) + 100 * joint_w * int(ids(pair) in PAIRS)

    # The second cycle may have one lane exhausted. Rank all valid shapes once,
    # then combine compatible pairs. Maximise total value across both cycles,
    # breaking ties in favour of the stronger first cycle and stable IDs.
    ranked = {}
    for shape in (LANES, ("hard",), ("soft",)):
        if any(not by_lane[k] for k in shape):
            continue
        packed = [(pair_score(pair), ids(pair), pair) for pair in product(
            *(by_lane[k] if k in shape else (None,) for k in LANES)
        )]
        ranked[shape] = sorted(packed, key=lambda row: (-row[0], row[1]))
    start_shape = tuple(k for k in LANES if by_lane[k])
    pinned = focus if focus in scores else None
    best_rank, best_pairs = None, ()
    for first_score, first_ids, first in ranked.get(start_shape, ()):
        if pinned and pinned not in first_ids:
            continue
        used = set(first_ids) - {""}
        next_shape = tuple(k for k in start_shape if len(by_lane[k]) > 1)
        second_score, second_ids, second = next(
            (row for row in ranked.get(next_shape, ()) if not used.intersection(row[1])),
            (0, ("", ""), None),
        )
        order = (-(first_score + second_score), -first_score, first_ids, second_ids)
        if best_rank is None or order < best_rank:
            best_rank, best_pairs = order, (first, second) if second else (first,)
    cycles = tuple(Cycle(hard, soft, PAIRS.get(ids((hard, soft)))) for hard, soft in best_pairs)
    return Vector(mode, tuple(cycles), _network(cycles), sum(lane(skill) is None for skill in missing),
                  sum(lane(skill) == "hard" for skill in known), sum(lane(skill) == "soft" for skill in known))


def _wire(groups, *, direction, current):
    # Inputs and outputs are rendered only for real model edges. The vertical
    # tracks are a proposed sequence, never an assertion of prerequisites.
    branches = "".join(
        f'<path class="wire-{group}" d="M50 0 C50 18 {x} 16 {x} 40" vector-effect="non-scaling-stroke"/>'
        for group, x in (("hard", 25), ("soft", 75)) if group in groups
    )
    inner = f'<g transform="translate(0 40) scale(1 -1)">{branches}</g>' if direction == "in" else branches
    return (f'<svg class="vector-wire{" is-current" if current else ""}" viewBox="0 0 100 40" preserveAspectRatio="none" focusable="false" '
            f'aria-hidden="true">{inner}</svg>')


def _choices(action, modes, active):
    buttons = []
    query_joiner = "&" if "?" in action else "?"
    for key in modes:
        attrs = ' aria-current="true"' if key == active else ""
        target = escape(action + query_joiner + urlencode({"vector": key}) + "#skill-vector")
        buttons.append(f'<a href="{target}"{attrs}>{tr(MODES[key])}</a>')
    return '<nav class="vector-choices" aria-label="' + tr("Как выбрать вектор") + '">' + "".join(buttons) + '</nav>'


def render(plan, vector, methods, action):
    mode_note = {
        "balance": "В каждом цикле берём по одному навыку каждого типа, когда оба есть. Учитываем спрос и доступность практики.",
        "market": "Среди вариантов в каждой ветке больший вес получают упоминания в этой выборке вакансий.",
        "practice": "Приоритет у навыков с готовыми упражнениями и у пар, которые можно тренировать вместе.",
    }
    options = list(MODES)
    if not plan.advertisements:
        options.remove("market")
    top = (
        '<section class="panel vector-panel" id="skill-vector" aria-labelledby="vector-heading">'
        f'<p class="eyebrow">GEN–OS / {tr("МАРШРУТ")}</p><h2 id="vector-heading">{tr("Вектор развития")}</h2>'
        + _choices(action, options, vector.mode)
        + f'<p>{tr(mode_note[vector.mode])}</p>'
    )
    if not vector.cycles:
        return (top + f'<p class="muted">{tr("Для неотмеченных навыков пока нет надёжного разделения на hard и soft.")}</p>'
                '</section>')
    note = (
        f'<p class="muted">{tr("Связи показывают предложенный порядок и совместную практику, а не обязательные пререквизиты.")}</p>'
    )
    if vector.unclassified:
        note += (f'<p class="muted">{tr("Без надёжной классификации:")} {vector.unclassified}. '
                 f'{tr("Эти навыки остаются в общем списке под графом.")}</p>')
    parts = [
        '<div class="vector-map">',
        f'<div class="vector-anchor" id="vector-baseline"><i aria-hidden="true"></i><strong>{tr("Отправная точка")}</strong>'
        f'<small>{tr("Уже отмечено:")} {len(plan.known)} · Hard {vector.hard_marked} · Soft {vector.soft_marked}</small></div>' ,
    ]
    for i, cycle in enumerate(vector.cycles, 1):
        groups = {group for group, _ in cycle.nodes()}
        parts.append(
            '<div class="vector-split">' + _wire(groups, direction="out", current=i == 1)
            + f'<p class="vector-cycle">{tr("Первый цикл" if i == 1 else "Следующий цикл")}</p></div>'
            + '<div class="vector-lanes">'
        )
        for group in LANES:
            skill = getattr(cycle, group)
            if skill is None:
                parts.append('<div aria-hidden="true"></div>')
                continue
            count = plan.mentions.get(skill.key, 0)
            signals = [f'{tr("Упоминаний в выборке:")} {count} / {plan.advertisements}'] if count else []
            if skill.kind == "essential":
                signals.append(tr("Основной навык ESCO"))
            if skill.key in methods:
                signals.append(tr("Есть практика"))
            if not signals:
                signals = [tr("Связан с целевой профессией в справочнике")]
            focus_link = (
                '<form method="post" action="' + escape(action + ("&" if "?" in action else "?") + urlencode({"vector": vector.mode})) + '">'
                f'<button name="focus" value="{escape(skill.key)}">{tr("Выбрать фокус")}</button></form>'
                if plan.focus != skill.key else f'<p class="vector-pinned">{tr("Текущий фокус")}</p>'
            )
            emphasis = (" is-current" if i == 1 else "") + (" is-focused" if plan.focus == skill.key else "")
            parts.append(
                f'<details class="vector-node {group}{emphasis}" id="vector-{group}-{i}">'
                f'<summary><span class="vector-lane">{LANE_TITLE[group]}</span>'
                f'<strong>{escape(skill.name)}</strong></summary>'
                f'<ul>{"".join(f"<li>{e}</li>" for e in signals)}</ul>{focus_link}</details>'
            )
        parts.append("</div>")
        parts.append(_wire(groups, direction="in", current=i == 1))
        if cycle.joint:
            parts.append(
                f'<details class="vector-joint{" is-current" if i == 1 else ""}" id="vector-practice-{i}">'
                f'<summary><span class="vector-lane">{tr("Совместная практика")}</span>'
                f'<strong>{tr(cycle.joint.title)}</strong></summary><p>{tr(cycle.joint.activity)}</p></details>'
            )
        else:
            parts.append(
                f'<div class="vector-anchor vector-check" id="vector-checkpoint-{i}">'
                f'<i aria-hidden="true"></i><strong>{tr("Сверь результат цикла")}</strong>'
                f'<small>{tr("Навыки можно отрабатывать отдельно.")}</small></div>'
            )
    parts.append('<div class="vector-spine" aria-hidden="true"></div>')
    parts.append(
        f'<div class="vector-anchor vector-goal" id="vector-target"><i aria-hidden="true"></i>'
        f'<span><small>{tr("ЦЕЛЬ")}</small><strong>{escape(plan.profession.title)}</strong></span></div></div>'
    )
    from . import vector_board

    return (top + vector_board.render(plan, vector, methods, action)
            + f'<details class="vector-text" open><summary>{tr("Текстовая схема")}</summary>'
            + "".join(parts) + "</details>" + note + "</section>")
