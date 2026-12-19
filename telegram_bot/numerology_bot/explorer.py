"""Editorial content and optional product link, independent of Telegram."""
import re
from urllib.parse import urlsplit

from numerology_bot.engine import Profile
from numerology_bot.i18n import ui
from numerology_bot.report import report_content

COPY = {
    "ru": {
        "welcome": "Два способа начать: изучить свою матрицу или сопоставить две даты.",
        "pair": "Совместимость дат",
        "first": "◈ Совместимость · 1/3\n\nВведи первую дату: ДД.ММ.ГГГГ.",
        "second": ("◈ Совместимость · 2/3\n\nВведи вторую дату: ДД.ММ.ГГГГ. "
                   "Используй её с согласия человека или возьми вымышленную. Имена не нужны."),
        "focus": "◈ Совместимость · 3/3\n\nВыбери, о чём хочешь поговорить.",
        "focuses": ("Общение", "Близость и границы", "Совместные планы"),
        "choose": "Выбрать другую тему",
        "restart": "Сравнить другие даты",
        "topics": "Изучить портрет",
        "prompt": "Открой любую тему. Можно начать с той, где сейчас больше всего вопросов.",
        "portal": "Открыть портал Numerology",
        "a": "Первая дата",
        "b": "Вторая дата",
        "same": "В этой теме числовые категории совпали. Это повод проверить, сходятся ли ваши ожидания.",
        "diff": "В этой теме числовые категории различаются. Различие не делает отношения хуже.",
        "questions": (
            "Расскажите о недавнем недопонимании. Что каждый тогда услышал, а что хотел сказать?",
            "Назовите по одному привычному способу сблизиться и по одному способу попросить пространство.",
            "Выберите одно общее дело. Запишите, кто начнёт, что значит «готово» и когда сверитесь.",
        ),
        "pair_notice": "Это повод для разговора, а не оценка пары или прогноз. Процентов совместимости нет.",
        "experiments": (
            "После общения и после уединения отметь уровень энергии. Сравни два реальных случая.",
            "Выбери одну цель на неделю. Назови первый шаг, срок и то, без чего он не состоится.",
            "В одном разговоре сначала назови свою потребность, затем спроси, что важно другому.",
            "Выбери одну мысль, которую откладываешь, и попробуй сказать её одним предложением.",
            "Сравни два решения: какое ближе к твоим принципам, а какое даёт более ясный результат?",
        ),
        "try": "Что попробовать",
    },
    "uk": {
        "welcome": "Два способи почати: дослідити свою матрицю або зіставити дві дати.",
        "pair": "Сумісність дат",
        "first": "◈ Сумісність · 1/3\n\nВведи першу дату: ДД.ММ.РРРР.",
        "second": ("◈ Сумісність · 2/3\n\nВведи другу дату: ДД.ММ.РРРР. "
                   "Використовуй її за згодою людини або візьми вигадану. Імена не потрібні."),
        "focus": "◈ Сумісність · 3/3\n\nОбери, про що хочеш поговорити.",
        "focuses": ("Спілкування", "Близькість і межі", "Спільні плани"),
        "choose": "Обрати іншу тему",
        "restart": "Порівняти інші дати",
        "topics": "Дослідити портрет",
        "prompt": "Відкрий будь-яку тему. Почни з тієї, де зараз найбільше запитань.",
        "portal": "Відкрити портал Numerology",
        "a": "Перша дата",
        "b": "Друга дата",
        "same": "У цій темі числові категорії збіглися. Перевірте, чи збігаються ваші очікування.",
        "diff": "У цій темі числові категорії різняться. Це не робить ваші стосунки гіршими.",
        "questions": (
            "Згадайте непорозуміння. Що кожен тоді почув, а що хотів сказати?",
            "Назвіть по одному способу зблизитися й одному способу попросити особистий простір.",
            "Оберіть спільну справу. Запишіть, хто почне, що означає «готово» і коли звіритеся.",
        ),
        "pair_notice": "Це привід для розмови, а не оцінка стосунків чи прогноз. Без відсотків сумісності.",
        "experiments": (
            "Після спілкування й після усамітнення відзнач рівень енергії. Порівняй два реальні випадки.",
            "Обери одну мету на тиждень. Назви перший крок, строк і потрібний ресурс.",
            "В одній розмові спочатку назви свою потребу, а потім спитай, що важливо іншій людині.",
            "Обери одну думку, яку відкладаєш, і спробуй висловити її одним реченням.",
            "Порівняй два рішення: яке ближче до твоїх принципів, а яке дає ясніший результат?",
        ),
        "try": "Що спробувати",
    },
    "en": {
        "welcome": "Two ways to begin: explore your own chart or compare two birth dates.",
        "pair": "Date compatibility",
        "first": "◈ Compatibility · 1/3\n\nEnter the first date: DD.MM.YYYY.",
        "second": ("◈ Compatibility · 2/3\n\nEnter the second date: DD.MM.YYYY. "
                   "Use it with the person's permission, or try a fictional date. No names needed."),
        "focus": "◈ Compatibility · 3/3\n\nChoose what you want to talk about.",
        "focuses": ("Communication", "Closeness and boundaries", "Shared plans"),
        "choose": "Choose another topic",
        "restart": "Compare other dates",
        "topics": "Explore the portrait",
        "prompt": "Open any topic. Start with the one you have the most questions about.",
        "portal": "Open the Numerology portal",
        "a": "First date",
        "b": "Second date",
        "same": "The numerical categories match here. Check whether your real expectations match, too.",
        "diff": "The numerical categories differ here. That is not a verdict on your relationship.",
        "questions": (
            "Recall a recent misunderstanding. What did you each hear, and what did you mean to say?",
            "Name one way you like to get closer and one way you prefer to ask for space.",
            "Choose a shared task. Write down who starts, what done means, and when to check in.",
        ),
        "pair_notice": "A conversation prompt, not a relationship assessment or prediction. No match percentage.",
        "experiments": (
            "Note your energy after social time and after time alone. Compare two specific occasions.",
            "Choose one goal for the week. Name the first step, deadline, and resource you need.",
            "In one conversation, say what you need, then ask what matters to the other person.",
            "Pick one thought you've been holding back and try saying it in one sentence.",
            "Compare two decisions. Which fits your principles, and which has a clearer outcome?",
        ),
        "try": "What to try",
    },
}

TOPIC_ICONS = ("◉", "⚑", "◇", "✦", "◎")
PAIR_ICONS = ("◉", "◇", "⚑")


def portal_link(raw: str) -> str | None:
    if not raw or len(raw) > 512 or not re.fullmatch(r"https://[^\s\\]+", raw):
        return None
    try:
        value = urlsplit(raw)
        if not value.hostname or value.username or value.password or value.port not in (None, 443):
            return None
    except ValueError:
        return None
    return raw


def topic_card(profile: Profile, lang: str, index: int) -> str:
    key, reflection = report_content(profile, lang)["sections"][index]
    local = COPY[lang]
    return (f"{TOPIC_ICONS[index]} {ui(lang, key)} · {index + 1}/5\n\n{reflection}\n\n"
            f"{local['try']}\n{local['experiments'][index]}\n\n{ui(lang, 'notice')}")


def pair_card(first: Profile, second: Profile, lang: str, index: int) -> str:
    local = COPY[lang]
    key = ("temperament", "relationships", "vector")[index]
    section = (0, 2, 1)[index]
    a, b = (report_content(profile, lang) for profile in (first, second))
    comparison = local["same"] if getattr(first, key) == getattr(second, key) else local["diff"]
    return (
        f"{PAIR_ICONS[index]} {local['focuses'][index]}\n\n"
        f"{local['a']} · {first.birth:%d.%m.%Y} · {a['title']}\n{a['sections'][section][1]}\n\n"
        f"{local['b']} · {second.birth:%d.%m.%Y} · {b['title']}\n{b['sections'][section][1]}\n\n"
        f"{comparison}\n\n{local['try']}\n{local['questions'][index]}\n\n{local['pair_notice']}"
    )
