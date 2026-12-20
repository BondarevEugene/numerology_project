"""A bounded projection of a real, shared skill-to-career graph."""

from collections import Counter
from dataclasses import dataclass, replace
from html import escape
import json
from math import ceil
from pathlib import Path
from urllib.parse import urlencode

from .catalog import Profession
from .growth import METHODS, assessment_link, link as plan_link
from .i18n import tr
from .vector_board import Position, render_nodes
from .vectors import Edge

PATH = "/opportunities"
PIN = "opportunity-current-v1"
LEVEL = "opportunity-level-v1:"
BADGE = "opportunity-medal-v1:"
DATA = json.loads(Path(__file__).with_name("growth_methods.json").read_text(encoding="utf-8"))
TASK_FOR = DATA["skills"]
LABELS = {"known": "Уже умею", "gap": "В развитии", "unknown": "Не оценён"}
SCENARIOS = {
    "balance": ("Баланс", "Больше веса общим навыкам; учитывается уже отмеченная подготовка."),
    "ready": ("Опора на сильные стороны", "Выше ветки, где больше навыков уже отмечено как освоенные."),
    "practice": ("Через практику", "Выше ветки, где есть отмеченные пробелы и готовые мини-задачи."),
}


def link(role="", *, locale=None, scenario="balance"):
    args = {"role": role} if role else {}
    if locale:
        args["lang"] = locale
    if scenario != "balance":
        args["scenario"] = scenario
    return PATH + ("?" + urlencode(args) if args else "")


def inventory(history, overrides, catalog):
    latest = {item.role: item for item in history}
    assessed, known = set(), set()
    for role, item in latest.items():
        profession = catalog.get(role)
        if profession:
            keys = {s.key for s in profession.skills}
            assessed.update(keys)
            known.update(keys.intersection(item.skills))
    assessed.update(overrides)
    known.update(key for key, state in overrides.items() if state == "known")
    known.difference_update(key for key, state in overrides.items() if state == "gap")
    return assessed, known


@dataclass(frozen=True)
class Branch:
    profession: Profession
    entries: tuple
    overlap: int
    source_related: bool
    practice_count: int

    def count(self, state):
        return sum(status == state for _, status in self.entries)


def weight(skill, frequency):
    # Do not let generic skills seen in many alternative roles swamp technical overlap.
    return (3.0 if skill.kind in {"essential", "software"} or skill.key.startswith("onet:tool:") else 1.5) / (
        1 + 0.10 * frequency[skill.key]
    )


def scenario_score(scenario, similarity, readiness, gap_share, practice_count, catalog_related):
    source_bonus = 0.10 if catalog_related else 0.0
    if scenario == "ready":
        return 0.40*similarity + 0.75*readiness + source_bonus
    if scenario == "practice":
        return 0.42*similarity + 0.42*gap_share + 0.16*min(practice_count, 3) + 0.06*readiness + source_bonus
    return similarity + 0.18*readiness + source_bonus


def distinct_practice(keys, assessed, known):
    return {TASK_FOR[key] for key in keys if key in assessed and key not in known and key in TASK_FOR}


def build(primary, catalog, assessed, known, related=(), *, limit=4, scenario="balance"):
    source = {s.key: s for s in primary.skills}
    candidate_sets = [(role, {s.key: s for s in role.skills}) for role in catalog.values() if role.key != primary.key]
    frequency = Counter(key for _, keys in candidate_sets for key in keys)
    preferred = frozenset(related)
    scored = []
    for role, skills in candidate_sets:
        shared = source.keys() & skills.keys()
        if len(shared) < 2:
            continue
        match = sum(weight(source[key], frequency) for key in sorted(shared))
        broad = sum(weight(source.get(key) or skills[key], frequency) for key in sorted(source.keys() | skills.keys()))
        readiness = len(known & skills.keys()) / len(skills)
        gap_share = len((assessed - known) & skills.keys()) / len(skills)
        practice = len(distinct_practice(skills, assessed, known))
        score = scenario_score(scenario, match / max(broad, 1), readiness, gap_share, practice, role.key in preferred)
        scored.append((score, role.key, role, len(shared)))
    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen = [(primary, len(source)), *((row[2], row[3]) for row in scored[:limit])]
    use = Counter(skill.key for role, _ in chosen for skill in role.skills)

    def branch(role, count):
        def tier(skill):
            return "known" if skill.key in known else "gap" if skill.key in assessed else "unknown"
        skills = sorted(role.skills, key=lambda s: (s.key not in METHODS, s.kind != "essential",
                        -use[s.key], s.name.casefold(), s.key))
        return Branch(role, tuple((skill, tier(skill)) for skill in skills), count, role.key in preferred,
                      len(distinct_practice({s.key for s in skills}, assessed, known)))
    return tuple(branch(role, shared) for role, shared in chosen)


def display_keys(branches):
    """Show shared bridges plus a distinctive next skill for each visible direction."""
    frequency = Counter(skill.key for branch in branches for skill, _ in branch.entries)
    rows = {skill.key:(skill,state) for b in reversed(branches) for skill,state in b.entries}
    keys = {}
    for state, limit in (("known", 2), ("gap", 2), ("unknown", 1)):
        candidates = ((k,(s,st)) for k,(s,st) in rows.items() if st == state and frequency[k] > 1)
        order = sorted(candidates, key=lambda item: (
            -frequency[item[0]], item[0] not in METHODS,
            item[1][0].kind != "essential", item[1][0].name.casefold(), item[0],
        ))
        keys.update(order[:limit])
    next_for = {}
    for branch in branches:
        remainder = [(s,state) for s,state in branch.entries if state != "known"]
        ranked = sorted(remainder, key=lambda item: (
            item[1] != "gap", frequency[item[0].key], item[0].kind != "essential",
            item[0].key not in METHODS, item[0].name.casefold(), item[0].key,
        ))
        distinct = next(((s,st) for s,st in ranked if s.key not in keys), ranked[0] if ranked else None)
        if distinct:
            s, state = distinct
            keys.setdefault(s.key,(s,state))
            next_for[branch.profession.key] = distinct
    return keys, next_for


def medals(attempts):
    return {a.case[len(BADGE):]: a for a in attempts
            if a.case.startswith(BADGE) and a.case[len(BADGE):] in DATA["methods"]}


def rewards(attempts):
    won = medals(attempts)
    items = "".join(
        f'<li><span aria-hidden="true">◇</span><strong>{tr(DATA["methods"][key]["title"])}</strong>'
        f'<time datetime="{escape(award.date)}">{escape(award.date[:10])}</time></li>'
        for key, award in won.items()
    )
    return (
        f'<section class="op-medals panel" id="achievements"><p class="eyebrow">GEN–OS / {tr("ПРАКТИКА")}</p>'
        f'<h2>{tr("Достижения")} <span>{len(won)}</span></h2>'
        f'<p>{tr("Медаль отмечает выполненную практику, но не заменяет оценку навыка.")}</p>'
        + (f'<ul>{items}</ul>' if items else f'<p>{tr("Первая медаль появится после небольшой задачи на карте.")}</p>')
        + '</section>'
    )


def _stats(branch):
    known, gap, unknown = (branch.count(s) for s in ("known", "gap", "unknown"))
    if not branch.entries:
        return f'<p>{tr("Нет данных о навыках")}</p>'
    bar = "".join(f'<i class="{kind}" style="flex-grow:{count}"></i>'
                  for kind,count in (("known",known),("gap",gap),("unknown",unknown)) if count)
    return (
        f'<div class="op-meter" aria-hidden="true">{bar}</div>'
        f'<div class="op-stats"><span class="known">{tr("Уже умею")}: <b>{known}</b></span>'
        f'<span class="gap">{tr("В развитии")}: <b>{gap}</b></span>'
        f'<span class="unknown">{tr("Не оценены")}: <b>{unknown}</b></span></div>'
    )


def _modes(role, active):
    links = "".join(
        f'<a class="op-mode op-mode-{key}" href="{escape(link(role, scenario=key))}#op-scenarios"'
        f'{" aria-current=true" if key == active else ""}><strong>{tr(label)}</strong><small>{tr(note)}</small></a>'
        for key,(label,note) in SCENARIOS.items()
    )
    return (
        f'<section class="op-scenarios" id="op-scenarios"><h2>{tr("Сценарии развития")}</h2>'
        f'<p>{tr("Меняется порядок альтернатив, а не цель. Это сравнение навыков, не прогноз трудоустройства.")}</p>'
        f'<nav aria-label="{tr("Сценарии развития")}">{links}</nav></section>'
    )


def _task_panel(skill, status, action, won, branches):
    key = escape(skill.key)
    shared = "".join(f'<li>{escape(b.profession.title)}</li>' for b in branches)
    text = (
        f'<p>{tr("Связанные направления")}</p><ul>{shared}</ul>'
        f'<form method="post" action="{action}" class="op-state"><input type="hidden" name="skill" value="{key}">'
        f'<button name="level" value="known" {"disabled" if status == "known" else ""}>{tr("Отметить: уже умею")}</button>'
        f'<button name="level" value="gap" {"disabled" if status == "gap" else ""}>{tr("Отметить: в развитии")}</button></form>'
    )
    lesson = METHODS.get(skill.key)
    if not lesson:
        return text + f'<p>{tr("Готовой задачи для этого навыка пока нет.")}</p>'
    if TASK_FOR[skill.key] in won:
        return text + f'<p class="op-earned">◇ {tr("Медаль уже в достижениях")}</p>'
    return text + (
        f'<div class="op-challenge"><p class="eyebrow">◇ / {tr("Мини-задача")}</p>'
        f'<h4>{tr(lesson["title"])}</h4><p>{tr(lesson["practice"])}</p>'
        f'<p><strong>{tr("Самопроверка:")}</strong> {tr(lesson["check"])}</p>'
        f'<form method="post" action="{action}"><input type="hidden" name="skill" value="{key}">'
        f'<label>{tr("Что получилось?")}<textarea name="evidence" required minlength="12" maxlength="600" rows="3"></textarea></label>'
        f'<button>{tr("Сохранить результат и получить медаль")}</button></form></div>'
    )


def render(branches, attempts, profiles, *, display=None, scenario="balance"):
    primary = branches[0]
    base = primary.profession
    chosen, next_for = display_keys(branches)
    if not chosen:
        chosen = {s.key:(s,state) for s,state in primary.entries[:4]}
    if display:
        # Deep link from a branch list; it may reveal any skill actually in these inventories.
        for b in branches:
            for skill, status in b.entries:
                if skill.key == display:
                    chosen.setdefault(skill.key, (skill,status))
    action = escape(link(base.key, scenario=scenario))
    won = medals(attempts)
    lookup = {b.profession.key: {s.key for s, _ in b.entries} for b in branches}
    opportunities = [
        Position("profile", "anchor", 0, 0, tr("Мои навыки"), "GEN–OS / PROFILE",
                 f'<p>{tr("Срезов по профессиям:")} {profiles}</p><p>{tr("Медали за практику:")} {len(won)}</p>')
    ]
    edges = []
    for j, branch in enumerate(branches):
        target = j == 0
        next_skill = next_for.get(branch.profession.key)
        step = (
            f'<p><strong>{tr("Следующий навык:")}</strong> {escape(next_skill[0].name)}'
            f' · {tr(LABELS[next_skill[1]])}</p>' if next_skill else ""
        )
        card = (
            _stats(branch) + step
            + (f'<p>{tr("Общих навыков с выбранной целью:")} {branch.overlap}</p>' if not target else "")
            + (f'<p>{tr("Связь также указана в O*NET.")}</p>' if branch.source_related else "")
            + f'<p>{tr("Мини-задач по отмеченным пробелам:")} {branch.practice_count}</p>'
            + f'<p><a href="#op-branch-{j}">{tr("Показать все навыки ветки")}</a></p>'
            + f'<p><a href="{escape(plan_link(branch.profession.key))}">{tr("Открыть план развития")}</a></p>'
        )
        if not target:
            card += (f'<form method="post" action="{action}"><button name="pin" value="{escape(branch.profession.key)}">'
                     f'{tr("Выбрать эту цель")}</button></form>')
        opportunities.append(Position(f"role-{j}", "goal" if target else "joint", 850, (j-(len(branches)-1)/2)*148,
                                      escape(branch.profession.title), tr("Текущая цель" if target else "Возможное направление"),
                                      card, current=target and not chosen,
                                      meta=f"{tr('Уже умею')}: {branch.count('known')} / {len(branch.entries)}"
                                           if branch.entries else tr("Нет данных о навыках"),
                                      palette=f"route-{j}"))
    for i, (key, (skill, status)) in enumerate(chosen.items()):
        column, row = divmod(i, 7)
        x = 300 + column * 270
        # Keep one skill per vertex. Additional skill columns expand the spatial board vertically.
        y = (row - 3) * 127 + column * 62
        associated = tuple(b for b in branches if key in lookup[b.profession.key])
        node = "skill-" + str(i)
        thing = _task_panel(skill, status, action, won, associated)
        opportunities.append(Position(node, status, x, y, escape(skill.name),
                                      tr(LABELS[status]) + f" · {len(associated)}", thing,
                                      skill=key, current=key==display or (i == 0 and not display),
                                      meta=tr("Веток с этим навыком:") + f" {len(associated)}"))
        edges.append(Edge("profile", node, "proposal"))
        for j,b in enumerate(branches):
            if key in lookup[b.profession.key]:
                edges.append(Edge(node, f"role-{j}", "target"))
    if not chosen:
        edges.extend(Edge("profile", f"role-{j}", "target") for j in range(len(branches)))
    # Keep all role nodes to the right even if the projection uses several skill columns.
    end_x = 300 + max(1,ceil(len(chosen)/7))*270 + 150
    opportunities = [replace(n,x=end_x) if n.key.startswith("role-") else n for n in opportunities]

    cards = []
    legend = '<nav class="op-route-key" aria-label="' + tr("Цвета веток") + '">'
    for j, branch in enumerate(branches):
        lis = []
        for state in ("known", "gap", "unknown"):
            visible = [skill for skill, value in branch.entries if value == state]
            lis.append(f'<details><summary>{tr(LABELS[state])} · {len(visible)}</summary><ul>')
            for skill in visible:
                url = escape(link(base.key, scenario=scenario) + "&" + urlencode({"skill":skill.key}) + "#op-board")
                lis.append(f'<li><a href="{url}">{escape(skill.name)}</a></li>')
            lis.append("</ul></details>")
        legend += (f'<a class="route-{j}" href="#op-branch-{j}"><span>{j+1:02}</span>'
                   f'{escape(branch.profession.title)}</a>')
        cards.append(f'<article class="op-branch route-{j}" id="op-branch-{j}">'
                     f'<p class="eyebrow">{tr("Текущая цель" if j == 0 else "Возможное направление")}</p>'
                     f'<h3>{escape(branch.profession.title)}</h3>{_stats(branch)}'
                     f'{"".join(lis)}<a href="{escape(plan_link(branch.profession.key))}">'
                     f'{tr("Открыть план развития")}</a></article>')
    selected = next(((s,st) for k,(s,st) in chosen.items() if k==display), None)
    fallback = ""
    if selected:
        s, st = selected
        associated = tuple(b for b in branches if s.key in lookup[b.profession.key])
        fallback = f'<section class="panel op-selected"><h2>{escape(s.name)}</h2>{_task_panel(s, st, action, won, associated)}</section>'
    return (
        '<section class="op-hero"><p class="eyebrow">GEN–OS / MAP</p>'
        f'<h1>{tr("Дерево возможностей")}</h1><p>{escape(base.title)} · '
        f'{tr("Видимые ветки:")} {len(branches)} · <a href="#achievements">◇ {tr("Достижения")}: {len(won)}</a></p>'
        f'<p>{tr("Один узел навыка работает во всех связанных ветках. Цель меняется только по твоему выбору.")}</p>'
        '<div class="op-legend"><span class="known">● '+tr("Уже умею")+'</span><span class="gap">◐ '+tr("В развитии")
        +'</span><span class="unknown">○ '+tr("Не оценён")+'</span></div>'
        f'<p><a href="{assessment_link(base.key,None)}">{tr("Открыть самооценку")}</a> · '
        f'<a href="{escape(plan_link(base.key))}">{tr("Открыть план развития")}</a></p></section>'
        + _modes(base.key, scenario)
        + f'<section id="op-board" class="op-map scenario-{scenario}">{render_nodes(opportunities, edges, title="Карта вариантов", focus=display)}'
        + legend + '</nav></section>'
        + fallback
        + f'<section class="op-branches"><h2>{tr("Сравнить ветки")}</h2><p>{tr("На карте показаны опорные навыки. Здесь полный список каждой ветки.")}</p>'
        + "".join(cards) + "</section>"
        + rewards(attempts)
    )
