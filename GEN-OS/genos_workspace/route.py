"""The first personal route: a small curated graph applied to actual local evidence."""

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

from .i18n import tr
from .practice import PARTS, case_url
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
BASELINE_URL = "/?" + urlencode({"role": ROLE}) + "#baseline"


@dataclass(frozen=True)
class RouteState:
    baseline: Snapshot | None
    evidence: dict[str, Attempt]
    choice: str | None

    def can_open(self, case):
        if case not in PREREQUISITES or not self.baseline:
            return False
        if not all(parent in self.evidence for parent in PREREQUISITES[case]):
            return False
        return case not in BRANCHES or self.choice == case or case in self.evidence

    @property
    def next_case(self):
        if not self.baseline:
            return None
        candidate = FIRST if FIRST not in self.evidence else (
            TRANSFER if TRANSFER not in self.evidence else self.choice
        )
        return candidate if candidate not in self.evidence else None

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
        parents = PREREQUISITES[item.case]
        if all(key in evidence for key in parents):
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

    states = {case: status(case) for case in PREREQUISITES}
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
        f'<p class="eyebrow">{tr("КАРТА ШАГОВ")}</p><h2 id="diagram-title">{tr("Как устроен твой маршрут")}</h2>'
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
        else:
            heading, action = BRANCHES[next_case]
            reason = "Это направление ты выбрал сам."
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
    return (
        f'{header}{route_diagram(state)}{practice_lens(state)}<ol class="personal-flow">{"".join(items)}</ol>'
        f'<footer>{tr("Здесь видны твои действия и ответы, а не оценка пригодности к профессии.")}</footer>'
    )
