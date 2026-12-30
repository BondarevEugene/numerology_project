"""Public, read-only numerology tools. No customer records or new tables."""
import re
from io import BytesIO
from urllib.parse import urlencode

from flask import abort, g, render_template, request, send_file, url_for
from numerology_bot.cycle import COPY
from numerology_bot.year_card import (
    LABEL,
    MONTHS,
    PUBLIC_ORIGIN,
    available_years,
    campaign_year,
    months_for,
    phase_for,
    story_card,
)

WORDS = {
    "ru": {
        "title":"Мой год", "intro":"Открой символическую тему года и 12 месяцев. Без регистрации, без полного дня рождения.",
        "day":"День рождения", "month":"Месяц рождения", "year":"Год расчёта", "make":"Создать мою карточку",
        "privacy":"Нужны только день и месяц. Мы не сохраняем ввод и не добавляем его в ссылки или карточки.",
        "download":"Скачать для Stories · PNG", "share":"Поделиться ссылкой в Telegram", "again":"Новый расчёт",
        "read":"Читать энциклопедию", "signup":"Создать кабинет (по коду пилота)", "cabinet":"Мой календарь",
        "tools":"Числа вокруг меня", "tools_intro":"Сложи цифры номера дома, квартиры или другой вымышленной последовательности. Не вводи номер телефона, банковской карты или документа.",
        "digits":"От 1 до 12 цифр", "reduce":"Посчитать", "repeated":"Повторяющиеся числа", "repeated_intro":"Выбери сочетание и посмотри арифметическое сокращение. Это не знак судьбы.",
        "article":"Почитать об образе числа", "notice":"Символическая традиция для размышления, не прогноз, диагноз или доказательство свойств человека.",
        "error":"Проверь поля: реальный день месяца, доступный год или 1–12 цифр с ненулевой суммой.",
        "method":"Сложение цифр до числа от 1 до 9. Это отдельный игровой калькулятор, не изменение формулы портрета.",
        "bot":"Открыть бота", "home":"Главная", "months":"12 месяцев", "result":"Результат сокращения",
        "sharing":"В карточке только число года, тема и месяцы. Ссылка приглашает сделать собственный расчёт, а не открывает твой.",
    },
    "uk": {
        "title":"Мій рік", "intro":"Відкрий символічну тему року і 12 місяців. Без реєстрації й повної дати народження.",
        "day":"День народження","month":"Місяць народження","year":"Рік розрахунку","make":"Створити мою картку",
        "privacy":"Потрібні лише день і місяць. Ми не зберігаємо введення і не додаємо його до посилань чи карток.",
        "download":"Завантажити для Stories · PNG","share":"Поділитися посиланням у Telegram","again":"Новий розрахунок",
        "read":"Читати енциклопедію","signup":"Створити кабінет (за кодом пілоту)","cabinet":"Мій календар",
        "tools":"Числа навколо мене","tools_intro":"Додай цифри номера будинку, квартири або вигаданої послідовності. Не вводь номер телефону, банківської картки чи документа.",
        "digits":"Від 1 до 12 цифр","reduce":"Порахувати","repeated":"Повторювані числа","repeated_intro":"Обери поєднання та подивися арифметичне скорочення. Це не знак долі.",
        "article":"Почитати про образ числа","notice":"Символічна традиція для роздумів, не прогноз, діагноз чи доказ властивостей людини.",
        "error":"Перевір поля: справжній день місяця, доступний рік або 1–12 цифр із ненульовою сумою.",
        "method":"Додавання цифр до числа від 1 до 9. Це окремий ігровий калькулятор, не зміна формули портрета.",
        "bot":"Відкрити бота", "home":"Головна","months":"12 місяців","result":"Результат скорочення",
        "sharing":"У картці лише число року, тема і місяці. Посилання запрошує зробити власний розрахунок, а не відкриває твій.",
    },
    "en": {
        "title":"My year","intro":"Explore a symbolic yearly theme and twelve months. No sign-up or full birth date required.",
        "day":"Birth day","month":"Birth month","year":"Calendar year","make":"Create my card",
        "privacy":"Only the day and month are needed. We do not save the input or include it in links or cards.",
        "download":"Download for Stories · PNG","share":"Share link in Telegram","again":"New calculation",
        "read":"Explore the encyclopedia","signup":"Create account (pilot invite required)","cabinet":"My calendar",
        "tools":"Numbers around me","tools_intro":"Add digits from a house or apartment number, or an invented sequence. Do not enter phone, bank card or document numbers.",
        "digits":"1 to 12 digits","reduce":"Calculate","repeated":"Repeating numbers","repeated_intro":"Choose a sequence and explore its arithmetic reduction. It is not a sign of destiny.",
        "article":"Read about the number's imagery","notice":"A symbolic tradition for reflection, not a prediction, diagnosis or evidence of personal traits.",
        "error":"Check the fields: a valid day of the month, an available year, or 1–12 digits whose sum is not zero.",
        "method":"Add digits until reaching 1–9. This is a separate playful calculator, not a change to the portrait formula.",
        "bot":"Open the bot", "home":"Home","months":"12 months","result":"Reduction result",
        "sharing":"The card shows only the yearly number, theme and months. The link invites others to calculate their own, not access yours.",
    },
}
PUBLIC_ENDPOINTS = ("year_explorer",)
PREVIEW_ENDPOINTS = ("year_preview", "number_preview")
IMAGE_ENDPOINT = "year_story_image"
REPEATED = tuple(str(n)*3 for n in range(1,10)) + ("11:11","22:22","12:21")


def reduction(raw: str) -> tuple[int, ...]:
    if not re.fullmatch(r"[0-9]{1,12}", raw):
        raise ValueError("Only digits")
    steps = [sum(map(int,raw))]
    if steps[0] == 0:
        raise ValueError("No nonzero digits")
    while steps[-1] >= 10:
        steps.append(sum(map(int,str(steps[-1]))))
    return tuple(steps)


def register(app):
    def language():
        code = request.args.get("lang","ru")
        return code if code in WORDS else "ru"

    def display(*, card=None, number=None, error=False):
        lang = language()
        # Fixed anonymous campaign, no phase or input in recipient URLs.
        from_telegram = request.args.get("source") == "telegram"
        signup = url_for("register", lang=lang, utm_source="telegram" if from_telegram else "other",
                         utm_campaign="num-2027000000000001")
        link = PUBLIC_ORIGIN + url_for("year_explorer",lang=lang,source="telegram")
        share = "https://t.me/share/url?" + urlencode({"url":link,"text":f"{LABEL[lang]} · Numerology"})
        return render_template("year_explorer.html", lang=lang, w=WORDS[lang], card=card,
                               copy=COPY[lang], number=number, error=error, months=MONTHS[lang],
                               years=available_years(), selected_year=campaign_year(), share=share,
                               signup=signup, repeated=REPEATED, bot_link="https://t.me/NumerologicsBot?start=year", origin="telegram" if from_telegram else "",
                               account=bool(g.user)), 400 if error else 200

    @app.get("/year")
    def year_explorer():
        return display()

    @app.post("/year/calculate")
    def year_preview():
        # No session mutation or personal records; reject extraneous fields.
        fields = ("day","month","year")
        if set(request.form) != set(fields) or any(len(request.form.getlist(key)) != 1 for key in fields):
            return display(error=True)
        try:
            if any(not re.fullmatch(r"[0-9]{1,4}",request.form[key]) for key in fields):
                raise ValueError("Invalid field")
            day, month, year = (int(request.form[key]) for key in fields)
            if year not in available_years():
                raise ValueError("Unsupported year")
            phase = phase_for(day,month,year)
        except ValueError:
            return display(error=True)
        return display(card={"year":year,"phase":phase,"months":months_for(phase)})

    @app.post("/year/numbers")
    def number_preview():
        if set(request.form) != {"digits"} or len(request.form.getlist("digits")) != 1:
            return display(error=True)
        try:
            raw = request.form["digits"]
            steps = reduction(raw.replace(":","") if raw in REPEATED else raw)
        except ValueError:
            return display(error=True)
        return display(number=steps)

    @app.get("/year/cards/<int:year>/<int:phase>.png")
    def year_story_image(year,phase):
        if year not in available_years() or not 1 <= phase <= 9:
            abort(404)
        data = story_card(language(),year,phase)
        return send_file(BytesIO(data),mimetype="image/png",download_name=f"Numerology-{year}-{phase}.png",
                         as_attachment=request.args.get("download")=="1")
