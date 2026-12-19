"""The first personal route: a chapter-based graph driven by saved practice."""

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

from .chapters import CHAPTERS, EXERCISES
from .i18n import tr
from .practice import CASES, PARTS, case_url
from .progress import Attempt, Snapshot

ROLE = "15-1232.00"
ROUTE_KEY = "support-intro-v1"
FIRST = "support"
TRANSFER = "support-transfer"
BRANCHES = {
    "support-diagnostics": ("Диагностика", "Различить сбой у одного человека и общий сбой."),
    "support-communication": ("Общение", "Дать ясный ответ, когда срок решения ещё неизвестен."),
}
PREREQUISITES = {FIRST: (), TRANSFER: (FIRST,), **{key: (TRANSFER,) for key in BRANCHES}}
ADVANCED = tuple(row[0] for row in EXERCISES)
PREREQUISITES.update({step: (ADVANCED[i - 1],) if i else () for i, step in enumerate(ADVANCED)})


def meets_requirements(case, evidence):
    return (case != ADVANCED[0] or any(branch in evidence for branch in BRANCHES)) and all(
        parent in evidence for parent in PREREQUISITES[case]
    )


BASELINE_URL = "/?" + urlencode({"role": ROLE}) + "#baseline"


@dataclass(frozen=True)
class RouteState:
    baseline: Snapshot | None
    evidence: dict[str, Attempt]
    choice: str | None

    def can_open(self, case):
        if case not in PREREQUISITES or not self.baseline:
            return False
        if not meets_requirements(case, self.evidence):
            return False
        return case not in BRANCHES or self.choice == case or case in self.evidence

    @property
    def next_case(self):
        if not self.baseline:
            return None
        for candidate in (FIRST, TRANSFER):
            if candidate not in self.evidence:
                return candidate
        if not meets_requirements(ADVANCED[0], self.evidence):
            return self.choice if self.choice in BRANCHES else None
        return next((step for step in ADVANCED if step not in self.evidence), None)

    @property
    def can_choose(self):
        return bool(self.baseline and TRANSFER in self.evidence)


def route_state(store, token):
    snapshots = store.history(token, ROLE)
    baseline = snapshots[0] if snapshots else None
    if not baseline:
        return RouteState(None, {}, None)
    evidence = {}
    for item in store.attempts(token):
        if item.case not in PREREQUISITES or item.date < baseline.date:
            continue
        if meets_requirements(item.case, evidence):
            if item.case == FIRST:
                evidence.setdefault(item.case, item)
            else:
                evidence[item.case] = item
    return RouteState(baseline, evidence, store.route_choice(token, ROUTE_KEY))


def cta(url, phrase):
    return (
        f'<a class="route-cta personal-cta" href="{escape(url)}">{tr(phrase)}'
        '<svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">'
        '<path d="M3 10h12m-5-5 5 5-5 5" fill="none" stroke="currentColor" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></a>'
    )


def _attempt_link(item):
    return escape(case_url(item.case) + "&attempt=" + str(item.id) + "#practice-result")


def _step(marker, body, *, anchor, style="", number=""):
    return (
        f'<li id="{anchor}" tabindex="-1" class="personal-node {style}"><span class="eyebrow">'
        f'{escape(number)}{tr(marker)}</span>{body}</li>'
    )


NODE_STATUS = {
    "done": "Пройдено",
    "next": "Текущий шаг",
    "available": "Можно выбрать",
    "locked": "Пока закрыто",
}


def route_diagram(state):
    """A visual projection of the same route state used to authorize each step."""
    def status(case):
        if case in state.evidence:
            return "done"
        if case == state.next_case:
            return "next"
        if case in BRANCHES and state.can_choose:
            return "available"
        return "locked"

    states = {case: status(case) for case in (FIRST, TRANSFER, *BRANCHES)}
    baseline_state = "done" if state.baseline else "next"

    def node(key, label, state_name, anchor):
        heading = tr(label)
        status_label = tr(NODE_STATUS[state_name])
        content = f'<span class="graph-glyph" aria-hidden="true"></span><span>{heading}</span>'
        attrs = f'data-node="{key}" class="graph-node is-{state_name}"'
        accessible = f'{heading}: {status_label}'
        if state_name == "locked":
            return f'<div {attrs} aria-disabled="true">{content}<span class="graph-sr">: {status_label}</span></div>'
        current = ' aria-current="step"' if state_name == "next" else ""
        return f'<a {attrs} href="#{anchor}" aria-label="{accessible}"{current}>{content}</a>'

    def step_anchor(case):
        return "route-next" if case == state.next_case else (
            "route-first" if case == FIRST else "route-compare" if case == TRANSFER else "route-choice"
        )

    edges = (
        (FIRST, "M100 29H300"),
        (TRANSFER, "M300 29H500"),
        ("support-diagnostics", "M500 78H150V119"),
        ("support-communication", "M500 78H450V119"),
    )
    vectors = "".join(f'<path class="is-{states[key]}" d="{path}"/>' for key, path in edges)
    rank = {"locked": 0, "available": 1, "done": 2, "next": 3}
    junction = max((states[key] for key in BRANCHES), key=rank.__getitem__)
    vectors += f'<path class="is-{junction}" d="M500 29V78"/>'
    nodes = (
        node("baseline", "Старт", baseline_state, "route-baseline")
        + node(FIRST, "Практика 1", states[FIRST], step_anchor(FIRST))
        + node(TRANSFER, "Практика 2", states[TRANSFER], step_anchor(TRANSFER))
        + "".join(node(key, title, states[key], step_anchor(key)) for key, (title, _) in BRANCHES.items())
    )
    legend = "".join(
        f'<li class="is-{key}"><span class="graph-glyph" aria-hidden="true"></span>{tr(label)}</li>'
        for key, label in NODE_STATUS.items()
    )
    return (
        '<section class="personal-map" aria-labelledby="diagram-title">'
        f'<p class="eyebrow">{tr("КАРТА ШАГОВ")}</p><h2 id="diagram-title">{tr("Развилка первой главы")}</h2>'
        '<div class="graph-grid">'
        '<svg class="graph-wires" viewBox="0 0 600 168" preserveAspectRatio="none" '
        f'aria-hidden="true" focusable="false">{vectors}</svg>{nodes}</div>'
        f'<ul class="graph-legend" aria-label="{tr("Обозначения")}">{legend}</ul></section>'
    )


def practice_lens(state):
    """Show how one exercise joins three dimensions, without scoring the person."""
    orbit = (
        '<svg class="lens-orbit" viewBox="0 0 220 170" aria-hidden="true" focusable="false">'
        '<circle class="lens-grid" cx="110" cy="88" r="69"/>'
        '<circle class="lens-grid" cx="110" cy="88" r="43"/>'
        '<path class="lens-grid" d="M110 13V160M32 88H188"/>'
        '<path class="lens-triangle" d="M110 19 46 126h128Z"/>'
        '<path class="lens-rays" d="M110 19v69L46 126m64-38 64 38"/>'
        '<path class="lens-core" d="m110 78 10 10-10 10-10-10Z"/>'
        '<circle class="lens-point" cx="110" cy="19" r="12"/>'
        '<circle class="lens-point" cx="46" cy="126" r="12"/>'
        '<circle class="lens-point" cx="174" cy="126" r="12"/>'
        '<text x="110" y="19">1</text><text x="46" y="126">2</text>'
        '<text x="174" y="126">3</text></svg>'
    )
    panels = "".join(
        f'<li><span aria-hidden="true">{index:02d}</span><div><h3>{tr(label)}</h3>'
        f'<p>{tr(prompt)}.</p><small>{tr(criterion)}</small></div></li>'
        for index, (_, label, prompt, criterion) in enumerate(PARTS, 1)
    )
    evidence = (
        f'<p class="muted"><a href="#route-compare">{tr("Посмотреть, как изменился мой вопрос")}</a></p>'
        if TRANSFER in state.evidence else ""
    )
    return (
        '<details class="practice-lens">'
        f'<summary>{tr("Увидеть связи")}</summary>'
        f'<p class="muted">{tr("Одна ситуация тренирует три вещи сразу. Вот как их заметить в своём ответе.")}</p>'
        f'<div class="lens-layout">{orbit}<ol>{panels}</ol></div>{evidence}</details>'
    )


def comparison(first, transfer):
    panels = []
    for title, attempt in (("Первый ответ", first), ("Новая ситуация", transfer)):
        panels.append(
            '<article class="personal-compare-card">'
            f'<h3>{tr(title)}</h3><blockquote>{escape(attempt.answers[1])}</blockquote>'
            f'<a href="{_attempt_link(attempt)}">{tr("Открыть полный ответ")}</a></article>'
        )
    return (
        f'<h2>{tr("Сравни два ответа")}</h2>'
        f'<p class="muted">{tr("Твои уточняющие вопросы в двух разных ситуациях.")}</p>'
        f'<div class="personal-comparison">{"".join(panels)}</div>'
        f'<p class="muted">{tr("Проверь сам: помогает ли вопрос выбрать действие, не додумывая причину?")}</p>'
    )


def chapter_timeline(state):
    evidence = state.evidence
    direction_done = any(key in evidence for key in BRANCHES)
    first_nodes = (
        ("baseline", "Точка старта", bool(state.baseline), "#route-baseline"),
        (FIRST, "Уточнить проблему с отчётом", FIRST in evidence, "#route-first"),
        (TRANSFER, "Ответить на новый запрос", TRANSFER in evidence, "#route-compare"),
        ("direction", "Пройти практику по выбранному направлению", direction_done, "#route-choice"),
    )
    active = ("baseline" if not state.baseline else state.next_case if state.next_case not in BRANCHES
              else "direction")
    if active is None and not direction_done:
        active = "direction"

    def stage(number, title, milestone, nodes, complete=None):
        listed = []
        for i, (key, name, done, target) in enumerate(nodes, 1):
            status = "done" if done else "next" if key == active else "locked"
            label = (
                f'<span class="chapter-dot" aria-hidden="true"></span><span class="chapter-index">{i:02d}</span>'
                f'<strong>{tr(name)}</strong><small>{tr(NODE_STATUS[status])}</small>'
            )
            if status != "locked":
                current = ' aria-current="step"' if status == "next" else ""
                if status == "next" and key not in {"baseline", "direction"}:
                    target = "#route-next"
                elif status == "next" and state.next_case in BRANCHES:
                    target = "#route-next"
                label = f'<a href="{target}"{current}>{label}</a>'
            else:
                label = f'<span class="chapter-node-label">{label}</span>'
            listed.append(f'<li data-chapter-step="{key}" class="is-{status}">{label}</li>')
        count = sum(node[2] for node in nodes)
        reached = (count == len(nodes)) if complete is None else complete
        running = any(node[0] == active for node in nodes)
        status = "done" if reached else "next" if running else "locked"
        return (
            f'<details class="chapter is-{status}" {"open" if running else ""}>'
            f'<summary><span class="chapter-number">{number}</span><span>'
            f'<strong>{tr(title)}</strong><small>{count}/{len(nodes)} · {tr(NODE_STATUS[status])}</small></span></summary>'
            f'<ol class="chapter-steps">{"".join(listed)}</ol>'
            f'<p class="chapter-milestone"><span aria-hidden="true">◇</span>'
            f'<strong>{tr("Веха:")}</strong> {tr(milestone)}</p></details>'
        )

    opening = stage("01", "От жалобы к ясной задаче", "Разобранный запрос", first_nodes)
    later = "".join(stage(number, title, milestone, tuple(
        (key, CASES[key].label, key in evidence,
         _attempt_link(evidence[key]) if key in evidence else "#route-next") for key in steps
    )) for number, title, milestone, steps in CHAPTERS)
    complete = sum(key in evidence for key in (FIRST, TRANSFER, *ADVANCED)) + direction_done
    total = 3 + len(ADVANCED)
    checkpoints = sum(key in evidence for key in ("support-triage", "support-close")) + direction_done
    return (
        '<section class="chapter-route" aria-labelledby="chapter-title">'
        f'<div class="chapter-head"><div><p class="eyebrow">{tr("ЛИНИЯ РАЗВИТИЯ")}</p>'
        f'<h2 id="chapter-title">{tr("Три главы практики")}</h2></div>'
        f'<div class="chapter-count"><strong>{complete}/{total}</strong> {tr("заданий")}'
        f'<br><small>{checkpoints}/3 {tr("вех")}</small></div></div>'
        f'<progress value="{complete}" max="{total}" aria-label="{tr("Выполненные задания")}"></progress>'
        f'{opening}{later}</section>'
    )


def chapter_results(state):
    if ADVANCED[-1] not in state.evidence:
        return ""
    first, final = state.evidence[FIRST], state.evidence[ADVANCED[-1]]
    return (
        '<section class="panel chapter-results" aria-labelledby="chapter-result-title">'
        f'<p class="eyebrow">{tr("ИТОГ МАРШРУТА")}</p>'
        f'<h2 id="chapter-result-title">{tr("От первого вопроса до итогового отчёта")}</h2>'
        f'<div class="personal-comparison"><article><h3>{tr("Первый ответ")}</h3>'
        f'<blockquote>{escape(first.answers[1])}</blockquote></article>'
        f'<article><h3>{tr("Финальный результат")}</h3><blockquote>{escape(final.answers[0])}</blockquote>'
        f'<a href="{_attempt_link(final)}">{tr("Открыть полный ответ")}</a></article></div></section>'
    )


def route_page(state):
    header = (
        '<section class="personal-hero">'
        f'<p class="eyebrow">{tr("МОЙ МАРШРУТ / ЦЕЛЬ")}</p>'
        f'<h1>{tr("Первый шаг в техподдержку")}</h1>'
        f'<p class="muted">{tr("Научиться превращать жалобу в понятную задачу.")}</p>'
        '<span class="route-ornament personal-ornament" aria-hidden="true"></span></section>'
    )
    if state.baseline is None:
        baseline = (
            f'<p>{tr("Отметь, что уже умеешь, и сохрани первый срез.")}</p>'
            f'{cta(BASELINE_URL, "Отметить навыки на старте")}'
        )
    else:
        baseline = (
            f'<p>{tr("Первый срез сохранён:")} <strong>{len(state.baseline.skills)}</strong> '
            f'{tr("отмечено")} · <time datetime="{escape(state.baseline.date)}">'
            f'{escape(state.baseline.date[:10])}</time></p>'
            f'<a href="{escape(BASELINE_URL)}">{tr("Открыть отправную точку")}</a>'
        )
    items = [_step("Точка старта", baseline, anchor="route-baseline",
                   style="" if state.baseline else "is-next", number="01 · ")]
    first = state.evidence.get(FIRST)
    transfer = state.evidence.get(TRANSFER)
    next_case = state.next_case

    if first:
        evidence = (
            f'<p>{tr("Твой уточняющий вопрос:")} <q>{escape(first.answers[1][:180])}</q></p>'
            f'<a href="{_attempt_link(first)}">{tr("Открыть сохранённый ответ")}</a>'
        )
        items.append(_step("Уже сделано", evidence, anchor="route-first", number="02 · "))

    if state.baseline and next_case:
        if next_case == FIRST:
            heading, action, reason = (
                "Уточнить проблему с отчётом",
                "Отдели известные факты от предположений и задай один вопрос.",
                "Так проще понять проблему, не угадывая её причину.",
            )
        elif next_case == TRANSFER:
            heading, action, reason = (
                "Ответить на новый запрос",
                "Уточни один факт, предложи действие и объясни, что будет дальше.",
                "Потренируйся на другом примере без подсказки.",
            )
        elif next_case in BRANCHES:
            heading, action = BRANCHES[next_case]
            reason = "Это направление ты выбрал сам."
        else:
            heading = CASES[next_case].label
            action = CASES[next_case].request
            reason = "Сохрани ответ и пройди самопроверку, чтобы открыть следующий шаг."
        practice = (
            '<div class="personal-next">'
            f'<h2>{tr(heading)}</h2><p>{tr(action)}</p>'
            f'<p class="muted">{tr("Зачем:")} {tr(reason)}</p>'
            f'{cta(case_url(next_case), "Открыть упражнение")}</div>'
        )
        items.append(_step("Следующий шаг", practice, anchor="route-next",
                           style="is-next", number="03 · " if first else "02 · "))

    if transfer:
        items.append(_step("Результат практики", comparison(first, transfer), anchor="route-compare"))

    if state.baseline:
        options = []
        for key, (name, description) in BRANCHES.items():
            active = state.choice == key
            status = (tr("Попытка сохранена") if key in state.evidence else
                      tr("Твой выбор") if active else "")
            if state.can_choose:
                control = (
                    f'<form method="post" action="/route"><button name="direction" value="{key}"'
                    f'{" disabled" if active else ""}>{tr(name)}</button></form>'
                )
            else:
                control = f'<strong>{tr(name)}</strong>'
            options.append(
                f'<div class="personal-option">{control}<p>{tr(description)}</p>'
                + (f'<small>{status}</small>' if status else "")
                + (f'<p><a href="{_attempt_link(state.evidence[key])}">{tr("Открыть сохранённый ответ")}</a></p>'
                   if key in state.evidence else "")
                + '</div>'
            )
        hint = "" if state.can_choose else f'<p class="muted">{tr("Выбор откроется после первых двух практик.")}</p>'
        items.append(_step("Дальше · Выбор за тобой", hint + f'<div class="personal-fork">{"".join(options)}</div>',
                           anchor="route-choice"))
    lead = "route-next" if next_case else "route-baseline" if not state.baseline else (
        "route-choice" if not any(key in state.evidence for key in BRANCHES) else ""
    )
    lead_items = "".join(item for item in items if lead and f'id="{lead}"' in item)
    rest = "".join(item for item in items if not lead or f'id="{lead}"' not in item)
    primary = f'<ol class="personal-flow chapter-current">{lead_items}</ol>' if lead_items else ""
    previous = (
        f'<details class="practice-lens" open><summary>{tr("Детали и сохранённые ответы")}</summary>'
        f'<ol class="personal-flow">{rest}</ol></details>' if rest else ""
    )
    return (
        f'{header}{primary}{chapter_timeline(state)}{chapter_results(state)}{previous}'
        f'<details class="practice-lens"><summary>{tr("Граф развилки")}</summary>{route_diagram(state)}</details>'
        f'{practice_lens(state)}<footer>{tr("Здесь видны твои действия и ответы, а не оценка пригодности к профессии.")}</footer>'
    )
