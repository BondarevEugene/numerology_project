"""Local-only browser preview: role, skill inventory and remaining skills."""

from argparse import ArgumentParser
from html import escape
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from .catalog import ARCHIVE, SOURCE, load_catalog

STYLE = """
:root{color-scheme:dark;font:16px/1.55 system-ui;background:#0c1422;color:#edf4fa}
*{box-sizing:border-box}main{max-width:760px;margin:auto;padding:2rem 1rem}
small{color:#9bcabd}h1,h2{line-height:1.15}section{background:#152336;padding:1rem;
border:1px solid #344962;border-radius:16px;margin:1rem 0}label{display:block}
input,select,button{font:inherit}select{width:100%;padding:.6rem;margin:.35rem 0}
button{display:block;padding:.65rem 1rem;margin-top:.75rem;border:0;border-radius:8px;
background:#a9ead8;color:#102528;font-weight:bold;cursor:pointer}
fieldset{border:0;padding:0}.skill{display:flex;gap:.6rem;align-items:center;min-height:44px;
border-bottom:1px solid #344962}ul{padding-inline-start:1.35rem}a{color:#a9ead8}
"""


def render(catalog, role="", selected=()):
    profession = catalog.get(role)
    opts = "".join(
        f'<option value="{escape(p.key)}"{" selected" if p.key == role else ""}>'
        f'{escape(p.title)}</option>'
        for p in sorted(catalog.values(), key=lambda item: (item.title.casefold(), item.key))
    )
    result = ""
    if profession:
        skills = profession.skills
        known = set(selected).intersection(skill.key for skill in skills)
        unknown = [skill for skill in skills if skill.key not in known]
        checks = "".join(
            '<label class="skill">'
            f'<input type="checkbox" name="skill" value="{escape(skill.key)}"'
            f'{" checked" if skill.key in known else ""}>{escape(skill.name)}'
            f'{" · инструмент" if skill.kind == "tool" else ""}</label>'
            for skill in skills
        )
        gap = "".join(f"<li>{escape(skill.name)}</li>" for skill in unknown[:10])
        if unknown:
            summary = f"<p>Не отмечено: {len(unknown)}. Первые 10 по типу и названию.</p><ul>{gap}</ul>"
        elif skills:
            summary = "<p>Все показанные навыки и инструменты отмечены.</p>"
        else:
            summary = "<p>Для этой профессии в выбранных таблицах нет связей.</p>"
        result = (
            f'<section><h2>{escape(profession.title)}</h2><p>{escape(profession.description)}</p>'
            f'<form method="post"><input type="hidden" name="role" value="{escape(role)}">'
            f'<fieldset><legend>Что я уже умею</legend>{checks}</fieldset>'
            '<button>Показать, чего не хватает</button></form></section>'
            f'<section><h2>Следующие навыки</h2>{summary}'
            '<p>Это сравнение с каталогом, а не оценка пригодности. Курсы ещё не подключены.</p>'
            '</section>'
        )
    return (
        '<!doctype html><html lang="ru"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>GEN-OS · Кабинет развития</title><style>{STYLE}</style>'
        '<main><small>GEN-OS · Операционная система развития</small><h1>Мой маршрут</h1>'
        '<p>Выбери профессию и сравни её навыки со своими.</p><section>'
        '<form method="get"><label for="role">Целевая профессия</label>'
        f'<select name="role" id="role" required><option value="">Выбрать…</option>{opts}</select>'
        '<button>Открыть навыки</button></form></section>'
        f'{result}<footer>Источник: <a href="https://www.onetcenter.org/database.html">'
        f'{SOURCE}</a>. Данные источника на английском. Выбор не сохраняется.</footer></main></html>'
    )


def create_app(catalog):
    def app(environ, start_response):
        status = "200 OK"
        method = environ.get("REQUEST_METHOD", "GET")
        if environ.get("PATH_INFO") != "/":
            status, page = "404 Not Found", "Страница не найдена."
        elif method not in {"GET", "POST"}:
            status, page = "405 Method Not Allowed", "Метод не поддерживается."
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
                    status, page = "404 Not Found", "Профессия не найдена."
                else:
                    selected = fields.get("skill", ()) if method == "POST" else ()
                    page = render(catalog, role, selected)
            except (UnicodeError, ValueError):
                status, page = "400 Bad Request", "Некорректные параметры."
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
