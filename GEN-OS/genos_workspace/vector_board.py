"""Spatial projection of the same development graph; no second planner or world bounds."""

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

from .i18n import tr

CARD_W, CARD_H, DX, DY = 244, 102, 330, 112


@dataclass(frozen=True)
class Position:
    key: str
    group: str
    x: int
    y: int
    title: str
    tag: str
    panel: str
    skill: str = ""
    current: bool = False
    meta: str = ""
    palette: str = ""


def layout(plan, vector, methods):
    nodes = [
        Position("baseline", "anchor", 0, 0, tr("Отправная точка"), "01 / GEN–OS",
                 f'<p>{tr("Уже отмечено:")} {len(plan.known)} · Hard {vector.hard_marked} · Soft {vector.soft_marked}</p>')
    ]
    for i, cycle in enumerate(vector.cycles, 1):
        for group, skill in cycle.nodes():
            count = plan.mentions.get(skill.key, 0)
            signal = (f'<p>{tr("Упоминаний в выборке:")} {count} / {plan.advertisements}</p>'
                      if plan.advertisements else "")
            sign = (tr("Есть практика") if skill.key in methods else
                    tr("Связан с целевой профессией в справочнике"))
            nodes.append(Position(f"{group}-{i}", group, (2*i-1)*DX, -DY if group == "hard" else DY,
                                  escape(skill.name), f"{group.title()} skills · {i}",
                                  signal + f'<p>{sign}</p>', skill.key, i == 1))
        if cycle.joint:
            nodes.append(Position(f"practice-{i}", "joint", 2*i*DX, 0, tr(cycle.joint.title),
                                  tr("Совместная практика"), f'<p>{tr(cycle.joint.activity)}</p>', current=i == 1))
        else:
            nodes.append(Position(f"checkpoint-{i}", "anchor", 2*i*DX, 0, tr("Сверь результат цикла"),
                                  tr("Промежуточная сверка"), f'<p>{tr("Навыки можно отрабатывать отдельно.")}</p>'))
    nodes.append(Position("target", "goal", (2*len(vector.cycles)+1)*DX, 0, escape(plan.profession.title),
                          tr("ЦЕЛЬ"), f'<p>{tr("Связи показывают предложенный порядок и совместную практику, а не обязательные пререквизиты.")}</p>'))
    return tuple(nodes)


def render(plan, vector, methods, action):
    action = escape(action + ("&" if "?" in action else "?") + urlencode({"vector": vector.mode}))
    return render_nodes(layout(plan, vector, methods), vector.edges, action, plan.focus)


def render_nodes(nodes, edges, action=None, focus=None, title="Рабочая доска"):
    by_key = {node.key: node for node in nodes}
    wires = []
    for edge in edges:
        a, b = by_key[edge.source], by_key[edge.target]
        x1, x2 = a.x + CARD_W//2, b.x - CARD_W//2
        mid = (x1+x2)//2
        group = a.group if a.group in {"hard", "soft", "known", "gap", "unknown"} else b.group
        # All coordinates and class names are derived from the typed layout.
        wires.append(f'<path class="board-wire {group} {b.palette}{" is-current" if a.current or b.current else ""}" '
                     f'data-from="{edge.source}" data-to="{edge.target}" d="M{x1} {a.y} C{mid} {a.y} {mid} {b.y} {x2} {b.y}" vector-effect="non-scaling-stroke"/>')
    buttons = []
    panels = []
    for node in nodes:
        buttons.append(
            f'<button type="button" class="board-card {node.group}{" is-current" if node.current else ""}'
            f'{" is-focused" if node.skill and node.skill == focus else ""}{(" " + node.palette) if node.palette else ""}" data-node="{node.key}"'
            f' data-x="{node.x}" data-y="{node.y}" style="left:{node.x-CARD_W//2}px;top:{node.y-CARD_H//2}px">'
            f'<span>{node.tag}</span><strong>{node.title}</strong>'
            + (f'<small class="board-meta">{node.meta}</small>' if node.meta else "") + '</button>'
        )
        choose = (
            f'<form method="post" action="{action}"><input type="hidden" name="board" value="1">'
            f'<button name="focus" value="{escape(node.skill)}">{tr("Выбрать фокус")}</button></form>'
            if action and node.skill and node.skill != focus else
            f'<p class="vector-pinned">{tr("Текущий фокус")}</p>' if action and node.skill else ""
        )
        panels.append(f'<template data-panel="{node.key}"><p class="eyebrow">{node.tag}</p>'
                      f'<h3>{node.title}</h3>{node.panel}{choose}</template>')
    mini_left, mini_top = min(n.x for n in nodes)-145, min(n.y for n in nodes)-65
    mini_width = max(n.x for n in nodes)+145-mini_left
    mini_height = max(n.y for n in nodes)+65-mini_top
    marks = "".join(
        f'<rect class="mini-mark {n.group} {n.palette}" x="{n.x-CARD_W//2}" y="{n.y-CARD_H//2}" '
        f'width="{CARD_W}" height="{CARD_H}" rx="15"/>' for n in nodes
    )
    return (
        f'<div class="board-inline" hidden></div><p class="board-fallback-launch"><button hidden class="board-launch" type="button" aria-haspopup="dialog">'
        f'{tr("Открыть рабочую доску")}</button></p>'
        '<dialog class="vector-board" id="vector-board" aria-labelledby="board-title">'
        '<div class="board-surface"><header class="board-toolbar"><div><p class="eyebrow">GEN–OS / GRAPH</p>'
        f'<h2 id="board-title">{tr(title)}</h2></div><div class="board-controls">'
        f'<button type="button" data-control="out" aria-label="{tr("Уменьшить")}">−</button>'
        f'<output class="board-scale" aria-label="{tr("Масштаб")}">100%</output>'
        f'<button type="button" data-control="in" aria-label="{tr("Увеличить")}">+</button>'
        f'<button type="button" data-control="fit">{tr("Весь граф")}</button>'
        f'<button type="button" data-control="current">{tr("К текущему шагу")}</button>'
        f'<button type="button" data-control="expand" aria-label="{tr("Во весь экран")}">⤢</button>'
        f'<button type="button" data-control="close" aria-label="{tr("Закрыть доску")}">×</button></div></header>'
        f'<p class="board-help">{tr("Перетяни фон, чтобы двигаться. Масштаб: щипок или + / −. Узел открывает подробности.")}</p>'
        '<div class="board-body"><div class="board-canvas">'
        f'<div class="board-view" tabindex="0" aria-label="{tr("Поле графа")}">'
        '<div class="board-stage"><svg class="board-lines" aria-hidden="true" focusable="false">'
        + "".join(wires) + '</svg>' + "".join(buttons) + '</div></div>'
        + f'<button class="board-mini" type="button" data-control="fit" aria-label="{tr("Миникарта: показать весь граф")}">'
        + f'<svg viewBox="{mini_left} {mini_top} {mini_width} {mini_height}" aria-hidden="true">'
        + marks + '<rect class="mini-window" vector-effect="non-scaling-stroke"/></svg></button></div>'
        f'<aside class="board-inspector" hidden aria-label="{tr("Подробности узла")}">'
        f'<button type="button" class="board-inspector-close" aria-label="{tr("Скрыть подробности")}">×</button>'
        f'<div class="board-detail"></div></aside><div class="board-empty" aria-hidden="true">'
        f'<p class="eyebrow">{tr("Подробности узла")}</p><h3>{tr("Выбери узел на карте")}</h3>'
        f'<p>{tr("Здесь появятся пояснения и доступные действия.")}</p></div></div>'
        + "".join(panels) + '</div></dialog>'
    )
