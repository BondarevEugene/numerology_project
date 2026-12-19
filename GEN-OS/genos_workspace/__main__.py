"""Local-only browser preview: role, skill inventory and remaining skills."""

from argparse import ArgumentParser
from html import escape
from pathlib import Path
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from .catalog import ARCHIVE, SOURCE, load_catalog

STYLE = Path(__file__).with_name("workspace.css").read_text(encoding="utf-8")
def page_shell(content):
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>GEN-OS · Кабинет развития</title><style>{STYLE}</style></head><body>'
        '<main><header class="brand"><a class="brand-title" href="/">GEN–OS</a>'
        '<small>ЛИЧНЫЙ КАБИНЕТ<br>ЛОКАЛЬНЫЙ ПРОТОТИП</small></header>'
        f'{content}</main></body></html>'
    )


def error_page(message):
    return page_shell(
        '<section class="panel"><span class="eyebrow error">Не удалось открыть запрос</span>'
        f'<h1>{escape(message)}</h1><p><a href="/">Вернуться к маршруту</a></p></section>'
    )


def render(catalog, role="", selected=(), compared=False):
    profession = catalog.get(role)
    stage = 2 if profession and compared else 1 if profession else 0
    steps = "".join(
        f'<li{" aria-current=step" if index == stage else ""}>{index + 1:02d} {name}</li>'
        for index, name in enumerate(("Цель", "Навыки", "Сверка"))
    )
    opts = "".join(
        f'<option value="{escape(p.key)}"{" selected" if p.key == role else ""}>'
        f'{escape(p.title)}</option>'
        for p in sorted(catalog.values(), key=lambda item: (item.title.casefold(), item.key))
    )
    chooser_button = ('<button class="secondary">Открыть навыки</button>' if profession
                      else '<button>Открыть навыки</button>')
    workspace = ""
    if profession:
        skills = profession.skills
        known = set(selected).intersection(skill.key for skill in skills)
        unknown = [skill for skill in skills if skill.key not in known]

        def check(skill):
            return (
                '<label class="skill">'
                f'<input type="checkbox" name="skill" value="{escape(skill.key)}"'
                f'{" checked" if skill.key in known else ""}>{escape(skill.name)}</label>'
            )

        skills_markup = "".join(check(skill) for skill in skills if skill.kind != "tool")
        tools_markup = "".join(check(skill) for skill in skills if skill.kind == "tool")
        if tools_markup:
            tools_markup = (
                f'<details{" open" if any(s.key in known and s.kind == "tool" for s in skills) else ""}>'
                f'<summary>Инструменты</summary>{tools_markup}</details>'
            )
        after = ""
        if compared:
            names = "".join(f"<li>{escape(skill.name)}</li>" for skill in unknown[:10])
            if skills:
                content = (
                    f'<div class="metrics"><p class="metric">{len(known)} <span>уже отмечено</span></p>'
                    '<div class="measure"><label class="meter-label" for="skill-count">'
                    f'Отмечено <strong>{len(known)} / {len(skills)}</strong></label>'
                    f'<meter id="skill-count" min="0" max="{len(skills)}" value="{len(known)}"></meter>'
                    '</div></div>'
                )
                if unknown:
                    content += (
                        f'<p class="muted">Не отмечено: {len(unknown)} навыков и инструментов.</p>'
                        f'<h3>Из списка профессии</h3><p class="muted">До десяти записей по порядку каталога.</p>'
                        f'<ul>{names}</ul>'
                    )
                else:
                    content += "<p>Все показанные навыки и инструменты отмечены.</p>"
            else:
                content = "<p>Для этой профессии в выбранных таблицах нет связей.</p>"
            after = (
                '<section id="result" class="panel result is-current" tabindex="-1">'
                '<span class="eyebrow">03 / Сверка с каталогом</span><h2>Чего не хватает</h2>'
                f'{content}<p class="muted">Это самооценка, не оценка пригодности. '
                'Курсы и сохранение прогресса пока не подключены.</p></section>'
            )
        else:
            after = (
                '<section class="panel result"><span class="eyebrow">03 / Следующий шаг</span>'
                '<h2>Сверь навыки с целью</h2><p class="muted">Отметь, что уже умеешь. '
                'После сверки здесь появятся навыки и инструменты, которых ещё нет в твоём списке.</p>'
                '</section>'
            )

        inventory = (
            '<section class="panel"><span class="eyebrow">02 / Отправная точка</span>'
            f'<h2>{escape(profession.title)}</h2><details class="role-description">'
            f'<summary>О профессии</summary><p class="muted">{escape(profession.description)}</p></details>'
            f'<form method="post" action="/#result"><input type="hidden" name="role" value="{escape(role)}">'
            f'<fieldset><legend>Что я уже умею</legend>{skills_markup}{tools_markup}</fieldset>'
            '<div class="form-action"><button>Показать, чего не хватает</button></div></form></section>'
        )
        sections = after + inventory if compared else inventory + after
        workspace = f'<div class="stack">{sections}</div>'

    return page_shell(
        f'<ol class="stages" aria-label="Этапы сверки">{steps}</ol>'
        '<div class="eyebrow">ПРОФЕССИОНАЛЬНЫЕ НАВЫКИ</div><h1>Мой маршрут</h1>'
        '<p class="muted">Выбери профессию и сравни её навыки со своими.</p>'
        '<section class="panel chooser"><form method="get">'
        '<label for="role" class="eyebrow">01 / Целевая профессия</label><div class="selector">'
        f'<select name="role" id="role" required><option value="">Выбрать…</option>{opts}</select>'
        f'{chooser_button}</div></form></section>'
        f'{workspace}<footer>Источник: <a href="https://www.onetcenter.org/database.html">'
        f'{SOURCE}</a>. Данные источника на английском. Выбор не сохраняется.</footer>'
    )


def create_app(catalog):
    def app(environ, start_response):
        status = "200 OK"
        method = environ.get("REQUEST_METHOD", "GET")
        if environ.get("PATH_INFO") != "/":
            status, page = "404 Not Found", error_page("Страница не найдена.")
        elif method not in {"GET", "POST"}:
            status, page = "405 Method Not Allowed", error_page("Метод не поддерживается.")
        else:
            try:
                length = int(environ.get("CONTENT_LENGTH") or 0)
                if not 0 <= length <= 16384:
                    raise ValueError("Invalid size")
                if method == "POST":
                    content = environ["wsgi.input"].read(length).decode("utf-8")
                else:
                    content = environ.get("QUERY_STRING", "")
                fields = parse_qs(content, max_num_fields=512)
                role = fields.get("role", [""])[0]
                if role and role not in catalog:
                    status, page = "404 Not Found", error_page("Профессия не найдена.")
                else:
                    selected = fields.get("skill", ()) if method == "POST" else ()
                    page = render(catalog, role, selected, compared=method == "POST")
            except (UnicodeError, ValueError):
                status, page = "400 Bad Request", error_page("Некорректные параметры.")
        body = page.encode("utf-8")
        headers = [("Content-Type", "text/html; charset=utf-8"),
                   ("Content-Length", str(len(body))), ("Cache-Control", "no-store")]
        if status.startswith("405"):
            headers.append(("Allow", "GET, POST"))
        start_response(status, headers)
        return [body]
    return app


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive", default=ARCHIVE)
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    catalog = load_catalog(args.archive)
    with make_server("127.0.0.1", args.port, create_app(catalog)) as server:
        print(f"GEN-OS: http://127.0.0.1:{server.server_port}/")
        server.serve_forever()


if __name__ == "__main__":
    main()
