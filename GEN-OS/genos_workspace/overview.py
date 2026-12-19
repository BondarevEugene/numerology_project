"""Personal progress: show recorded work without turning it into skill scores."""

from dataclasses import dataclass
from html import escape

from . import skill_route
from .i18n import tr
from .practice import CASES
from .route import ADVANCED, BRANCHES, FIRST, TRANSFER, route_state
from .transfer import TRACKS

SUPPORT_STEPS = 3 + len(ADVANCED)


@dataclass(frozen=True)
class TrackProgress:
    title: str
    href: str
    done: int
    total: int
    started: bool
    next_step: str


def tracks(store, profile):
    attempts = store.attempts(profile)
    state = route_state(store, profile, attempts=attempts)
    support_done = sum(k in state.evidence for k in (FIRST, TRANSFER, *ADVANCED))
    support_done += int(any(k in state.evidence for k in BRANCHES))
    if not state.baseline:
        support_next = "Сохрани отправную точку"
    elif state.next_case:
        support_next = CASES[state.next_case].label
    elif support_done < SUPPORT_STEPS:
        support_next = "Выбери направление"
    else:
        support_next = "Посмотри результат"
    yield TrackProgress("Специалист поддержки", "/route", support_done, SUPPORT_STEPS,
                        bool(state.baseline), support_next)

    for route in skill_route.ROUTES.values():
        draft, revision = skill_route.versions(route, attempts)
        mode = skill_route.selected(store, profile, route.start_key, route.start)
        following = skill_route.selected(store, profile, route.next_key, route.next) if revision else None
        next_step = (
            "Доработать итог" if following else "Выбери, что улучшить дальше" if revision
            else "Обнови работу после изменения" if draft else "Подготовь первую версию" if mode
            else "Выбери отправную точку"
        )
        yield TrackProgress(TRACKS[route.slug].title, route.url, int(bool(draft)) + int(bool(revision)),
                            2, bool(mode or draft), next_step)


def panel(track):
    status = ("Практики выполнены" if track.done == track.total else
              "В работе" if track.started else "Не начат")
    action = "Открыть маршрут" if track.started else "Начать маршрут"
    return (
        '<article class="panel progress-card">'
        f'<p class="progress-state{" is-active" if track.started else ""}">{tr(status)}</p>'
        f'<h2>{tr(track.title)}</h2>'
        f'<p class="progress-count"><strong>{track.done} / {track.total}</strong> {tr("практик")}</p>'
        f'<progress value="{track.done}" max="{track.total}" aria-label="{tr("Выполненные практики")}"></progress>'
        f'<p class="progress-next"><small>{tr("Следующий шаг")}</small>{tr(track.next_step)}</p>'
        f'<a class="route-cta" href="{escape(track.href)}" aria-label="{tr(action)}: {tr(track.title)}">{tr(action)}</a>'
        '</article>'
    )


def render(store, profile):
    routes = tuple(tracks(store, profile))
    # Started routes with unfinished practices first; stable authoring order within groups.
    ordered = sorted(routes, key=lambda row: (not row.started, row.done == row.total))
    return (
        '<section class="personal-hero transfer-hero progress-hero">'
        f'<p class="eyebrow">GEN–OS / {tr("МОЙ МАРШРУТ")}</p><h1>{tr("Мой прогресс")}</h1>'
        f'<p>{tr("Посмотри, где остановился и какие задания уже сохранил.")}</p>'
        '<span class="route-ornament personal-ornament" aria-hidden="true"></span></section>'
        '<div class="progress-grid">' + "".join(panel(row) for row in ordered) + '</div>'
        '<section class="panel progress-note">'
        f'<h2>{tr("Отправная точка и изменения")}</h2>'
        f'<p>{tr("В истории видны твои отметки на старте и сейчас. Выполненные практики не равны оценке навыка.")}</p>'
        f'<a href="/history">{tr("Открыть историю")}</a></section>'
    )
