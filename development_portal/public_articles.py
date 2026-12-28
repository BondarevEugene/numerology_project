"""Public CMS reads only explicitly published snapshots."""
from datetime import UTC, datetime

from flask import abort, render_template, request

PUBLIC_ENDPOINTS = ("public_articles", "public_article")

STARTER_ARTICLES = (
    ("dnevnik-vmesto-prognoza", "Дневник вместо прогноза",
     "Почему наблюдение за собственными действиями полезнее попытки угадать будущее.",
     ("Утреннее намерение не обязано предсказывать события. Оно может означать, что сегодня ты решил уделить внимание одному качеству: ясности, спокойствию, общению или работе. "
     "Например, выбрав ясность, запиши одну мысль, которую хочешь проверить. Вечером вернись к записи и отметь, удалось ли это.\n\n"
     "Различай намерение, действие и результат. Намерение может изменить твоё внимание; действие — наблюдаемый факт; результат — то, что произошло. Неудавшаяся практика тоже даёт информацию: возможно, шаг был слишком большим или момент не подходил. "
     "Пропущенный день не равен отрицательной оценке.\n\n"
     "Попробуй вести такой журнал неделю. На седьмой день сравни не судьбу и не обещания, а собственные записи: что было посильно, что мешало и к чему хочется вернуться. Фокус дня в кабинете позволяет записывать именно эти наблюдения.")),
    ("fakty-i-predpolozheniya", "Факты, предположения и выбор",
     "Небольшой письменный приём для сложных разговоров и нерешённых задач.",
     ("Представь, что коллега не ответил на важное сообщение. Факт — ответ пока не получен. Предположение — коллега намеренно игнорирует тебя. Возможны и другие объяснения. "
     "Разделение факта и предположения не отменяет твоих чувств и не требует оправдывать чужое поведение. Оно помогает понять, какой вопрос ещё открыт.\n\n"
     "На листе сделай три колонки: что я знаю; чего я не знаю; что могу уточнить. В первой оставь наблюдаемые события, во второй — свои возможные объяснения, в третьей — одно разумное действие. "
     "Если разговор безопасен, спроси о конкретной ситуации, а не о характере человека. Если нет, выбирай границы и поддержку, а не давление на себя.\n\n"
     "Этот приём можно использовать в журнале «Точка осмысления». Решение остаётся за тобой: чужой комментарий — дополнительная перспектива, а не инструкция.")),
    ("chislo-i-lichnost", "Число и личность: где проходит граница",
     "Чем символическое описание отличается от измерения своих черт и реального поведения.",
     ("Сложение цифр дня рождения — арифметическая операция. В Numerology полученное число от 1 до 9 связывается с авторским символическим образом. Такой образ может дать тему для размышления, но сам по себе не устанавливает, какие черты действительно есть у человека. "
     "Совпадение описания с ощущениями не является доказательством достоверности метода.\n\n"
     "Опросник, наблюдение и личный дневник отвечают на другие вопросы. В них важно, какие ответы дал сам человек, в каком контексте и когда. Даже результат опросника не превращает человека в неизменный тип. "
     "В кабинете эти источники разделены: оценки сфер жизни и записи пользователя не рассчитываются из даты и не меняются от символического числа.\n\n"
     "Выбери из портрета одну идею, которая кажется полезной, и проверь её на собственной жизни: вспомни конкретные события, противоположные примеры и альтернативные объяснения. Возьми то, что помогает, и отложи то, что не соответствует твоему опыту.")),
)



def register(app, db):
    from editorial_cms import article_blocks, decorated
    from numerology_admin import published_article, published_articles

    # Initial editorial issues ship with the release; never overwrite an owner's draft or publication.
    with app.app_context(), db() as connection:
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        connection.executemany(
            """INSERT OR IGNORE INTO num_admin_article
            (slug,title,summary,body,live_title,live_summary,live_body,published_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            [(slug,title,summary,body,title,summary,body,stamp,stamp)
             for slug,title,summary,body in STARTER_ARTICLES],
        )

    @app.get("/articles")
    def public_articles():
        rows = [decorated(db(),row) for row in published_articles(db)]
        chosen_lang = request.args.get("lang","")
        if chosen_lang not in {"","ru","uk","en"}:
            abort(404)
        categories = {row["metadata"]["category"]:row["metadata"]["category_title"] for row in rows
                      if row["metadata"].get("category") and row["metadata"].get("category_title")}
        chosen = request.args.get("category","")
        if chosen and chosen not in categories:
            abort(404)
        if chosen:
            rows = [row for row in rows if row["metadata"].get("category")==chosen]
        if chosen_lang:
            rows = [row for row in rows if row["locale"]==chosen_lang]
        return render_template("public_articles.html", articles=rows, article=None, categories=categories, chosen=chosen, chosen_lang=chosen_lang)

    @app.get("/articles/<slug>")
    def public_article(slug):
        if len(slug) > 100:
            abort(404)
        article = published_article(db, slug)
        if article is None:
            abort(404)
        return render_template("public_articles.html", articles=(), article=decorated(db(),article), blocks=article_blocks(db(),article["body"]))
