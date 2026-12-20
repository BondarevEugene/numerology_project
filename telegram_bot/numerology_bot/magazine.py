"""Localized, optional journal cards. Actions describe behavior; nobody is scored."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Copy:
    story: str
    scene: str
    behavior: str
    year: str
    unavailable: str
    back: str
    story_disclaimer: str
    dilemma_disclaimer: str
    after: str
    practice: str
    changed: str
    plan: str
    evidence: str
    situation: str
    blockers: tuple[str, ...]
    past: str
    actions: tuple[str, ...]
    outcomes: tuple[str, ...]
    plans: tuple[tuple[str, str], ...]
    image: str
    image_error: str
    not_assessment: str


COPY = {
    "ru": Copy(
        "📖 История человека", "🧪 Проверить на себе", "🧠 Как я действую", "🧭 Мой год",
        "Эта карточка пока недоступна.", "↩ К портрету",
        "Биография документальна. Совпадение числа ничего не доказывает о характере или талантах.",
        "Здесь нет правильного ответа. Посмотри, что даёт каждый подход и чем придётся пожертвовать.",
        "Что даёт твой выбор", "На практике", "Попробовать другой подход",
        "Твой следующий шаг", "Факт для проверки",
        "Вспомни одно дело за последние 7 дней, которое не сдвинулось. Что мешало?",
        ("Неясен старт", "Не нашлось времени", "Ждал ответа"),
        "А в деле, которое получилось, что ты сделал сам?",
        ("Разбил на шаги", "Защитил время", "Уточнил у человека", "Не уверен"),
        ("Ты отметил, что разбил дело на шаги.", "Ты отметил, что заранее выделил время.",
         "Ты отметил, что задал вопрос человеку.", "Ты пока не уверен, что помогло. Это нормально."),
        (("Если снова открою эту задачу, выделю 10 минут на первый черновик.", "К концу десяти минут черновик существует."),
         ("Если завтра закончится первая встреча, выделю 15 минут только на эту задачу.", "Запланированные 15 минут состоялись."),
         ("Если к полудню ответа не будет, задам один конкретный вопрос и предложу срок.", "Следующее действие и срок согласованы.")),
        "Показать схему", "Схема сейчас недоступна. Формула и вопрос остались выше.",
        "Это самонаблюдение по твоему ответу, не тест и не оценка личности.",
    ),
    "uk": Copy(
        "📖 Історія людини", "🧪 Перевірити на собі", "🧠 Як я дію", "🧭 Мій рік",
        "Ця картка поки недоступна.", "↩ До портрета",
        "Біографія документальна. Збіг числа нічого не доводить про характер чи здібності.",
        "Тут немає правильної відповіді. Подивися, що дає кожен підхід і чим доведеться пожертвувати.",
        "Що дає твій вибір", "На практиці", "Спробувати інший підхід",
        "Твій наступний крок", "Факт для перевірки",
        "Згадай одну справу за останні 7 днів, яка не зрушила з місця. Що завадило?",
        ("Неясно, з чого почати", "Не знайшлося часу", "Чекав(-ла) відповіді"),
        "А в справі, яка вдалася, що ти зробив(-ла) самостійно?",
        ("Розбив(-ла) на кроки", "Виділив(-ла) час", "Поставив(-ла) запитання", "Не впевнений(-а)"),
        ("Ти зазначив(-ла), що розбив(-ла) справу на кроки.", "Ти зазначив(-ла), що заздалегідь виділив(-ла) час.",
         "Ти зазначив(-ла), що поставив(-ла) людині запитання.", "Поки неясно, що саме допомогло. Це нормально."),
        (("Якщо знову відкрию це завдання, виділю 10 хвилин на першу чернетку.", "За десять хвилин є чернетка."),
         ("Якщо завтра завершиться перша зустріч, відведу 15 хвилин лише на це завдання.", "Заплановані 15 хвилин відбулися."),
         ("Якщо до полудня відповіді не буде, поставлю одне конкретне запитання й запропоную термін.", "Наступну дію й термін узгоджено.")),
        "Показати схему", "Схема зараз недоступна. Формулу й запитання видно вище.",
        "Це самоспостереження за твоєю відповіддю, не тест і не оцінка особистості.",
    ),
    "en": Copy(
        "📖 A person’s story", "🧪 Try a situation", "🧠 How I act", "🧭 My year",
        "This card is not available yet.", "↩ Back to portrait",
        "This is a documented biography. A shared number says nothing about personality or ability.",
        "There is no correct answer. Look at what each approach offers and what you might give up.",
        "What your choice offers", "In practice", "Try another option",
        "Your next step", "A fact to check",
        "Think of one task that stalled in the past seven days. What got in the way?",
        ("The start was unclear", "I didn’t find time", "I was waiting for a reply"),
        "Think of a task that did go well. What did you do yourself?",
        ("Broke it into steps", "Protected time", "Asked a question", "I’m not sure"),
        ("You said you broke the task into steps.", "You said you set time aside in advance.",
         "You said you asked someone a question.", "You aren’t sure what helped yet. That’s fine."),
        (("If I reopen this task, I’ll spend 10 minutes on a first draft.", "A draft exists after ten minutes."),
         ("If tomorrow’s first meeting ends, I’ll set aside 15 minutes just for this task.", "I used the 15-minute slot."),
         ("If I have no reply by noon, I’ll ask one specific question and propose a deadline.", "We agreed on a next action and a deadline.")),
        "Show the wheel", "The wheel is unavailable right now. The formula and prompt are above.",
        "This is reflection on your answer, not a test or personality rating.",
    ),
}
