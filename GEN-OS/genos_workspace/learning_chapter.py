"""A development chapter: closed prerequisites and evidence, independent of link clicks."""

from dataclasses import dataclass
from html import escape
from urllib.parse import parse_qs, urlencode

from . import accounts
from .i18n import tr
from .learning import SOURCE_LOCALES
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
    ),
}


def url(chapter, branch=""):
    return PATH + "?" + urlencode({"chapter": chapter, **({"branch": branch} if branch else {})})


def prefix(chapter):
    return "learn-chapter:v1:" + chapter + ":"


def completed(store, token, chapter):
    marker = prefix(chapter)
    return {item.case.removeprefix(marker) for item in store.attempts(token)
            if item.case.startswith(marker)}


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


def render(chapter, branch, done, resource, error=""):
    data = CHAPTERS[chapter]
    total = len(data.stages)
    count = core_count(chapter, done)
    language, link = resource.source
    notice = f'<p class="error" role="alert">{tr(error)}</p>' if error else ""
    trail = ""
    for key, (name, brief, _question) in data.branches.items():
        if count != total:
            action = f'<small>{tr("Откроется после сохранения результата.")}</small>'
        elif "branch-" + key in done:
            action = f'<small>{tr("Ответ сохранён")}</small>'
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
        body = (f'<p>{tr("Ответ сохранён")}</p>' if "branch-" + branch in done else
                notice + _form(url(chapter, branch), "branch-" + branch, _field("answer", question)))
        focus = (f'<article class="lc-focus"><p class="eyebrow">{tr("Применение")}</p><h2>{tr(name)}</h2>'
                 f'<p>{tr(brief)}</p>{body}</article>')
    else:
        focus = (f'<article class="lc-focus lc-award"><p class="eyebrow">◆ {tr("Глава пройдена")}</p>'
                 f'<h2>{tr("Открыты две ветки применения")}</h2>'
                 f'<p>{tr("Разбор и результат сохранены. Это не подтверждение мастерства.")}</p></article>')
    return (
        '<section class="lc-chapter">'
        f'<a class="lc-back" href="/learning?topic=people">← {tr("Библиотека развития")}</a>'
        '<div class="lc-hero"><svg class="lc-helix" viewBox="0 0 120 120" aria-hidden="true" fill="none">'
        '<path d="M30 116C30 84 89 79 89 50S43 22 42 3M88 116C88 84 30 79 30 50S76 22 77 3M89 50l22-20" stroke="currentColor"/>'
        '<path d="M48 15h23m-38 24h53M33 60h52M49 81h22m-35 22h46" stroke="currentColor" stroke-dasharray="2 4"/>'
        '<circle cx="89" cy="50" r="3" fill="currentColor"/></svg>'
        '<p class="eyebrow">GEN–OS / EVOLUTION</p>'
        f'<h1>{tr(data.title)}</h1><p>{tr("Научись собирать разные идеи до того, как группа выберет решение.")}</p>'
        f'<span>{tr("Пройдено шагов")}: {count}/{total}</span></div>'
        f'<ol class="lc-steps">{_steps(chapter,count)}</ol>'
        f'{focus}<details class="lc-material"><summary>{tr("Материал главы")}</summary>'
        f'<p>{tr(resource.title)} · {escape(resource.provider)} · {tr(SOURCE_LOCALES[language])}</p>'
        f'<a href="{escape(link)}" hreflang="{language}" target="_blank" rel="noopener noreferrer">'
        f'{tr("Открыть материал")} ↗</a><p>{tr("Переход по ссылке не открывает шаги.")}</p></details>'
        f'<h2>{tr("Где применить дальше")}</h2><ul class="lc-branches">{trail}</ul></section>'
    )


def serve(store, token, environ, method, resource, *, allowed_origin):
    chapter, branch = _params(environ.get("QUERY_STRING", ""))
    data = CHAPTERS.get(chapter)
    if not data or branch and branch not in data.branches:
        return "404 Not Found", f'<p>{tr("Маршрут не найден.")}</p>', []
    done = completed(store, token, chapter)
    count = core_count(chapter, done)
    if branch and count != len(data.stages):
        return "409 Conflict", render(chapter, "", done, resource, "Откроется после сохранения результата."), []
    if method == "GET":
        return "200 OK", render(chapter, branch, done, resource), []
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
        return "409 Conflict", render(chapter, branch, done, resource), []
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
        return "422 Unprocessable Entity", render(chapter, branch, done, resource, error), []
    saved = store.save_badge_once(token, prefix(chapter)+step, answer)
    headers = [("Location", url(chapter,branch))]
    if isinstance(saved,str):
        headers.append(("Set-Cookie", profile_cookie(saved)))
    return "303 See Other", "", headers
