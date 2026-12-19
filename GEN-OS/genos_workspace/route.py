"""The first personal route: a small curated graph applied to actual local evidence."""

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

from .i18n import tr
from .practice import case_url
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


def _step(marker, body, *, style="", number=""):
    return (
        f'<li class="personal-node {style}"><span class="eyebrow">'
        f'{escape(number)}{tr(marker)}</span>{body}</li>'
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
    items = [_step("Точка старта", baseline, style="" if state.baseline else "is-next", number="01 · ")]
    first = state.evidence.get(FIRST)
    transfer = state.evidence.get(TRANSFER)
    next_case = FIRST if not first else TRANSFER if not transfer else state.choice
    if next_case in state.evidence:
        next_case = None

    if first:
        evidence = (
            f'<p>{tr("Твой уточняющий вопрос:")} <q>{escape(first.answers[1][:180])}</q></p>'
            f'<a href="{_attempt_link(first)}">{tr("Открыть сохранённый ответ")}</a>'
        )
        items.append(_step("Уже сделано", evidence, number="02 · "))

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
        items.append(_step("Следующий шаг", practice, style="is-next", number="03 · " if first else "02 · "))

    if transfer:
        report = (
            f'<h2>{tr("Сравни два ответа")}</h2>'
            f'<p><a href="{_attempt_link(first)}">{tr("Первый ответ")}</a> · '
            f'<a href="{_attempt_link(transfer)}">{tr("Новая ситуация")}</a></p>'
            f'<p class="muted">{tr("Проверь сам: помогает ли вопрос выбрать действие, не додумывая причину?")}</p>'
        )
        items.append(_step("Результат практики", report))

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
        items.append(_step("Дальше · Выбор за тобой", hint + f'<div class="personal-fork">{"".join(options)}</div>'))
    return (
        f'{header}<ol class="personal-flow">{"".join(items)}</ol>'
        f'<footer>{tr("Здесь видны твои действия и ответы, а не оценка пригодности к профессии.")}</footer>'
    )
