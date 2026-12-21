"""Build a plan from an occupation, the user's self-assessment, and optional market evidence."""

from dataclasses import dataclass
from html import escape
import json
from pathlib import Path
from urllib.parse import parse_qs, urlencode

from . import vectors
from .catalog import Profession
from .i18n import tr
from .learning import _url
from .market_view import fields as market_fields
from . import competency_map, material_finder, work_practice

PATH = "/growth"
LAST = "growth-last-target-v1"


def focus_key(role):
    return f"growth-focus-v1:{role}"


def evidence_key(skill):
    return f"growth-skill:{skill}"


def link(role, market=None):
    params = {"role": role.removeprefix("onet:")}
    if market is not None:
        params.update(zip(("market", "since", "until"), market, strict=True))
    return PATH + "?" + urlencode(params)


def load_methods(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"methods", "skills"}:
        raise ValueError("Expected learning methods and skill bindings")
    methods, skills = data["methods"], data["skills"]
    if not isinstance(methods, dict) or not isinstance(skills, dict):
        raise ValueError("Expected catalogue objects")
    for row in methods.values():
        if (not isinstance(row, dict) or set(row) != {"provider", "url", "title", "practice", "check"}
                or any(not isinstance(value, str) or not value.strip() or len(value) > 650
                       for value in row.values())):
            raise ValueError("Invalid learning method")
        _url(row["url"])
    result = {}
    for skill, key in skills.items():
        if not skill.startswith(("esco:skill:", "onet:tool:", "onet:skill:")) or not isinstance(key, str) or key not in methods:
            raise ValueError("Invalid skill binding")
        result[skill] = methods[key]
    return result


METHODS = load_methods(Path(__file__).with_name("growth_methods.json"))


@dataclass(frozen=True)
class Plan:
    profession: Profession
    known: tuple
    missing: tuple
    assessed: bool
    focus: str | None
    mentions: dict
    advertisements: int
    sample: tuple | None

    @property
    def suggested(self):
        return next((skill for skill in self.missing if skill.key in METHODS), None)


def build_plan(profession, history, focus=None, details=None, sample=None):
    inventory = profession.skills
    # An explicit zero-skill snapshot is valid. No snapshot does not mean no competence.
    marked = set(history[-1].skills) if history else set()
    known = tuple(skill for skill in inventory if skill.key in marked)
    demand = {row["id"]: row["mentions"] for row in details["observed_skills"]} if details else {}

    def order(skill):
        return (-demand.get(skill.key, 0), skill.kind != "essential",
                skill.key not in METHODS, skill.name.casefold(), skill.key)

    missing = tuple(sorted((s for s in inventory if s.key not in marked), key=order)) if history else ()
    return Plan(profession, known, missing, bool(history), focus if any(s.key == focus for s in missing) else None,
                demand, details["vacancies"] if details else 0, sample)


def describe_sample(snapshot, role, query):
    if snapshot is None:
        return None, None
    scope, since, until, _ = market_fields(query)
    market_role = role if role.startswith("esco:") else "onet:" + role
    try:
        card = snapshot.detail(market_role, scope, since, until)
    except ValueError:  # The market snapshot can use a different edition.
        return None, (scope, since, until)
    return card, (scope, since, until)


def parse_role(query):
    return parse_qs(query[:2048], max_num_fields=6).get("role", [""])[0].removeprefix("onet:")


def assessment_link(role, sample):
    params = {"role": role, "from_growth": "1"}
    if sample:
        params.update(zip(("market", "since", "until"), sample, strict=True))
    return escape("/?" + urlencode(params) + "#baseline")


def _method(method):
    if method is None:
        return (
            f'<p class="muted">{tr("Для этого навыка ещё нет проверенного учебного материала или задания.")}</p>'
            f'<p>{tr("Найди пример применения и реши, какой результат можно показать. Для регулируемых профессий выбирай обучение с квалифицированным наставником.")}</p>'
        )
    return (
        f'<p class="eyebrow">{tr("МАТЕРИАЛ → ПРАКТИКА → САМОПРОВЕРКА")}</p>'
        '<ol class="growth-method">'
        f'<li><strong>{tr("Посмотри")}</strong> <a target="_blank" rel="noopener noreferrer" '
        f'href="{escape(method["url"])}" hreflang="en">{tr(method["title"])} ↗</a>'
        f'<small>{escape(method["provider"])} · {tr("На английском")}</small></li>'
        f'<li><strong>{tr("Попробуй")}</strong> {tr(method["practice"])}</li>'
        f'<li><strong>{tr("Проверь")}</strong> {tr(method["check"])}</li></ol>'
    )



def _work_log(records, action, skill):
    journal = ""
    if records:
        first, latest = records[0], records[-1]
        journal = (
            f'<details class="growth-log" open><summary>{tr("Твои сохранённые результаты")}</summary>'
            f'<p><strong>{tr("Первая запись")}</strong><br>{escape(first.answers[0])}</p>'
            + (f'<p><strong>{tr("Последняя запись")}</strong><br>{escape(latest.answers[0])}</p>'
               if first.id != latest.id else "") + '</details>'
        )
    return (
        journal + f'<form method="post" action="{action}" class="growth-work">'
        f'<input type="hidden" name="skill" value="{escape(skill)}">'
        f'<label for="growth-result">{tr("Что получилось на практике?")}</label>'
        f'<textarea id="growth-result" name="result" rows="3" minlength="8" maxlength="600" required></textarea>'
        f'<p class="muted">{tr("Используй учебный пример без персональных данных. Запись не подтверждает освоение навыка.")}</p>'
        f'<button>{tr("Сохранить результат практики")}</button></form>'
    )


def _saved_work(plan, records):
    by_key = {}
    for entry in records:
        by_key.setdefault(entry.case, []).append(entry)
    rows = []
    for skill in plan.profession.skills:
        work = by_key.get(evidence_key(skill.key), ())
        if not work or skill.key == plan.focus:
            continue
        last = work[-1]
        rows.append(f'<li><strong>{escape(skill.name)}</strong><p>{escape(last.answers[0])}</p></li>')
    if not rows:
        return ""
    return (f'<details class="growth-log"><summary>{tr("Результаты по другим навыкам")}</summary>'
            f'<ul>{"".join(rows)}</ul></details>')

def render(plan, action, records=(), *, vector_mode="balance"):
    role = plan.profession.key
    assess = assessment_link(role, plan.sample)
    hero = (
        f'<section class="personal-hero transfer-hero"><p class="eyebrow">GEN–OS / {tr("РАЗВИТИЕ")}</p>'
        f'<h1>{tr("Мой план развития")}</h1><p>{escape(plan.profession.title)}</p>'
        f'<p><a class="route-cta" href="/opportunities?{escape(urlencode({"role":role}))}">'
        f'{tr("Открыть дерево возможностей")}</a></p>'
        '<span class="route-ornament personal-ornament" aria-hidden="true"></span></section>'
    )
    if role in competency_map.DATA:
        hero += f'<p><a href="{competency_map.link(role)}">{tr("Карта требований и компетенций")}</a></p>'
    if not plan.profession.skills:
        return hero + f'<p>{tr("В справочнике нет связанных навыков для этой профессии.")}</p>'
    if not plan.assessed:
        return hero + (
            f'<section class="panel growth-focus"><h2>{tr("Сначала отметь, что уже умеешь")}</h2>'
            f'<p>{tr("Без самооценки мы не знаем, чего тебе не хватает.")}</p>'
            f'<a class="route-cta" href="{assess}">{tr("Открыть самооценку")}</a></section>'
        )
    saved_work = _saved_work(plan, records)
    summary = (
        f'<p class="growth-summary">{tr("Отмечено в самооценке:")} <strong>{len(plan.known)}</strong> · '
        f'{tr("Не отмечено:")} <strong>{len(plan.missing)}</strong> · '
        f'<a href="{assess}">{tr("Обновить самооценку")}</a></p>'
    )
    if not plan.missing:
        return hero + summary + (
            f'<section class="panel"><h2>{tr("Все навыки отмечены")}</h2>'
            f'<p>{tr("Это твоя самооценка, не подтверждение квалификации.")}</p>{saved_work}</section>'
        )

    vector = vectors.build(plan.missing, plan.known, plan.mentions, plan.advertisements, plan.focus, METHODS, vector_mode)
    graph = vectors.render(plan, vector, METHODS, action)
    action = escape(action + ("&" if "?" in action else "?") + urlencode({"vector": vector.mode}))

    def options(selected):
        return "".join(
            f'<option value="{escape(skill.key)}"{" selected" if selected == skill.key else ""}>'
            f'{escape(skill.name)}</option>' for skill in plan.missing
        )

    selected = next((skill for skill in plan.missing if skill.key == plan.focus), None)
    first = tuple(skill for _, skill in vector.cycles[0].nodes()) if vector.cycles else ()
    first_ids = {skill.key for skill in first}
    ready = next((skill for skill in plan.missing if skill.key in first_ids and skill.key in METHODS), None)
    plain = next((skill for skill in plan.missing if skill.key in first_ids), None)
    candidate = selected or ready or plain or plan.suggested or plan.missing[0]
    evidence = (
        f'<p class="muted">{tr("Упоминаний в выборке:")} <strong>{plan.mentions.get(candidate.key, 0)} / '
        f'{plan.advertisements}</strong> · {escape(plan.sample[0])} ({escape(plan.sample[1])} → '
        f'{escape(plan.sample[2])}). {tr("Упоминание навыка не означает, что он обязателен.")}</p>'
        if plan.advertisements and plan.sample else
        f'<p class="muted">{tr("Рыночных данных для этой выборки нет. Порядок опирается на справочник и наличие материалов.")}</p>'
    )
    why = (
        f'<p class="muted">{tr("Первый приоритетный навык, для которого уже есть готовая практика.")}</p>'
        if not selected and ready and candidate != plan.missing[0] else ""
    )
    related_study = work_practice.skill_resources(role, candidate.key)
    focus = (
        f'<section class="panel growth-focus" id="growth-focus"><p class="eyebrow">'
        f'{tr("ТВОЙ ФОКУС" if selected else "С ЧЕГО НАЧАТЬ")}</p><h2>{escape(candidate.name)}</h2>{evidence}{why}'
        + (_method(METHODS.get(candidate.key)) if not related_study or candidate.key in METHODS else "")
        + material_finder.link(role=role, skill=candidate.key)
        + related_study
        + (_work_log(tuple(r for r in records if r.case == evidence_key(selected.key)), action, selected.key)
           if selected else
           f'<form method="post" action="{action}"><button name="focus" value="{escape(candidate.key)}">'
           f'{tr("Выбрать этот навык")}</button></form>')
        + '</section>'
    )
    rows = "".join(
        f'<li><span>{escape(skill.name)}</span>'
        + (f'<small>{tr("Упоминаний в выборке:")} {plan.mentions[skill.key]}</small>'
           if skill.key in plan.mentions else "")
        + '</li>' for skill in plan.missing[:8]
    )
    return (
        hero + summary + graph + focus + f'<section class="panel"><h2>{tr("Что ещё развивать")}</h2>'
        f'<p class="muted">{tr("Навыки упорядочены по упоминаниям в выбранной выборке, затем по справочнику.")}</p>'
        f'<ol class="growth-list">{rows}</ol><details><summary>{tr("Выбрать другой навык")}</summary>'
        f'<form class="growth-picker" method="post" action="{action}">'
        f'<label for="growth-picker">{tr("Следующий навык")}</label>'
        f'<select id="growth-picker" name="focus">{options(candidate.key)}</select>'
        f'<button>{tr("Сохранить фокус")}</button></form></details>{saved_work}</section>'
    )
