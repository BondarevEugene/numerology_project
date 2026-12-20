"""Russian editorial adaptation of the legacy interpretation, not an assessment."""
from numerology_bot import translations
from numerology_bot.editorial import Editorial
from numerology_bot.engine import Profile
from numerology_bot.i18n import ui

NOTICE = "Нумерологическая интерпретация для саморефлексии. Не психологический тест и не прогноз."
ARCHETYPES = {
    1: ("Лидер", "Инициатива и умение задавать направление", "Спешка с решением без обратной связи",
        "Перед важным решением спроси одного человека, чего ты можешь не замечать."),
    2: ("Партнёр", "Дипломатия и внимание к людям", "Риск подстроиться и отложить собственное решение",
        "Один раз сегодня сформулируй своё предпочтение прежде, чем услышишь чужое."),
    3: ("Носитель знаний", "Любопытство, систематизация и передача знаний", "Размышления могут отодвигать действие",
        "Выбери одну идею из того, что изучаешь, и попробуй её на маленькой задаче."),
    4: ("Новатор", "Оригинальные идеи и поиск новых решений", "Много начинаний одновременно",
        "Выбери одну идею и опиши короткий эксперимент, который можно завершить за час."),
    5: ("Практик", "Ясность, организация и находчивость в общении", "Слишком жёсткая ставка на один план",
        "Придумай второй способ проверить одну рабочую гипотезу."),
    6: ("Создатель гармонии", "Внимание к атмосфере, отношениям и форме", "Желание довести всё до идеала",
        "Заранее определи, что будет означать «достаточно хорошо» для одного дела."),
    7: ("Стратег", "Видение направления и планирование", "План может усложниться раньше первого шага",
        "Разбей важную задачу на три части и возьми самую маленькую."),
    8: ("Организатор ресурсов", "Практичность и фокус на результате", "Риск держать все решения у себя",
        "Определи одну задачу, которой можно поделиться, и назови ожидаемый результат."),
    9: ("Деятель", "Энергия действия и готовность поддержать других", "Риск взять слишком много обязательств",
        "Проверь одно обязательство: что ты готов сделать, а где нужна граница?"),
}
TEMPERAMENTS = {
    "inward": ("Восстановление в тишине", "Попробуй сравнить, как тебе работается после тихой паузы и после общения."),
    "outward": ("Энергия вовне", "Проверь, помогает ли тебе совместная работа, разговор или движение собраться."),
    "balanced": ("Чередование общения и тишины", "Отметь, когда тебе полезнее побыть в одиночестве, а когда в компании."),
}
VECTORS = {
    "ambition": "В матрице выше линия целей. Вопрос: какой ресурс нужен для ближайшего шага?",
    "stability": "В матрице выше линия устойчивости. Вопрос: какой маленький эксперимент не нарушит привычный уклад?",
    "balance": "В матрице линии целей и устойчивости близки. Вопрос: какой план ты готов довести до результата?",
}
RELATIONSHIPS = {
    "together": "Тема близости. Где забота помогает, а где лучше дать другому больше свободы?",
    "autonomy": "Тема личного пространства. Как сказать о своей потребности в свободе, не обрывая контакт?",
    "both": "Тема баланса. Чего сейчас хочется больше: совместного времени или времени на себя?",
}
EXPRESSION = {
    "visible": "В этой трактовке заметна тема инициативы. Когда полезнее сначала услышать другого?",
    "quiet": "В этой трактовке заметна тема проявленности. Какую мысль ты обычно оставляешь при себе?",
    "steady": "В этой трактовке выделяется баланс. В какой ситуации тебе проще открыто высказать свою позицию?",
}
PRIORITIES = {
    "ideas": "Темы смысла и принципов. Как проверить идею на одном конкретном примере?",
    "practical": "Темы результата и практики. Ради чего тебе важен этот результат?",
    "both": "Темы смысла и результата близки. Где они сейчас усиливают друг друга?",
}
GROWTH = {
    4: "4 · Режим: что помогает регулярно восстанавливаться?",
    5: "5 · Решения: где стоит проверить интуицию фактом?",
    6: "6 · Завершение: какое отложенное дело можно закрыть одним действием?",
    8: "8 · Договорённости: о каком ожидании лучше поговорить заранее?",
}


def report_content(profile: Profile, lang: str = "ru", *, editorial: Editorial | None = None) -> dict:
    title, strength, risk, action = (ARCHETYPES if lang == "ru" else translations.ARCHETYPES[lang])[profile.archetype]
    describing = ""
    if editorial and (editorial.number, editorial.locale) == (profile.archetype, lang):
        title, strength, risk, action = editorial.title, editorial.action_power, editorial.shadow_side, editorial.growth_point
        describing = editorial.describing
    if lang == "ru":
        lines = {"temperament": TEMPERAMENTS, "vector": VECTORS, "relationships": RELATIONSHIPS,
                 "expression": EXPRESSION, "priorities": PRIORITIES,
                 "growth": GROWTH, "no_gaps": "Эти ячейки заполнены; это не оценка способностей или здоровья."}
    else:
        lines = translations.LINES[lang]
    temperament, reflection = lines["temperament"][profile.temperament]
    growth = [text for n, text in lines["growth"].items() if not profile.count(n)]
    return {
        "title": title, "strength": strength, "risk": risk, "temperament": temperament, "step": action,
        "describing": describing,
        "sections": [
            ("temperament", reflection), ("planning", lines["vector"][profile.vector]),
            ("relationships", lines["relationships"][profile.relationships]),
            ("expression", lines["expression"][profile.self_expression]),
            ("priorities", lines["priorities"][profile.priorities]),
        ],
        "growth": growth or [lines["no_gaps"]],
    }


def summary(profile: Profile, lang: str = "ru", *, editorial: Editorial | None = None) -> str:
    doc = report_content(profile, lang, editorial=editorial)
    describing = doc["describing"]
    description = f"\n{describing}\n" if describing else ""
    return (
        f"🧠 {ui(lang, 'portrait')} · {profile.birth:%d.%m.%Y}\n\n"
        f"{ui(lang, 'archetype')} {profile.archetype}: {doc['title']}\n"
        f"{description}{ui(lang, 'strength')}: {doc['strength'].rstrip('.')}.\n"
        f"{ui(lang, 'risk')}: {doc['risk'].rstrip('.')}.\n"
        f"{ui(lang, 'temperament')}: {doc['temperament']}.\n\n"
        f"{ui(lang, 'notice')}"
    )


def details(profile: Profile, lang: str = "ru", *, editorial: Editorial | None = None) -> str:
    doc = report_content(profile, lang, editorial=editorial)
    rows = ["    ".join(str(n) * profile.count(n) or "—" for n in row)
            for row in ((1, 4, 7), (2, 5, 8), (3, 6, 9))]
    parts = ["◈ " + ui(lang, "reflection"), ""]
    if doc["describing"]:
        parts.extend((doc["title"], doc["describing"], ""))
    for key, text in doc["sections"]:
        parts.extend((ui(lang, key), text, ""))
    parts.extend((ui(lang, "risk"), *doc["growth"], "", ui(lang, "practice"), doc["step"], "",
                  ui(lang, "square"), *rows, ui(lang, "numbers") + ": " + ", ".join(map(str, profile.working_numbers)),
                  "", ui(lang, "notice")))
    return "\n".join(parts)
