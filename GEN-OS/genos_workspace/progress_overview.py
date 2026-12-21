"""Read-only, account-scoped progress summary. No health values or saved answers are loaded."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from html import escape

from . import learning_chapter, route, start_week
from .i18n import current_locale, tr
from .practice import case_url
from .progress import AccountProfile, Attempt, Snapshot
from .start_week_catalog import TASKS

PATH = "/progress"
START_WEEK = start_week.PATH

_WORDS = {
    "title": ("Мой прогресс", "Мій прогрес", "My progress"),
    "intro": ("Что уже сохранено, что осталось и какой шаг можно сделать дальше. Выполненное действие не подтверждает мастерство.",
              "Що вже збережено, що залишилося і який крок можна зробити далі. Виконана дія не підтверджує майстерність.",
              "See what's saved, what's left and what you can do next. Completing an action does not prove mastery."),
    "next": ("Следующий шаг", "Наступний крок", "Next step"),
    "today": ("Открыть задачу на сегодня", "Відкрити завдання на сьогодні", "Open today's task"),
    "today_why": ("На сегодня в твоей неделе осталась незавершённая задача.",
                  "На сьогодні у твоєму тижні залишилося незавершене завдання.",
                  "Your weekly plan has an unfinished task scheduled for today."),
    "resume": ("Продолжить начатую главу", "Продовжити розпочатий розділ", "Continue a chapter"),
    "resume_why": ("У тебя уже сохранены шаги, и следующий шаг доступен.",
                   "У тебе вже є збережені кроки, і наступний крок доступний.",
                   "You have saved steps and the next step is unlocked."),
    "route_next": ("Продолжить учебный маршрут", "Продовжити навчальний маршрут", "Continue the practice route"),
    "route_why": ("Сохранённый результат открывает следующую практику в учебном маршруте.",
                  "Збережений результат відкриває наступну практику в навчальному маршруті.",
                  "The next practice in this route is ready based on your saved progress."),
    "choose_branch": ("Выбрать ветку маршрута", "Вибрати гілку маршруту", "Choose a branch"),
    "choose_why": ("Подготовительные задания уже сохранены; теперь выбери, что потренировать.",
                   "Підготовчі завдання вже збережено; тепер вибери, що потренувати.",
                   "Your preparation is saved; now choose what to practice."),
    "build": ("Собрать неделю практики", "Скласти тиждень практики", "Build a practice week"),
    "build_why": ("Активной недели нет: выбери направления и начни с одного небольшого действия.",
                  "Активного тижня немає: вибери напрями й почни з однієї невеликої дії.",
                  "There is no active week. Choose your focus and start with one small action."),
    "plan_open": ("Посмотреть план недели", "Переглянути план тижня", "View the weekly plan"),
    "plan_why": ("На сегодня нет задач, ожидающих отметки. Можно посмотреть следующие дни.",
                 "На сьогодні немає завдань, що чекають позначки. Можна переглянути наступні дні.",
                 "No tasks need a check-in today. You can review the days ahead."),
    "plan_paused": ("Вернуться к неделе практики", "Повернутися до тижня практики", "Return to the practice week"),
    "paused_why": ("Твоя неделя на паузе. Возобнови её, только если сейчас удобно.",
                   "Твій тиждень на паузі. Віднови його, лише якщо зараз зручно.",
                   "Your week is paused. Resume it only if now is a good time."),
    "open_progress": ("Открыть весь прогресс", "Відкрити весь прогрес", "View all progress"),
    "skills_history": ("История самооценки навыков", "Історія самооцінювання навичок", "Skill self-assessment history"),
    "goals": ("Цели и шаги", "Цілі й кроки", "Goals and steps"),
    "weekly_focus": ("Выбранный приоритет недели", "Обраний пріоритет тижня", "Chosen focus for the week"),
    "practice_goal": ("Учебная цель: превращать жалобу в понятную задачу",
                      "Навчальна ціль: перетворювати скаргу на зрозуміле завдання",
                      "Practice goal: turn a complaint into a clear task"),
    "route_steps": ("Шаги маршрута с сохранённым результатом", "Кроки маршруту зі збереженим результатом",
                    "Route steps with a saved result"),
    "goals_empty": ("Сохранённых целей пока нет.", "Збережених цілей поки немає.", "No goals saved yet."),
    "weekly": ("Неделя практики", "Тиждень практики", "Practice week"),
    "week_empty": ("Неделя ещё не собрана.", "Тиждень іще не складено.", "No practice week has been set up."),
    "total": ("Задач в плане всего", "Завдань у плані загалом", "Total tasks in the plan"),
    "done": ("Отмечено выполненным", "Позначено виконаним", "Marked done"),
    "planned": ("Осталось: сегодня и позже", "Залишилось: сьогодні й пізніше", "Remaining: today and later"),
    "skipped": ("Пропущено по выбору", "Пропущено за вибором", "Skipped by choice"),
    "unmarked": ("Прошло без отметки", "Минуло без позначки", "Past without a check-in"),
    "week_state_active": ("Активна", "Активний", "Active"),
    "week_state_closed": ("Завершилась по календарю", "Завершився за календарем", "Ended on the calendar"),
    "week_state_paused": ("На паузе", "На паузі", "Paused"),
    "recent": ("Последние отметки практики", "Останні позначки практики", "Recent practice check-ins"),
    "recent_empty": ("Отметок о выполнении или пропуске пока нет.",
                     "Позначок про виконання чи пропуск поки немає.", "No completed or skipped entries yet."),
    "state_done": ("выполнено", "виконано", "done"),
    "state_skipped": ("пропущено", "пропущено", "skipped"),
    "mind": ("Разум", "Розум", "Mind"),
    "body": ("Тело", "Тіло", "Body"),
    "soul": ("Душа", "Душа", "Soul"),
    "track_progress": ("Практика по направлениям", "Практика за напрямами", "Practice by track"),
    "track_name": ("Направление", "Напрям", "Track"),
    "week_done": ("В последнем плане", "В останньому плані", "In the latest plan"),
    "all_done": ("Выполнено за всё время", "Виконано за весь час", "Done all time"),
    "no_track_plan": ("Нет в плане", "Немає в плані", "Not in the plan"),
    "track_note": ("Это твои отметки о выполнении, а не уровни навыков, здоровья или личных качеств.",
                   "Це твої позначки про виконання, а не рівні навичок, здоров’я чи особистих якостей.",
                   "These are your completion check-ins, not ratings of skill, health or personal qualities."),
    "balanced": ("Без одного приоритета", "Без одного пріоритету", "No single focus"),
    "chapters": ("Главы развития", "Розділи розвитку", "Development chapters"),
    "chapters_done": ("Завершено глав", "Завершено розділів", "Completed chapters"),
    "chapters_wip": ("Начато, но не завершено", "Розпочато, але не завершено", "Started, not finished"),
    "chapters_open": ("Доступно для старта", "Доступно для старту", "Ready to start"),
    "chapters_locked": ("Закрыто до выполнения условий", "Закрито до виконання умов",
                        "Locked until prerequisites are met"),
    "core_steps": ("Основные шаги", "Основні кроки", "Core steps"),
    "left": ("Осталось", "Залишилось", "Left"),
    "column_chapter": ("Глава", "Розділ", "Chapter"),
    "column_day": ("Дата", "Дата", "Date"),
    "column_task": ("Задача", "Завдання", "Task"),
    "column_status": ("Отметка", "Позначка", "Check-in"),
    "materials": ("Курсы и материалы", "Курси й матеріали", "Courses and materials"),
    "materials_info": ("Библиотека помогает найти материал. GEN-OS сейчас не отслеживает прохождение внешних курсов; переход по ссылке не засчитывается.",
                       "Бібліотека допомагає знайти матеріал. GEN-OS наразі не відстежує проходження зовнішніх курсів; перехід за посиланням не зараховується.",
                       "Use the library to find resources. GEN-OS does not currently track completion of external courses; opening a link does not count."),
    "course_total": ("Записано курсов и материалов", "Записано курсів і матеріалів", "Courses and resources logged"),
    "course_not_started": ("Добавлено, ещё не начато", "Додано, ще не розпочато", "Added, not started"),
    "course_in_progress": ("Отмечено в процессе", "Позначено в процесі", "Marked in progress"),
    "course_completed": ("Отмечено завершённым", "Позначено завершеним", "Marked finished"),
    "course_empty": ("В личном трекере ещё нет записей.", "В особистому трекері ще немає записів.",
                     "No entries in your personal tracker yet."),
    "course_log": ("Открыть трекер курсов", "Відкрити трекер курсів", "Open the course tracker"),
    "course_manual": ("Статус можно отметить вручную. Эти отметки не подтверждены учебной платформой.",
                      "Статус можна позначити вручну. Ці позначки не підтверджені навчальною платформою.",
                      "You can record status yourself. These check-ins are not verified by the course provider."),
    "library": ("Открыть библиотеку", "Відкрити бібліотеку", "Open the library"),
    "baseline": ("Личные замеры", "Особисті вимірювання", "Personal measurements"),
    "baseline_date": ("Последняя дата наблюдения", "Остання дата спостереження", "Most recent observation date"),
    "baseline_empty": ("Нет сохранённых наблюдений. Этот раздел необязателен.",
                       "Немає збережених спостережень. Цей розділ необов’язковий.",
                       "No observations saved. This section is optional."),
}


def _language_index():
    return {"ru": 0, "uk": 1, "en": 2}.get(current_locale(), 0)


def _t(key):
    return escape(_WORDS[key][_language_index()])


@dataclass(frozen=True)
class WeekSummary:
    starts: str
    ends: str
    focus: str
    state: str
    counts: dict[str, int]
    today_open: bool
    tracks: dict


@dataclass(frozen=True)
class ChapterSummary:
    slug: str
    steps: int
    total: int
    state: str


@dataclass(frozen=True)
class ProgressSummary:
    route: route.RouteState
    week: WeekSummary | None
    recent: tuple
    chapters: tuple[ChapterSummary, ...]
    baseline_date: str | None
    tracks: tuple


class _Reader:
    """A narrow projection reused by route and learning state logic."""
    def __init__(self, db, evidence):
        self.db = db
        self.evidence = evidence

    def history(self, owner, role):
        row = self.db.execute(
            "SELECT created FROM snapshot WHERE profile=? AND role=? ORDER BY id LIMIT 1",
            (owner.key, role),
        ).fetchone()
        return (Snapshot(role, row[0], ()),) if row else ()

    def attempts(self, owner):
        return self.evidence

    def route_choice(self, owner, route_key):
        row = self.db.execute(
            "SELECT direction FROM route_choice WHERE profile=? AND route_key=?", (owner.key, route_key),
        ).fetchone()
        return row[0] if row else None


def _week(db, key):
    plan = db.execute(
        "SELECT id,starts,ends,zone,priority,paused FROM genos_week WHERE profile=? ORDER BY id DESC LIMIT 1",
        (key,),
    ).fetchone()
    if plan is None:
        return None, ()
    today = start_week._today(plan["zone"]).isoformat()
    state = "closed" if today > plan["ends"] else "paused" if plan["paused"] else "active"
    tasks = db.execute("SELECT day,state,vector FROM genos_week_task WHERE week=?", (plan["id"],))
    counts = dict.fromkeys(("total", "done", "planned", "skipped", "unmarked"), 0)
    today_open = False
    tracks = {}
    for day, status, vector in tasks:
        row = tracks.setdefault(vector, [0, 0])
        row[0] += int(status == "done")
        row[1] += 1
        counts["total"] += 1
        if status in ("done", "skipped"):
            counts[status] += 1
        else:
            counts["planned" if day >= today else "unmarked"] += 1
            today_open |= day == today and state == "active"
    recent = tuple(tuple(row) for row in db.execute(
        """SELECT t.day,t.vector,t.state,t.task FROM genos_week_task t JOIN genos_week w ON w.id=t.week
           WHERE w.profile=? AND t.state IN ('done','skipped') ORDER BY t.day DESC,t.vector LIMIT 6""",
        (key,),
    ))
    return WeekSummary(plan["starts"], plan["ends"], plan["priority"], state, counts, today_open, tracks), recent


def read(store, owner):
    """Return display-safe progress metadata without opening answers or health values."""
    if not isinstance(owner, AccountProfile) or not owner.key:
        raise PermissionError("account required")
    uri = store.path.absolute().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        route_keys = tuple(route.PREREQUISITES)
        keys = ",".join("?" for _ in route_keys)
        attempts = tuple(Attempt(number, case, day, ()) for number, case, day in db.execute(
            f"""SELECT id,case_key,created FROM practice_attempt WHERE profile=?
                AND (case_key IN ({keys}) OR case_key GLOB 'learn-chapter:v1:*') ORDER BY id""",
            (owner.key, *route_keys),
        ))
        view = _Reader(db, attempts)
        route_state = route.route_state(view, owner)
        learning_state = learning_chapter.progress(view, owner)
        chapters = []
        for slug, chapter in learning_chapter.CHAPTERS.items():
            allowed = learning_chapter.unlocked(slug, learning_state)
            total = len(chapter.stages)
            steps = learning_chapter.core_count(slug, learning_state[slug]) if allowed else 0
            state = ("open" if not steps else "done" if steps == total else "wip") if allowed else "locked"
            chapters.append(ChapterSummary(slug, steps, total, state))
        week, recent = _week(db, owner.key) if {"genos_week", "genos_week_task"} <= tables else (None, ())
        baseline_date = db.execute(
            "SELECT MAX(measured_on) FROM start_baseline_entry WHERE profile=?", (owner.key,),
        ).fetchone()[0] if "start_baseline_entry" in tables else None
        lifetime = dict(db.execute(
            "SELECT t.vector,COUNT(*) FROM genos_week_task t JOIN genos_week w ON t.week=w.id "
            "WHERE w.profile=? AND t.state='done' GROUP BY t.vector", (owner.key,),
        )) if week else {}
        tracks = tuple((vector, week.tracks.get(vector) if week else None, lifetime.get(vector, 0))
                       for vector in start_week.VECTORS)
    return ProgressSummary(route_state, week, recent, tuple(chapters), baseline_date, tracks)


def _next(summary):
    if summary.week and summary.week.today_open:
        return START_WEEK, "today", "today_why"
    chapter = next((row for row in summary.chapters if row.state == "wip"), None)
    if chapter:
        return learning_chapter.url(chapter.slug), "resume", "resume_why"
    state = summary.route
    if state.next_case and state.can_open(state.next_case):
        return case_url(state.next_case), "route_next", "route_why"
    if state.can_choose and not set(route.BRANCHES).intersection(state.evidence):
        return "/route#route-choice", "choose_branch", "choose_why"
    if not summary.week or summary.week.state == "closed":
        return START_WEEK, "build", "build_why"
    if summary.week.state == "paused":
        return START_WEEK, "plan_paused", "paused_why"
    return START_WEEK, "plan_open", "plan_why"


def _panel(key, content):
    return (
        f'<section class="progress-panel progress-panel--{key}" aria-labelledby="progress-{key}">'
        f'<h2 id="progress-{key}">{_t(key)}</h2>{content}</section>'
    )


def _link(url, label, *, action=False):
    action_class = " cab-action" if action else ""
    return f'<a class="progress-link{action_class}" href="{escape(url)}">{_t(label)} <span aria-hidden="true">↗</span></a>'


def _counters(counters):
    details = "".join(f'<div><dt>{_t(key)}</dt><dd>{number}</dd></div>' for key, number in counters)
    return f'<dl class="progress-counters">{details}</dl>'


def _table(label, headings, rows):
    header = "".join(f'<th scope="col">{_t(key)}</th>' for key in headings)
    content = "".join(
        '<tr>' + "".join(f'<td>{item}</td>' for item in row) + '</tr>' for row in rows
    )
    return (f'<table class="progress-table" aria-label="{_t(label)}">'
            f'<thead><tr>{header}</tr></thead><tbody>{content}</tbody></table>')


def _day(day):
    return f'<time datetime="{escape(day)}">{escape(day)}</time>'


def _task_label(vector, key):
    prefix, _, suffix = key.rpartition("-")
    if prefix == vector and suffix.isascii() and suffix.isdigit() and len(suffix) <= 3:
        index = int(suffix) - 1
        variants = TASKS.get(vector, ())
        if 0 <= index < len(variants):
            return escape(variants[index][_language_index()])
    return ""


def render(store, owner, *, compact=False, course_summary=None):
    """Render private metadata; the caller may pass manual totals for this owner."""
    model = read(store, owner)
    next_url, next_label, why = _next(model)
    week = model.week
    route_state = model.route
    goals = ""
    if week and week.state != "closed":
        goals += f'<p>{_t("weekly_focus")}: <strong>{_t(week.focus)}</strong></p>'
    if route_state.baseline:
        goals += (
            f'<p><a href="/route">{_t("practice_goal")}</a></p>'
            + _counters((("route_steps", len(route_state.evidence)),))
        )
    if not goals:
        goals = f'<p>{_t("goals_empty")}</p>'
    if week:
        week_details = (
            f'<p class="progress-date">{_day(week.starts)} — {_day(week.ends)} · {_t("week_state_" + week.state)}</p>'
            + _counters(week.counts.items())
        )
    else:
        week_details = f'<p>{_t("week_empty")}</p>'
    next_panel = _panel("next", f'<p>{_t(why)}</p>' + _link(next_url, next_label, action=True))
    chapter_counts = tuple(
        ("chapters_" + state, sum(chapter.state == state for chapter in model.chapters))
        for state in ("done", "wip", "open", "locked")
    )
    course_counts = ""
    if course_summary is not None:
        if course_summary["total"] == 0:
            course_counts = f'<p>{_t("course_empty")}</p>'
        else:
            course_counts = _counters(("course_" + key, int(course_summary[key]))
                                      for key in ("total", "in_progress", "completed", "not_started"))
    if compact:
        extra = _panel("chapters", _counters(chapter_counts[:2]))
        if course_summary is not None:
            extra += _panel("materials", course_counts + _link("/progress/courses", "course_log"))
        return (
            f'<section class="progress-overview progress-overview--compact" aria-labelledby="compact-progress">'
            f'<header class="progress-hero"><h1 id="compact-progress">{_t("title")}</h1>'
            f'<p>{_t("intro")}</p>{_link(PATH, "open_progress")}</header>{next_panel}'
            f'<div class="progress-grid">{_panel("goals", goals)}{_panel("weekly", week_details)}{extra}</div>'
            f'<p class="progress-history-link">{_link("/history", "skills_history")}</p></section>'
        )
    recent = tuple(
        (_day(day), f'{_t(vector)} · {_task_label(vector, task)}', _t("state_" + status))
        for day, vector, status, task in model.recent
    )
    history = (_table("recent", ("column_day", "column_task", "column_status"), recent)
               if recent else f'<p>{_t("recent_empty")}</p>')
    chapter_rows = (
        (f'<a href="{escape(learning_chapter.url(chapter.slug))}">{tr(learning_chapter.CHAPTERS[chapter.slug].title)}</a>',
         f'{chapter.steps}/{chapter.total}', str(max(0, chapter.total - chapter.steps)))
        for chapter in model.chapters if chapter.state != "locked"
    )
    chapter_list = _table("chapters", ("column_chapter", "core_steps", "left"), chapter_rows)
    track_table = _table("track_progress", ("track_name", "week_done", "all_done"), (
        (_t(vector), f"{counts[0]}/{counts[1]}" if counts else _t("no_track_plan"), str(lifetime))
        for vector, counts, lifetime in model.tracks
    ))
    measurement = (f'<p>{_t("baseline_date")}: {_day(model.baseline_date)}</p>' if model.baseline_date
                   else f'<p>{_t("baseline_empty")}</p>')
    return (
        f'<div class="progress-overview"><header class="progress-hero"><h1>{_t("title")}</h1>'
        f'<p>{_t("intro")}</p></header>'
        + next_panel
        + '<div class="progress-grid">'
        + _panel("goals", goals) + _panel("weekly", week_details)
        + _panel("track_progress", track_table + f'<p>{_t("track_note")}</p>')
        + _panel("chapters", _counters(chapter_counts) + chapter_list)
        + _panel("recent", history)
        + _panel("materials", f'<p>{_t("materials_info")}</p><p>{_t("course_manual")}</p>' + course_counts
                 + _link("/progress/courses", "course_log") + " · " + _link("/learning", "library"))
        + _panel("baseline", measurement + _link("/start/baseline", "baseline"))
        + f'</div><p class="progress-history-link">{_link("/history", "skills_history")}</p></div>'
    )
