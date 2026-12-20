"""A development chapter: closed prerequisites and evidence, independent of link clicks."""

from dataclasses import dataclass
from html import escape
from urllib.parse import parse_qs, urlencode

from . import accounts
from .i18n import tr
from .learning import LIBRARY, SOURCE_LOCALES
from .progress import profile_cookie

PATH = "/learning/chapter"


@dataclass(frozen=True)
class Stage:
    title: str
    prompt: str
    options: tuple[str, ...]
    correct: int | None = None
    hint: str = ""


@dataclass(frozen=True)
class Chapter:
    title: str
    stages: tuple[Stage, ...]
    branches: dict
    goal: str
    material: str


CHAPTERS = {
    "facilitation": Chapter(
        "Дать голос всей группе",
        (
            Stage("Разобраться", "С чего начать, чтобы первые ответы не задали тон всей группе?",
             ("Сразу попросить говорить вслух.", "Дать каждому минуту записать свою идею."),
             1, "Сначала нужна тишина для собственной идеи, затем разговор."),
            Stage("Собрать обсуждение", "Как перенести разные идеи в общее обсуждение?",
             ("Обсудить в парах, затем в четвёрках; в общий круг вынести идеи, которых ещё не было.",
              "Попросить самого опытного участника сразу выбрать лучший вариант."),
             0, "Пары и четвёрки помогают сравнить идеи, прежде чем их услышит вся группа."),
            Stage("Записать итог", "Попробуй приём с группой или разыграй вымышленную встречу. Не добавляй имён.",
             ("Какая идея могла потеряться?", "Что ты изменишь в следующем обсуждении?")),
        ),
        {
            "retro": ("Ретро команды", "Представь, что после релиза команда обсуждает, почему не уложилась в срок.",
                      "Какой вопрос ты задашь группе, чтобы собрать причины, не назначая виноватых?"),
            "brief": ("Разбор брифа", "Представь обсуждение брифа, где заказчик и команда по-разному понимают результат.",
                      "Какой вопрос поможет собрать разные трактовки до выбора решения?"),
        },
        "Научись собирать разные идеи до того, как группа выберет решение.",
        "ls-facilitation",
    ),
    "retro-experiment": Chapter(
        "От догадки к эксперименту",
        (
            Stage("Отделить факт", "Релиз задержался на день. Кто-то говорит, что виновато долгое ревью. С чего начать?",
                  ("Проверить по истории, когда ревью ожидалось и сколько заняло.",
                   "Считать, что задержку вызвало ревью, раз об этом первым сказал опытный коллега."),
                  0, "Задержка — факт, причина пока неизвестна. Сначала проверь хронологию."),
            Stage("Спланировать проверку", "Возьми вымышленное ретро или рабочий пример без имён и внутренних данных.",
                  ("Какое одно изменение проверишь на следующей итерации?",
                   "Как сравнишь результат с предыдущей итерацией?")),
        ),
        {},
        "Преврати предположение о проблеме в небольшую проверку, которую команда может повторить.",
        "openlearn-fact",
    ),
    "brief-criteria": Chapter(
        "От ожиданий к критериям",
        (
            Stage("Найти расхождение", "Заказчику важно прочитать заголовок на телефоне. Команда проверяет только макет для печати. Что согласовать первым?",
                  ("Утвердить один файл без проверки на телефоне.",
                   "Согласовать, на каком экране и при каких условиях заголовок должен читаться."),
                  1, "Преврати ожидание в проверку, которую обе стороны понимают одинаково."),
            Stage("Описать проверку", "Возьми вымышленный бриф или пример без имён и внутренних данных.",
                  ("Какие два ожидания расходятся?",
                   "Как будет выглядеть одна проверка, с которой обе стороны согласятся?")),
        ),
        {},
        "Сформулируй проверяемый критерий, прежде чем обсуждать готовность работы.",
        "govuk-clear",
    ),
    "listening": Chapter(
        "Сначала услышать",
        (
            Stage("Не спешить с советом", "Близкий говорит: «Я весь вечер пытался закончить одно дело, но меня отвлекали». Как ответить, не решая за него?",
                  ("Тебе надо отключить уведомления.", "Правильно ли я понял: тебе было трудно закончить дело из-за постоянных отвлечений?"), 1, "Сначала проверь, правильно ли ты понял сказанное. Совет можно предложить позже, если он нужен."),
            Stage("Оставить право уточнить", "Собеседник отвечает: «Отвлечения не главное. Я не мог понять, чего от меня ждали». Что дальше?",
                  ("Спасибо, что поправил. Что именно было непонятно в ожиданиях?", "Но отвлечения ведь всё равно были. Начни с них."), 0, "Прими поправку. Один открытый вопрос помогает уточнить, а не доказывать своё."),
            Stage("Попробовать в разговоре", "Разыграй эту сцену или вспомни обычный разговор. Не записывай имён и чужих личных деталей.", ("Как коротко перескажешь услышанное, не добавляя свою догадку?", "Какой вопрос оставит собеседнику возможность тебя поправить?")),
        ),
        {
            "disagreement": ("В споре", "Вы с другом по-разному поняли договорённость о встрече.", "Как проверишь, что имел в виду друг, не начиная с обвинения?"),
            "support": ("Когда просят поддержки", "Знакомый говорит: «Не знаю, что делать дальше».", "Как спросишь, человеку сейчас полезнее, чтобы его выслушали или помогли подумать над решением?"),
        },
        "Потренируйся слышать другого человека, не приписывая ему свои объяснения.",
        "openlearn-listening",
    ),
}

# Each edge unlocks a chapter from one saved activity in its parent, not from a visit.
ROOT = "facilitation"
VALUES_ROOT = "listening"
ROOTS = {ROOT, VALUES_ROOT}
PREREQUISITES = {"retro-experiment": (ROOT, "retro"), "brief-criteria": (ROOT, "brief")}
TARGETS = {edge: target for target, edge in PREREQUISITES.items()}
if (set(PREREQUISITES) != CHAPTERS.keys() - ROOTS or len(TARGETS) != len(PREREQUISITES)
        or any(source not in CHAPTERS or branch not in CHAPTERS[source].branches
               for source, branch in TARGETS)):
    raise ValueError("Invalid chapter route configuration")
for target in PREREQUISITES:
    seen = {target}
    parent = PREREQUISITES[target][0]
    while parent != ROOT:
        if parent in seen or parent not in PREREQUISITES:
            raise ValueError("Chapter route must lead back to its root")
        seen.add(parent)
        parent = PREREQUISITES[parent][0]


def url(chapter, branch=""):
    return PATH + "?" + urlencode({"chapter": chapter, **({"branch": branch} if branch else {})})


def prefix(chapter):
    return "learn-chapter:v1:" + chapter + ":"


def progress(store, token):
    saved = {item.case for item in store.attempts(token) if item.case.startswith("learn-chapter:v1:")}
    return {chapter: {key.removeprefix(prefix(chapter)) for key in saved if key.startswith(prefix(chapter))}
            for chapter in CHAPTERS}


def unlocked(chapter, state):
    if chapter in ROOTS:
        return True
    source, edge = PREREQUISITES[chapter]
    return (unlocked(source, state) and core_count(source, state[source]) == len(CHAPTERS[source].stages)
            and "branch-" + edge in state[source])


def continuation(target, state):
    if not target or not unlocked(target, state):
        return ""
    n = core_count(target, state[target])
    label = ("Открыть итог главы" if n == len(CHAPTERS[target].stages)
             else "Продолжить главу" if n else "Перейти к главе")
    return (f'<a class="lc-next-link" href="{escape(url(target))}">{tr(label)}: '
            f'{tr(CHAPTERS[target].title)} →</a>')


def route_map(state, current=""):
    root = CHAPTERS[ROOT]
    root_count = core_count(ROOT, state[ROOT])
    paths = []
    for target, (source, edge) in PREREQUISITES.items():
        chapter = CHAPTERS[target]
        ready = unlocked(target, state)
        count = core_count(target, state[target]) if ready else 0
        label = (status_label(count, len(chapter.stages)) if count
                 else "Доступна" if ready else "Закрыта")
        if ready:
            detail = f'<p>{tr(chapter.goal)}</p>' + continuation(target, state)
        else:
            name = CHAPTERS[source].branches[edge][0]
            source_link = url(source, edge) if core_count(source, state[source]) == len(CHAPTERS[source].stages) else url(source)
            detail = (f'<p>{tr("Чтобы открыть, сохрани ответ в ветке:")} '
                      f'<a href="{escape(source_link)}">{tr(name)}</a></p>')
        css = "open" if ready else "locked"
        current_mark = ' aria-current="step"' if current == target else ""
        paths.append(f'<li class="{css}"{current_mark}><p class="eyebrow">{tr(label)} · {count}/{len(chapter.stages)}</p>'
                     f'<h3>{tr(chapter.title)}</h3>{detail}</li>')
    root_mark = ' aria-current="step"' if current == ROOT else ""
    return (
        '<section class="lc-route" id="chapter-route">'
        f'<h2>{tr("Карта глав")}</h2><p>{tr("Выбирай, где применить навык. Можно пройти обе ветки в любом порядке.")}</p>'
        f'<div class="lc-route-root"{root_mark}><small>{root_count}/{len(root.stages)}</small>'
        f'<a href="{escape(url(ROOT))}">{tr(root.title)}</a></div>'
        '<svg viewBox="0 0 100 18" preserveAspectRatio="none" aria-hidden="true">'
        '<path d="M50 0V6H25V18M50 6H75V18"/></svg>'
        f'<ul class="lc-route-edges">{"".join(paths)}</ul></section>'
    )


def library_entry(state):
    return cta(ROOT, state[ROOT]) + route_map(state) + cta(VALUES_ROOT, state[VALUES_ROOT])


def core_count(chapter, done):
    # Count consecutive prerequisites, never progress from a branch or a click.
    for index in range(len(CHAPTERS[chapter].stages)):
        if f"step-{index}" not in done:
            return index
    return len(CHAPTERS[chapter].stages)


def status_label(count, total):
    return ("Глава пройдена" if count == total else "Глава в работе" if count else "Глава развития")


def cta(chapter, done):
    total = len(CHAPTERS[chapter].stages)
    count = core_count(chapter, done)
    return (
        f'<div class="lc-entry"><div><p class="eyebrow">{tr(status_label(count,total))} · {count}/{total}</p>'
        f'<h2>{tr(CHAPTERS[chapter].title)}</h2>'
        f'<p>{tr("Внутри: разбор, практика и две ветки применения.")}</p></div>'
        f'<a class="lc-action" href="{escape(url(chapter))}">'
        f'{tr("Открыть ветки" if count==total else "Продолжить главу" if count else "Начать главу")} →</a></div>'
    )


def _next_action(state):
    root_count = core_count(ROOT, state[ROOT])
    if root_count < len(CHAPTERS[ROOT].stages):
        return ROOT, url(ROOT), CHAPTERS[ROOT].stages[root_count].title
    options = []
    for target, (source, edge) in PREREQUISITES.items():
        if unlocked(target, state):
            count = core_count(target, state[target])
            if count < len(CHAPTERS[target].stages):
                options.append((0 if count else 1, target, url(target), CHAPTERS[target].title))
        elif unlocked(source, state) and core_count(source, state[source]) == len(CHAPTERS[source].stages):
            options.append((2, target, url(source, edge), CHAPTERS[source].branches[edge][0]))
    if options:
        _, key, href, label = min(options, key=lambda option: option[0])
        return key, href, label
    return "", "/learning?topic=people#chapter-route", "К карте глав"


def dashboard(state):
    next_key, next_href, next_label = _next_action(state)
    nodes = []
    done = 0
    mind_chapters = (ROOT, *PREREQUISITES)
    for key in mind_chapters:
        chapter = CHAPTERS[key]
        ready = unlocked(key, state)
        count = core_count(key, state[key]) if ready else 0
        complete = count == len(chapter.stages)
        done += complete
        status = "Глава пройдена" if complete else "Глава в работе" if count else "Доступна" if ready else "Закрыта"
        marker = ' aria-current="step"' if key == next_key else ""
        css = "done" if complete else "ready" if ready else "locked"
        nodes.append(f'<li class="{css}"{marker}><span class="lc-track-pin" aria-hidden="true"></span>'
                     f'<span class="lc-track-label">{tr(chapter.title)}</span><small>{tr(status)}</small></li>')
    values_count = core_count(VALUES_ROOT, state[VALUES_ROOT])
    values_total = len(CHAPTERS[VALUES_ROOT].stages)
    values_status = status_label(values_count, values_total)
    values_action = ("Открыть ветки" if values_count == values_total
                     else "Продолжить главу" if values_count else "Начать главу")
    lanes = (
        '<div class="lc-lane body"><div class="lc-lane-title"><span>02</span>'
        f'<h3>{tr("Тело")}</h3></div><div class="lc-lane-content">'
        f'<p>{tr("Движение и личные привычки, без привязки к профессии.")}</p>'
        f'<small>{tr("Материалы есть; отдельного маршрута пока нет.")}</small>'
        f'<a class="lc-lane-link" href="/learning?topic=body">{tr("Смотреть материалы")} →</a></div></div>'
        '<div class="lc-lane values"><div class="lc-lane-title"><span>03</span>'
        f'<h3>{tr("Душа")}</h3></div><div class="lc-lane-content">'
        f'<p>{tr("Отношения, ответственность и уважение к людям. Светская линия.")}</p>'
        f'<small>{tr(values_status)} · {values_count}/{values_total}</small>'
        f'<a class="lc-lane-link lc-values-link" href="{escape(url(VALUES_ROOT))}">{tr(values_action)}: '
        f'{tr(CHAPTERS[VALUES_ROOT].title)} →</a></div></div>'
    )
    next_mark = (f'<span>{tr("Твой следующий шаг")}</span>' if next_key
                 else f'<span>{tr("Маршрут пройден")}</span>')
    return (
        '<section class="lc-lines"><header class="lc-map-header">'
        '<svg viewBox="0 0 220 142" fill="none" aria-hidden="true"><g stroke="currentColor">'
        '<path d="M14 70H48C92 70 110 22 159 22H207M48 70h159M48 70c44 0 62 49 111 49h48"/>'
        '<path d="M14 78h33c48 0 63 49 112 49h48M14 62h33c48 0 63-48 112-48h48" stroke-dasharray="2 5"/>'
        '<circle cx="14" cy="70" r="4"/><circle cx="207" cy="22" r="4"/><circle cx="207" cy="70" r="4"/>'
        '<circle cx="207" cy="119" r="4"/></g></svg>'
        '<p class="eyebrow">GEN–OS / DEVELOPMENT</p>'
        f'<h1>{tr("Три линии развития")}</h1><p>{tr("У каждой линии свой прогресс. Общей оценки человека нет.")}</p></header>'
        '<div class="lc-lanes"><div class="lc-lane mind"><div class="lc-lane-title"><span>01</span>'
        f'<h3>{tr("Разум")}</h3></div><div class="lc-lane-content">'
        f'<p>{tr("Мышление, профессиональные навыки и решения.")}</p>'
        f'<small>{tr("Пройдено глав")}: {done}/{len(mind_chapters)}</small>'
        '<div class="lc-track-plan"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">'
        '<path d="M35 50H43V25H48M43 50V75H48"/></svg>'
        f'<ol class="lc-track">{"".join(nodes)}</ol></div>'
        f'<a class="lc-lane-next" href="{escape(next_href)}">{next_mark}<strong>{tr(next_label)} →</strong></a>'
        f'<a class="lc-lane-link" href="/learning?topic=people#chapter-route">{tr("К карте глав")} →</a>'
        f'</div></div>{lanes}</div></section>'
    )


def _params(raw):
    args = parse_qs(raw[:2048], keep_blank_values=True, max_num_fields=5)
    if set(args) - {"chapter", "branch", "lang"} or any(len(v) != 1 for v in args.values()):
        raise ValueError("Invalid chapter URL")
    return args.get("chapter", ["facilitation"])[0], args.get("branch", [""])[0]


def _field(name, label):
    return (f'<label>{tr(label)}<textarea name="{name}" minlength="12" maxlength="120"'
            ' rows="2" required></textarea></label>')


def _form(action, key, fields):
    return (f'<form class="lc-form" action="{escape(action)}" method="post">'
            f'<input type="hidden" name="step" value="{key}">{fields}'
            f'<button class="lc-action" type="submit">{tr("Сохранить и продолжить")} →</button></form>')


def _steps(chapter, count):
    out = []
    for i, stage in enumerate(CHAPTERS[chapter].stages):
        status = "Готово" if i < count else "Сейчас" if i == count else "Дальше"
        cls = "done" if i < count else "current" if i == count else "locked"
        current = ' aria-current="step"' if i == count else ""
        out.append(f'<li class="{cls}"{current}><span>{i+1:02}</span><strong>{tr(stage.title)}</strong>'
                   f'<small>{tr(status)}</small></li>')
    return "".join(out)


def render(chapter, branch, state, error=""):
    data = CHAPTERS[chapter]
    done = state[chapter]
    total = len(data.stages)
    count = core_count(chapter, done)
    resource = LIBRARY[data.material][1].resource
    language, link = resource.source
    notice = f'<p class="error" role="alert">{tr(error)}</p>' if error else ""
    trail = ""
    for key, (name, brief, _question) in data.branches.items():
        if count != total:
            action = f'<small>{tr("Откроется после сохранения результата.")}</small>'
        elif "branch-" + key in done:
            action = f'<small>{tr("Ответ сохранён")}</small>' + continuation(TARGETS.get((chapter, key)), state)
        else:
            action = f'<a href="{escape(url(chapter,key))}">{tr("Открыть ветку")} →</a>'
        trail += f'<li><strong>{tr(name)}</strong><p>{tr(brief)}</p>{action}</li>'
    if count < total:
        stage = data.stages[count]
        fields = (''.join(
            f'<label class="lc-choice"><input name="answer" type="radio" value="{i}" required> {tr(text)}</label>'
            for i,text in enumerate(stage.options)
        ) if stage.correct is not None else _field("answer", stage.options[0]) + _field("reflection", stage.options[1]))
        focus = (f'<article class="lc-focus"><p class="eyebrow">{tr("Твой следующий шаг")} · {count+1:02}</p>'
                 f'<h2>{tr(stage.title)}</h2><p>{tr(stage.prompt)}</p>{notice}'
                 + _form(url(chapter), f"step-{count}", fields) + "</article>")
    elif branch:
        name, brief, question = data.branches[branch]
        body = (f'<p>{tr("Ответ сохранён")}</p>' + continuation(TARGETS.get((chapter,branch)), state)
                if "branch-" + branch in done else
                notice + _form(url(chapter, branch), "branch-" + branch, _field("answer", question)))
        focus = (f'<article class="lc-focus"><p class="eyebrow">{tr("Применение")}</p><h2>{tr(name)}</h2>'
                 f'<p>{tr(brief)}</p>{body}</article>')
    else:
        title = "Открыты две ветки применения" if data.branches else "Практика записана"
        focus = (f'<article class="lc-focus lc-award"><p class="eyebrow">◆ {tr("Глава пройдена")}</p>'
                 f'<h2>{tr(title)}</h2>'
                 f'<p>{tr("Разбор и результат сохранены. Это не подтверждение мастерства.")}</p></article>')
    return (
        '<section class="lc-chapter">'
        f'<a class="lc-back" href="/learning?topic=people">← {tr("Библиотека развития")}</a>'
        '<div class="lc-hero"><svg class="lc-helix" viewBox="0 0 120 120" aria-hidden="true" fill="none">'
        '<path d="M30 116C30 84 89 79 89 50S43 22 42 3M88 116C88 84 30 79 30 50S76 22 77 3M89 50l22-20" stroke="currentColor"/>'
        '<path d="M48 15h23m-38 24h53M33 60h52M49 81h22m-35 22h46" stroke="currentColor" stroke-dasharray="2 4"/>'
        '<circle cx="89" cy="50" r="3" fill="currentColor"/></svg>'
        '<p class="eyebrow">GEN–OS / EVOLUTION</p>'
        f'<h1>{tr(data.title)}</h1><p>{tr(data.goal)}</p>'
        f'<span>{tr("Пройдено шагов")}: {count}/{total}</span></div>'
        f'<ol class="lc-steps">{_steps(chapter,count)}</ol>'
        f'{focus}<details class="lc-material"><summary>{tr("Материал главы")}</summary>'
        f'<p>{tr(resource.title)} · {escape(resource.provider)} · {tr(SOURCE_LOCALES[language])}</p>'
        f'<a href="{escape(link)}" hreflang="{language}" target="_blank" rel="noopener noreferrer">'
        f'{tr("Открыть материал")} ↗</a><p>{tr("Переход по ссылке не открывает шаги.")}</p></details>'
        + (f'<h2>{tr("Где применить дальше")}</h2><ul class="lc-branches">{trail}</ul>' if trail else "")
        + (f'<a class="lc-back" href="/account">{tr("Вернуться в кабинет")} →</a>'
           if chapter == VALUES_ROOT and accounts.signed_in()
           else "" if chapter == VALUES_ROOT else route_map(state, current=chapter))
        + "</section>"
    )


def serve(store, token, environ, method, *, allowed_origin):
    chapter, branch = _params(environ.get("QUERY_STRING", ""))
    data = CHAPTERS.get(chapter)
    if not data or branch and branch not in data.branches:
        return "404 Not Found", f'<p>{tr("Маршрут не найден.")}</p>', []
    state = progress(store, token)
    if not unlocked(chapter, state):
        return "409 Conflict", route_map(state, current=chapter), []
    done = state[chapter]
    count = core_count(chapter, done)
    if branch and count != len(data.stages):
        return "409 Conflict", render(chapter, "", state, "Откроется после сохранения результата."), []
    if method == "GET":
        return "200 OK", render(chapter, branch, state), []
    if method != "POST":
        return "405 Method Not Allowed", f'<p>{tr("Метод не поддерживается.")}</p>', []
    if not allowed_origin:
        return "403 Forbidden", f'<p>{tr("Открой форму на этом сайте и попробуй ещё раз.")}</p>', []
    form = accounts.read_form(environ)
    if any(len(values) != 1 for values in form.values()):
        raise ValueError("Duplicate chapter fields")
    step = form.get("step", [""])[0]
    expected = "branch-" + branch if branch else f"step-{count}"
    if step in done and (not branch and step.startswith("step-") or step == expected):
        return "303 See Other", "", [("Location", url(chapter,branch))]
    if step != expected or not branch and count == len(data.stages):
        return "409 Conflict", render(chapter, branch, state), []
    answer = form.get("answer", [""])[0].strip()
    error = ""
    stage = data.stages[count] if not branch else None
    if stage is not None and stage.correct is not None:
        if set(form) != {"step", "answer"} or answer not in {str(i) for i in range(len(stage.options))}:
            raise ValueError("Invalid choice")
        if answer != str(stage.correct):
            error = stage.hint
    else:
        fields = {"answer"} if branch else {"answer","reflection"}
        values = [form.get(k, [""])[0].strip() for k in sorted(fields)]
        if set(form) - (fields | {"step"}):
            raise ValueError("Unexpected answer")
        if not all(12 <= len(v) <= 120 for v in values):
            error = "Напиши от 12 до 120 символов в каждом поле."
        answer = "\n".join(values)
    if error:
        return "422 Unprocessable Entity", render(chapter, branch, state, error), []
    saved = store.save_badge_once(token, prefix(chapter)+step, answer)
    headers = [("Location", url(chapter,branch))]
    if isinstance(saved,str):
        headers.append(("Set-Cookie", profile_cookie(saved)))
    return "303 See Other", "", headers
