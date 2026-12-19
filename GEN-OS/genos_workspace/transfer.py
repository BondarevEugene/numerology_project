"""One authored handoff pattern, with reusable route mechanics and separate evidence."""

from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

from .i18n import tr

TRANSFER_URL = "/transfer"
LIFECOMP_URL = (
    "https://joint-research-centre.ec.europa.eu/scientific-activities/key-competences-lifelong-learning/"
    "lifecomp/lifecomp-conceptual-reference-model_en"
)
ESCO_SKILL_URI = "http://data.europa.eu/esco/skill/"
ESCO_SKILL_PAGE = "https://esco.ec.europa.eu/en/classification/skill"
STEPS = ("draft", "update")


@dataclass(frozen=True)
class Track:
    role: str
    title: str
    artifact: str
    skill: str
    esco_id: str
    briefs: tuple[tuple[str, str], tuple[str, str]]
    rubric: tuple[str, str, str]
    context_note: str = ""


TRACKS = {
    "design3d": Track(
        "27-1024.00", "Передача 3D-проекта", "Паспорт сцены", "Документировать ход проекта",
        "4d38b095-6730-4157-9807-8049dd7b43b8",
        (
            ("Коллега продолжит работу над сценой завтра.",
             "Учебные файлы: scene_v03.blend — рабочая версия; preview.png — черновой рендер. Папка textures не передана. Следующий шаг: восстановить связи с текстурами."),
            ("Между двумя сменами появилась новая версия.",
             "scene_v04.blend заменил v03; ссылка на рабочую сцену изменилась. Текстуры теперь в папке assets/textures, но рендер не проверяли. Обнови запись: что теперь актуально, кто проверяет рендер и что остаётся неизвестным."),
        ),
        ("Названы актуальная версия сцены и состояние ресурсов.",
         "Коллеге понятны следующий шаг и его ответственный.",
         "Непроверенный рендер или недостающие ресурсы не выданы за готовый результат."),
    ),
    "clinic-admin": Track(
        "43-6013.00", "Передача смены в клинике", "Записка для администратора", "Административные задачи в медицинской среде",
        "49ef9f4c-3577-4780-ba2f-d068d1cde7bb",
        (
            ("Администратор следующей смены принимает открытые задачи.",
             "В учебном примере переговорную подготовили. Поставка канцелярии ещё не подтверждена. Следующая смена должна уточнить статус у хозяйственной службы."),
            ("К началу новой смены изменился статус поставки.",
             "Хозяйственная служба подтвердила получение коробок, но сверку количества ещё не провели. Обнови записку: что подтверждено, кто сверяет количество и что пока не закрыто."),
        ),
        ("Различены подтверждённые административные факты и открытые задачи.",
         "Записка называет следующий шаг и его ответственного.",
         "В записке нет данных пациентов, а неподтверждённое остаётся отмеченным."),
        "Учебная административная ситуация. Не вводи данные пациентов и не описывай лечение.",
    ),
}
STEP_TITLES = {
    "draft": "Подготовь передачу",
    "update": "Обнови передачу после изменения",
}
PROMPTS = (
    "Зафиксируй состояние работы",
    "Передай следующий шаг и ответственного",
    "Укажи, что не проверено или что нельзя передавать",
)
CASES_BY_TRACK = {
    slug: tuple(f"handoff-{slug}-{step}" for step in STEPS) for slug in TRACKS
}
CASE_INDEX = {
    case: (slug, index) for slug, cases in CASES_BY_TRACK.items() for index, case in enumerate(cases)
}


@dataclass(frozen=True)
class TrackState:
    evidence: dict

    @classmethod
    def from_attempts(cls, attempts):
        evidence = {}
        for record in attempts:
            if record.case not in CASE_INDEX:
                continue
            slug, index = CASE_INDEX[record.case]
            parents = CASES_BY_TRACK[slug][:index]
            if all(parent in evidence for parent in parents):
                evidence[record.case] = record
        return cls(evidence)

    def can_open(self, case):
        slug, index = CASE_INDEX[case]
        return all(parent in self.evidence for parent in CASES_BY_TRACK[slug][:index])

    def next_case(self, slug):
        return next((case for case in CASES_BY_TRACK[slug] if case not in self.evidence), None)


def _vector():
    return (
        '<svg class="transfer-vector" viewBox="0 0 640 104" preserveAspectRatio="none" aria-hidden="true">'
        '<path d="M80 104V81H320V35M560 104V81H320" class="transfer-related"/>'
        '<circle cx="80" cy="98" r="4"/><circle cx="560" cy="98" r="4"/>'
        '<path d="m320 28 7 7-7 7-7-7z" class="transfer-junction"/></svg>'
    )


def overview(state, case_url, route_urls):
    cards = []
    for slug, track in TRACKS.items():
        steps = []
        next_case = state.next_case(slug)
        for case, step in zip(CASES_BY_TRACK[slug], STEPS, strict=True):
            title = tr(STEP_TITLES[step])
            item = state.evidence.get(case)
            if item:
                href = escape(case_url(case) + "&attempt=" + str(item.id) + "#practice-result")
                control = f'<a href="{href}">{title}</a><small>{tr("Попытка сохранена")}</small>'
                status = "done"
            elif case == next_case and state.can_open(case):
                control = f'<a class="route-cta" aria-current="step" href="{case_url(case)}">{title}</a>'
                status = "next"
            else:
                control = f'<strong>{title}</strong><small>{tr("Пока закрыто")}</small>'
                status = "locked"
            steps.append(f'<li data-transfer-step="{case}" class="is-{status}">{control}</li>')
        artifact = ""
        if result := state.evidence.get(CASES_BY_TRACK[slug][-1]):
            artifact = (
                '<details class="transfer-result">'
                f'<summary>{tr("Посмотреть итог")}</summary>'
                f'<dl class="practice-record">{"".join(f"<dt>{tr(prompt)}</dt><dd>{escape(value)}</dd>" for prompt, value in zip(PROMPTS, result.answers, strict=True))}</dl></details>'
            )
        skill_href = ESCO_SKILL_PAGE + "?" + urlencode({"uri": ESCO_SKILL_URI + track.esco_id})
        personal = (f'<p><a class="route-cta" href="{escape(route_urls[slug])}">{tr("Построить маршрут по своему опыту")}</a></p>'
                    if slug in route_urls else "")
        cards.append(
            f'<article class="transfer-track" data-transfer-track="{slug}"><h2>{tr(track.title)}</h2>'
            f'<p><span class="eyebrow">{tr("РЕЗУЛЬТАТ")}</span> <strong>{tr(track.artifact)}</strong></p>'
            f'<p class="transfer-source"><a href="{escape(skill_href)}">{tr(track.skill)}</a>'
            ' <small>ESCO</small></p>'
            f'<ol class="transfer-steps">{"".join(steps)}</ol>{artifact}{personal}</article>'
        )
    return (
        '<section class="personal-hero transfer-hero">'
        f'<p class="eyebrow">{tr("ПЕРЕНОСИМЫЙ НАВЫК")}</p><h1>{tr("Один навык. Две профессии.")}</h1>'
        f'<p class="muted">{tr("Передай работу так, чтобы другой человек мог продолжить без догадок.")}</p>'
        '<span class="route-ornament personal-ornament" aria-hidden="true"></span></section>'
        '<section class="transfer-board" aria-labelledby="transfer-skill">'
        f'<div class="transfer-core"><p class="eyebrow">LIFECOMP · S2</p><h2 id="transfer-skill">{tr("Коммуникация")}</h2>'
        f'<p><a href="{LIFECOMP_URL}">{tr("Рамка Еврокомиссии")}</a> · {tr("Связь с заданиями определена GEN-OS")}</p></div>'
        f'{_vector()}<div class="transfer-paths">{"".join(cards)}</div>'
        f'<p class="transfer-legend"><span class="transfer-dashed" aria-hidden="true"></span>'
        f'{tr("Пунктир: общий навык, не условие доступа.")} '
        f'<span class="transfer-solid" aria-hidden="true"></span>{tr("Сплошная линия: сначала сохрани предыдущий шаг.")}</p>'
        f'<p class="muted">{tr("Маршруты независимы. Самопроверка отмечает практику, а не профессиональную квалификацию.")}</p></section>'
    )
