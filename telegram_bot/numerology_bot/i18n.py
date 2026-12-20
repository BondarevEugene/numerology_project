"""Explicit locale strings; the bot never mixes locales within a report."""

LANGUAGES = {"uk": "🇺🇦 Українська", "ru": "🇷🇺 Русский", "en": "🇬🇧 English"}
UI = {
    "ru": (
        "GENESIS · Психотип по дате",
        "Психотип, разбор по темам и PDF.",
        "Узнать психотип", "Как это работает", "Язык", "Назад",
        "Введи дату рождения: ДД.ММ.ГГГГ. Например, 14.09.1992.",
        "Проверь дату: день, месяц и четырёхзначный год. Не раньше 1900 года и не позже сегодня.",
        ("Число архетипа берётся только из дня рождения: 17 → 1 + 7 = 8. Квадрат Пифагора рассчитывается отдельно по полной дате. "
        "Сначала покажет краткий разбор психотипа, а детали можно открыть в чате или скачать в PDF. "
        "Дату бот хранит в оперативной памяти до 15 минут, не отправляя её в базу или внешние генераторы. "
        "Переписка при этом может остаться в Telegram."),
        "Подробнее", "Кратко", "Скачать PDF", "Другая дата", "Вымышленная дата для примера",
        "Этот разбор закрыт. Введи дату снова.", "Текущий разбор удалён из памяти бота.",
        "Нумерологическая интерпретация для саморефлексии. Не психологический тест и не прогноз.",
        "Психотип по дате", "Архетип", "Сильная сторона", "Зона роста", "Темперамент",
        "Планы и ресурсы", "Отношения", "Самовыражение", "Смысл и результат", "Практика",
        "Квадрат Пифагора", "Рабочие числа", "Отпечаток даты", "Темы для размышления",
    ),
    "uk": (
        "GENESIS · Психотип за датою",
        "Психотип, розбір за темами й PDF.",
        "Дізнатися психотип", "Як це працює", "Мова", "Назад",
        "Введи дату народження: ДД.ММ.РРРР. Наприклад, 14.09.1992.",
        "Перевір дату: день, місяць і чотири цифри року. Не раніше 1900 року й не пізніше сьогодні.",
        ("Число архетипу береться лише з дня народження: 17 → 1 + 7 = 8. Квадрат Піфагора розраховується окремо за повною датою. "
        "Спершу покаже короткий розбір психотипу, а подробиці можна відкрити в чаті або завантажити в PDF. "
        "Дату бот тримає в оперативній пам’яті до 15 хвилин, не надсилаючи її до бази чи зовнішніх генераторів. "
        "Листування при цьому може залишитися в Telegram."),
        "Докладніше", "Коротко", "Завантажити PDF", "Інша дата", "Вигадана дата для прикладу",
        "Цей розбір закрито. Введи дату знову.", "Поточний розбір видалено з пам’яті бота.",
        "Нумерологічна інтерпретація для саморефлексії. Не психологічний тест і не прогноз.",
        "Психотип за датою", "Архетип", "Сильна сторона", "Зона розвитку", "Темперамент",
        "Плани й ресурси", "Стосунки", "Самовираження", "Сенс і результат", "Практика",
        "Квадрат Піфагора", "Робочі числа", "Відбиток дати", "Теми для роздумів",
    ),
    "en": (
        "GENESIS · Birth-date psychotype",
        "Psychotype, a topic-by-topic reading and a PDF.",
        "Explore my psychotype", "How it works", "Language", "Back",
        "Enter a date of birth as DD.MM.YYYY, for example 14.09.1992.",
        "Check the day, month and four-digit year. Use a date from 1900 through today.",
        ("The archetype uses only the day of the month: 17 → 1 + 7 = 8. The Pythagorean square is calculated separately from the full date. "
        "It shows a short psychotype reading first, with details in chat or in a PDF. "
        "The bot keeps the date in memory for up to 15 minutes, without sending it to the database or an external generator. "
        "The messages may remain in Telegram."),
        "More details", "Summary", "Download PDF", "Another date", "Example with a fictional date",
        "This reading has closed. Enter a date again.", "This reading was removed from the bot’s memory.",
        "A numerology interpretation for reflection, not a psychological test or a prediction.",
        "Birth-date psychotype", "Archetype", "Potential strength", "Growth area", "Temperament",
        "Plans and resources", "Relationships", "Self-expression", "Meaning and results", "Practice",
        "Pythagorean square", "Working numbers", "The date’s signature", "Themes to reflect on",
    ),
}
UI_KEYS = (
    "menu", "intro", "create", "help", "language", "back", "ask", "bad_date", "guide",
    "details", "brief", "pdf", "new", "example", "closed", "forgot", "notice",
    "portrait", "archetype", "strength", "risk", "temperament", "planning", "relationships",
    "expression", "priorities", "practice", "square", "numbers", "signature", "reflection",
)
STRINGS = {lang: dict(zip(UI_KEYS, words, strict=True)) for lang, words in UI.items()}


def ui(lang: str, key: str) -> str:
    return STRINGS[lang][key]
