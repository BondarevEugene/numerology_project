"""Localize Modern portrait *presentation labels*, never editorial paragraphs.

The approved catalog provides the localized editorial content itself.  Only exact
UI literals, and anchored renderer-generated formats, are recognized here.
Unrecognized values are passed through without alteration.  This function is
pure and does not consult language models, databases or network services.
"""
from __future__ import annotations

import re

# Each Russian UI literal maps to (Ukrainian, English).  Compact display titles
# deliberately fit the unchanged Modern layout.
LABELS: dict[str, tuple[str, str]] = {
    # Shared furniture; cover, metadata and triad.
    "Символическая интерпретация. Не психологическая диагностика, прогноз или оценка здоровья.": (
        "Символічна інтерпретація. Не психологічна діагностика, прогноз чи оцінка здоров’я.",
        "Symbolic interpretation. Not a psychological diagnosis, prediction or health assessment.",
    ),
    "Расширенный символический портрет — число дня рождения": (
        "Розширений символічний портрет — число дня народження",
        "Extended symbolic portrait — birth-day number",
    ),
    "Numerology · Подробный портрет": ("Numerology · Докладний портрет", "Numerology · Detailed portrait"),
    "Редакция 2 · символическая интерпретация": (
        "Редакція 2 · символічна інтерпретація", "Edition 2 · symbolic interpretation",
    ),
    "Обзор": ("Огляд", "Overview"),
    "CODEX PERSONAE / ПОРТРЕТ": ("CODEX PERSONAE / ПОРТРЕТ", "CODEX PERSONAE / PORTRAIT"),
    "ПОДРОБНЫЙ ОТЧЁТ  /  02": ("ДОКЛАДНИЙ ЗВІТ  /  02", "DETAILED REPORT  /  02"),
    "Число сознания": ("Число свідомості", "Consciousness number"),
    "Число полной даты": ("Число повної дати", "Full-date number"),
    "День рождения": ("День народження", "Birth day"),
    "Полная дата · архивный метод": ("Повна дата · архівний метод", "Full date · legacy method"),
    "ПРИМЕР": ("ПРИКЛАД", "EXAMPLE"),
    "СИЛА": ("СИЛА", "STRENGTH"),
    "ТЕНЬ": ("ТІНЬ", "SHADOW"),
    "РОСТ": ("ЗРОСТАННЯ", "GROWTH"),
    "Психоматрица · количество цифр": ("Психоматриця · кількість цифр", "Psychomatrix · digit counts"),
    "Матрица показывает частоты, а не измеряет способности. Число сознания вычисляется исключительно из дня рождения.": (
        "Матриця показує частоти, а не вимірює здібності. Число свідомості обчислюється лише з дня народження.",
        "The matrix shows frequencies, not a measure of ability. The consciousness number uses only the day of birth.",
    ),
    # Eight core chapters and their subtitles.
    "Внутреннее устройство": ("Внутрішня будова", "Inner world"),
    "Мотивы · внутренние противоречия · личные ориентиры": (
        "Мотиви · внутрішні суперечності · особисті орієнтири", "Motives · inner tensions · personal bearings",
    ),
    "Сила в проявлении": ("Сила у проявах", "Strength in action"),
    "Ресурсы образа · зрелое проявление · практическая проверка": (
        "Ресурси образу · зрілий прояв · практична перевірка", "Archetype resources · mature expression · practical check",
    ),
    "Тень и точки напряжения": ("Тінь і точки напруження", "Shadow and pressure points"),
    "Привычные реакции · внутренние конфликты · выход из повторения": (
        "Звичні реакції · внутрішні конфлікти · вихід із повторення", "Habitual reactions · inner conflicts · breaking the cycle",
    ),
    "Отношения и границы": ("Стосунки й межі", "Relationships and boundaries"),
    "Близость · уважение · разговоры о сложном": (
        "Близькість · повага · розмови про складне", "Closeness · respect · difficult conversations",
    ),
    "Работа и материальная реализация": ("Робота й матеріальна реалізація", "Work and material goals"),
    "Интересы · ответственность · финансовые решения": (
        "Інтереси · відповідальність · фінансові рішення", "Interests · responsibility · financial decisions",
    ),
    "Цикл развития": ("Цикл розвитку", "Development cycle"),
    "Символическая последовательность · практические шаги": (
        "Символічна послідовність · практичні кроки", "Symbolic sequence · practical steps",
    ),
    "Жизненная ситуация": ("Життєва ситуація", "A life situation"),
    "Пример · альтернативные взгляды · действие": (
        "Приклад · альтернативні погляди · дія", "Example · alternative views · action",
    ),
    "Самонаблюдение": ("Самоспостереження", "Self-observation"),
    "Вопросы к себе · сверка с реальным опытом": (
        "Запитання до себе · звірка з реальним досвідом", "Questions for yourself · compare with lived experience",
    ),
    "Ориентир силы": ("Орієнтир сили", "Strength to explore"),
    "Признак напряжения": ("Ознака напруження", "Sign of tension"),
    "Когда помогает": ("Коли допомагає", "When it helps"),
    "Когда мешает": ("Коли заважає", "When it gets in the way"),
    "Следующий шаг": ("Наступний крок", "Next step"),
    "Точка роста": ("Точка зростання", "Growth area"),
    "Применение": ("Застосування", "Application"),
    "Портрет в жизни": ("Портрет у житті", "Portrait in everyday life"),
    "Три самостоятельных примера и личная практика": (
        "Три самостійні приклади й особиста практика", "Three standalone examples and a personal practice",
    ),
    "Неделя наблюдений": ("Тиждень спостережень", "A week of observations"),
    "Выбери один обратимый шаг и каждый день отмечай факт, действие и результат. Не оценивай себя по числу.": (
        "Обери один зворотний крок і щодня відзначай факт, дію та результат. Не оцінюй себе за числом.",
        "Choose one reversible step and note the fact, action and outcome each day. Do not judge yourself by a number.",
    ),
    # Matrix detail.
    "Психоматрица": ("Психоматриця", "Psychomatrix"),
    "Расшифровка психоматрицы": ("Пояснення психоматриці", "Reading the psychomatrix"),
    "Девять ячеек · смысл, повторения и вопросы к себе": (
        "Дев’ять клітинок · зміст, повторення й запитання до себе", "Nine cells · meaning, repetition and questions for yourself",
    ),
    "Продолжение · жизненные ориентиры без оценок": (
        "Продовження · життєві орієнтири без оцінок", "Continued · life prompts without scoring",
    ),
    "Квадрат 3 × 3": ("Квадрат 3 × 3", "3 × 3 square"),
    "Выделены ячейки этой страницы. × — число повторений, не баллы.": (
        "Виділено клітинки цієї сторінки. × — кількість повторень, не бали.",
        "Cells on this page are highlighted. × counts repeats; it is not a score.",
    ),
    "Цифры даты рождения и четырёх рабочих чисел считаются вместе; нули пропускаются.": (
        "Цифри дати народження й чотирьох робочих чисел рахують разом; нулі пропускають.",
        "Digits from the birth date and four working numbers are counted together; zeros are omitted.",
    ),
    "Пустая ячейка не означает отсутствие способности; повторения не подтверждают особый талант. Сопоставляй вопросы с опытом.": (
        "Порожня клітинка не означає браку здібності; повторення не підтверджують особливого таланту. Зіставляй запитання з досвідом.",
        "An empty cell does not mean an ability is missing; repeats do not prove a special talent. Compare the questions with your experience.",
    ),
    # Social appendix.
    "Социальный портрет": ("Соціальний портрет", "Social portrait"),
    "Человек в обществе": ("Людина в суспільстві", "Person in society"),
    "Символический образ и наблюдаемые общественные процессы": (
        "Символічний образ і спостережувані суспільні процеси", "Symbolic image and observable social processes",
    ),
    "Социальная роль числа": ("Соціальна роль числа", "Social role of the number"),
    "Статистика рождения · не характеристика личности": (
        "Статистика народжень · не характеристика особистості", "Birth statistics · not a personality trait",
    ),
    "Полосы масштабированы к максимальной частоте.": (
        "Смуги масштабовано за максимальною частотою.", "The bars are scaled to the highest frequency.",
    ),
    "FiveThirtyEight · CDC/NCHS, таблица по датам": (
        "FiveThirtyEight · CDC/NCHS, таблиця за датами", "FiveThirtyEight · CDC/NCHS, table by date",
    ),
    "Проверяемый статистический источник": ("Перевірне статистичне джерело", "Verifiable statistical source"),
    "Люди и исторические примеры": ("Люди й історичні приклади", "People and historical examples"),
    "Совпадение числа: факты биографии отдельно от авторского ракурса": (
        "Збіг числа: біографічні факти окремо від авторського ракурсу", "Shared number: biographical facts separate from the author's perspective",
    ),
    "Документированные события": ("Документовані події", "Documented events"),
    "Символическая параллель": ("Символічна паралель", "Symbolic parallel"),
    "Даты приведены так, как опубликованы в источниках. Примеры отобраны редакционно; нельзя переносить биографию на читателя или выводить причинную связь между датой и успехом.": (
        "Дати наведено так, як їх опубліковано у джерелах. Приклади дібрано редакційно; не можна переносити біографію на читача чи виводити причинний зв’язок між датою та успіхом.",
        "Dates are given as published by the sources. Examples are editorial selections; a biography cannot be applied to the reader or establish that a date causes success.",
    ),
    "Проявление и реализация": ("Прояв і реалізація", "Expression and fulfillment"),
    "Ресурсные и напряжённые реакции · реальные направления работы": (
        "Ресурсні й напружені реакції · реальні напрями роботи", "Constructive and strained responses · real work directions",
    ),
    "В плюсе · как проявляется ресурс": ("У плюсі · як проявляється ресурс", "Constructive mode · resources in action"),
    "В минусе · пример напряжения": ("У мінусі · приклад напруження", "Strained mode · an example of tension"),
    "Профессии и направления для пробы": ("Професії й напрями для проби", "Occupations and fields to explore"),
    "Это идеи для проверки интереса и компетенций, а не перечень подходящих по дате рождения профессий. Оцени реальные требования и условия.": (
        "Це ідеї для перевірки інтересів і компетентностей, а не перелік професій, що підходять за датою народження. Оціни реальні вимоги та умови.",
        "These are ideas for exploring interests and skills, not a list of careers suited to a birth date. Consider actual requirements and conditions.",
    ),
    "O*NET · самостоятельное исследование профессиональных интересов": (
        "O*NET · самостійне дослідження професійних інтересів", "O*NET · independent career interest exploration",
    ),
    "Из напряжения к опоре": ("Від напруження до опори", "From strain to support"),
    "Практики и увлечения · почему их можно попробовать": (
        "Практики й захоплення · чому їх можна спробувати", "Practices and hobbies · why they may be worth trying",
    ),
    "Три короткие практики": ("Три короткі практики", "Three short practices"),
    "Три направления увлечений": ("Три напрями захоплень", "Three areas of interest"),
    "Это добровольные упражнения для самонаблюдения. Не лечение; при устойчивом сильном дистрессе или угрозе безопасности обратись за профессиональной или срочной помощью.": (
        "Це добровільні вправи для самоспостереження. Не лікування; у разі стійкого сильного дистресу чи загрози безпеці звернися по професійну або невідкладну допомогу.",
        "These are optional self-observation exercises, not treatment. If severe distress persists or safety is at risk, seek professional or urgent help.",
    ),
    "ВОЗ · руководство по совладанию со стрессом": (
        "ВООЗ · посібник із подолання стресу", "WHO · guide to coping with stress",
    ),
    "Семья и близкие отношения": ("Сім’я та близькі стосунки", "Family and close relationships"),
    "Поиск взаимности · построение совместного пространства": (
        "Пошук взаємності · створення спільного простору", "Seeking mutuality · building a shared space",
    ),
    "Как знакомиться и выбирать партнёра": (
        "Як знайомитися й обирати партнера", "Meeting people and choosing a partner",
    ),
    "Как проявляться в семье": ("Як проявлятися в сім’ї", "Showing up in family life"),
    "Обсудите вместе": ("Обговоріть разом", "Discuss together"),
    "Как мы понимаем уважение? Как справедливо распределяем бытовые и финансовые обязанности? Как обозначаем личные границы и время для себя? Каким способом возвращаемся к разговору после конфликта?": (
        "Як ми розуміємо повагу? Як справедливо розподіляємо побутові й фінансові обов’язки? Як позначаємо особисті межі та час для себе? Як повертаємося до розмови після конфлікту?",
        "What does respect mean to us? How do we share household and financial responsibilities fairly? How do we signal personal boundaries and time alone? How do we return to a conversation after conflict?",
    ),
    "Дата рождения не определяет совместимость, способность любить или безопасность отношений. Не терпите насилие и принуждение ради сохранения семьи.": (
        "Дата народження не визначає сумісності, здатності любити чи безпеки стосунків. Не терпіть насильства й примусу заради збереження сім’ї.",
        "A birth date does not determine compatibility, the ability to love or relationship safety. Do not tolerate abuse or coercion to keep a family together.",
    ),
    "ВОЗ · социальные связи": ("ВООЗ · соціальні зв’язки", "WHO · social connection"),
    "OpenStax · социализация, культура и социальная среда": (
        "OpenStax · соціалізація, культура й соціальне середовище", "OpenStax · socialization, culture and social environment",
    ),
    # Patterns appendix.
    "Жизненные проявления": ("Життєві прояви", "Life expressions"),
    "День рождения и его состав": ("День народження та його склад", "Birth day and its digits"),
    "Один архетип · дополнительный символический ракурс": (
        "Один архетип · додатковий символічний ракурс", "One archetype · an additional symbolic perspective",
    ),
    "ДЕНЬ РОЖДЕНИЯ": ("ДЕНЬ НАРОДЖЕННЯ", "BIRTH DAY"),
    "ЧИСЛО СОЗНАНИЯ": ("ЧИСЛО СВІДОМОСТІ", "CONSCIOUSNESS NUMBER"),
    "Арифметика": ("Арифметика", "Arithmetic"),
    "Вопрос для самонаблюдения": ("Запитання для самоспостереження", "A question for self-observation"),
    "День рождения может служить метафорой разных способов проявления одного архетипа. Это не отдельный расчёт личности и не установленная психологическая закономерность.": (
        "День народження може бути метафорою різних способів прояву одного архетипу. Це не окремий розрахунок особистості й не встановлена психологічна закономірність.",
        "A birth day can serve as a metaphor for different expressions of one archetype. It is not a separate personality calculation or an established psychological pattern.",
    ),
    "Линии психоматрицы": ("Лінії психоматриці", "Psychomatrix lines"),
    "Три ячейки в каждой линии · частоты, а не шкала способностей": (
        "Три клітинки в кожній лінії · частоти, а не шкала здібностей", "Three cells per line · frequencies, not a scale of abilities",
    ),
    "Наличие цифры означает только её присутствие в вычислении. Пустая линия не говорит об отсутствии качества; вопрос остаётся приглашением к наблюдению.": (
        "Наявність цифри означає лише її присутність в обчисленні. Порожня лінія не свідчить про брак якості; запитання є запрошенням до спостереження.",
        "A digit's presence means only that it occurs in the calculation. An empty line does not show that a quality is absent; the question invites observation.",
    ),
    "Один образ — четыре роли": ("Один образ — чотири ролі", "One archetype — four roles"),
    "Конкретные ситуации и контрпримеры": ("Конкретні ситуації та контрприклади", "Concrete situations and counterexamples"),
    "Контрпример": ("Контрприклад", "Counterexample"),
    "Карта выхода из минуса": ("Карта виходу з мінуса", "Map for moving out of strain"),
    "Триггер → реакция → последствия → альтернатива": (
        "Тригер → реакція → наслідки → альтернатива", "Trigger → reaction → consequences → alternative",
    ),
    "Триггер": ("Тригер", "Trigger"),
    "Реакция": ("Реакція", "Reaction"),
    "Последствия": ("Наслідки", "Consequences"),
    "Альтернатива": ("Альтернатива", "Alternative"),
    # Voluntary recap.
    "Личные заметки": ("Особисті нотатки", "Personal notes"),
    "Мой первый шаг": ("Мій перший крок", "My first step"),
    "Добровольная рабочая страница, не результат расчёта": (
        "Добровільна робоча сторінка, не результат розрахунку", "Optional worksheet, not a calculated result",
    ),
    "Источник практики ↗": ("Джерело практики ↗", "Practice source ↗"),
    "Открыть портал Numerology ↗": ("Відкрити портал Numerology ↗", "Open Numerology portal ↗"),
    # Case headings generated by the shared report loader.
    "Работа и ответственность": ("Робота й відповідальність", "Work and responsibility"),
    "Отношения и личные границы": ("Стосунки й особисті межі", "Relationships and personal boundaries"),
    "Быт и личная дисциплина": ("Побут і особиста дисципліна", "Daily life and personal discipline"),
    "Личная практика": ("Особиста практика", "Personal practice"),
    "Рабочие числа: ": ("Робочі числа: ", "Working numbers: "),
    # Legacy extended renderer still consumes this furniture.  Coverage is
    # intentional, although the new deep publication is the preferred renderer.
    "Отчёт раскрывает исходный архетип, матрицу, развитие, отношения и практические вопросы. В нём нет баллов характера, вердиктов или обещаний успеха.": (
        "Звіт розкриває вихідний архетип, матрицю, розвиток, стосунки й практичні запитання. У ньому немає балів характеру, вироків чи обіцянок успіху.",
        "The report explores the original archetype, matrix, development, relationships and practical questions. It has no character scores, verdicts or promises of success.",
    ),
    "Расчёт": ("Розрахунок", "Calculation"),
    "Как получено число": ("Як отримано число", "How the number was calculated"),
    "Метод и арифметика": ("Метод і арифметика", "Method and arithmetic"),
    "Частота цифр в психоматрице": ("Частота цифр у психоматриці", "Digit frequency in the psychomatrix"),
    "График показывает только количество цифр, присутствующих в используемой формуле психоматрицы. Это не измерение интеллекта, характера или способностей.": (
        "Графік показує лише кількість цифр, що присутні у формулі психоматриці. Це не вимірювання інтелекту, характеру чи здібностей.",
        "The chart only shows the number of digits in the psychomatrix formula. It is not a measure of intelligence, character or abilities.",
    ),
    "Личность": ("Особистість", "Personality"),
    "Внутренний мир": ("Внутрішній світ", "Inner world"),
    "Мотивация · внутренние противоречия": ("Мотивація · внутрішні суперечності", "Motivation · inner tensions"),
    "Главная тема портрета": ("Головна тема портрета", "Main portrait theme"),
    "Краткая исходная редакция (справочник v1)": (
        "Коротка вихідна редакція (довідник v1)", "Brief original edition (reference v1)",
    ),
    "Проверяй текст на собственном опыте: какие эпизоды совпадают с образом, а какие показывают совершенно другую сторону?": (
        "Перевіряй текст на власному досвіді: які епізоди збігаються з образом, а які показують зовсім інший бік?",
        "Check the text against your own experience: which episodes match the archetype, and which show an entirely different side?",
    ),
    "Три наблюдения к портрету": ("Три спостереження до портрета", "Three portrait observations"),
    "Мотив": ("Мотив", "Motive"),
    "Что побудило меня действовать в конкретной ситуации?": (
        "Що спонукало мене діяти в конкретній ситуації?", "What prompted me to act in a specific situation?",
    ),
    "Противоречие": ("Суперечність", "Tension"),
    "Какие две потребности столкнулись, и что я выбрал?": (
        "Які дві потреби зіткнулися, і що я обрав?", "Which two needs collided, and what did I choose?",
    ),
    "В какой ситуации этот образ совсем не совпал с моим поведением?": (
        "У якій ситуації цей образ зовсім не збігся з моєю поведінкою?", "When did this archetype not match my behavior at all?",
    ),
    "Сила и тень": ("Сила й тінь", "Strength and shadow"),
    "Две стороны проявления": ("Два боки прояву", "Two sides of expression"),
    "Самонаблюдение вместо ярлыков": ("Самоспостереження замість ярликів", "Self-observation instead of labels"),
    "Отношения": ("Стосунки", "Relationships"),
    "Связь с другими": ("Зв’язок з іншими", "Connecting with others"),
    "Общение · границы · конфликты": ("Спілкування · межі · конфлікти", "Communication · boundaries · conflicts"),
    "Что можно заметить": ("Що можна помітити", "What you might notice"),
    "Когда стоит остановиться": ("Коли варто зупинитися", "When to pause"),
    "Проверь своё наблюдение в реальном разговоре: что было фактом, что предположением, чего хотел каждый участник?": (
        "Перевір своє спостереження в реальній розмові: що було фактом, що припущенням, чого хотів кожен учасник?",
        "Check an observation in a real conversation: what was a fact, what was an assumption and what did each participant want?",
    ),
    "От факта к договорённости": ("Від факту до домовленості", "From facts to agreement"),
    "Я заметил… / Мне важно… / Как видишь это ты? / О чём нам удобно договориться? Это пример последовательности разговора, не характеристика партнёра.": (
        "Я помітив… / Мені важливо… / Як це бачиш ти? / Про що нам зручно домовитися? Це приклад послідовності розмови, а не характеристика партнера.",
        "I noticed… / What matters to me… / How do you see it? / What agreement works for us? This is an example conversation sequence, not a description of a partner.",
    ),
    "Реализация": ("Реалізація", "Fulfillment"),
    "Работа и ресурсы": ("Робота й ресурси", "Work and resources"),
    "Интересы · ответственность · результат": ("Інтереси · відповідальність · результат", "Interests · responsibility · results"),
    "Что попробовать": ("Що спробувати", "What to try"),
    "Решения о профессии, деньгах и здоровье принимай на основе фактов, навыков, обстоятельств и консультаций, а не числа рождения.": (
        "Рішення щодо професії, грошей і здоров’я ухвалюй на основі фактів, навичок, обставин і консультацій, а не числа народження.",
        "Make career, money and health decisions based on facts, skills, circumstances and advice, not your birth number.",
    ),
    "Цикл": ("Цикл", "Cycle"),
    "Сохранённая последовательность из справочника": (
        "Збережена послідовність із довідника", "Sequence retained from the reference",
    ),
    "Цикл — символический порядок тем для размышления, а не календарное предсказание.": (
        "Цикл — символічний порядок тем для роздумів, а не календарне передбачення.",
        "The cycle is a symbolic sequence of topics for reflection, not a calendar prediction.",
    ),
    "Практика": ("Практика", "Practice"),
    "От смысла к действию": ("Від змісту до дії", "From meaning to action"),
    "Пример ситуации и проверка собственного опыта": (
        "Приклад ситуації й перевірка власного досвіду", "Example situation and a check against your own experience",
    ),
    "Первый обратимый шаг": ("Перший зворотний крок", "First reversible step"),
    "Вопрос не требует правильного ответа. Выбирай действие, которое безопасно и подходит к твоей реальной ситуации.": (
        "Запитання не вимагає правильної відповіді. Обирай безпечну дію, яка підходить до твоєї реальної ситуації.",
        "The question has no required correct answer. Choose a safe action that fits your actual circumstances.",
    ),
    "Наблюдения": ("Спостереження", "Observations"),
    "Наблюдать, а не судить": ("Спостерігати, а не судити", "Observe, do not judge"),
    "Личные факты отдельно от числовой трактовки": (
        "Особисті факти окремо від числової інтерпретації", "Personal facts separate from numerical interpretation",
    ),
    "Добровольные ответы пользователя (самооценка, не расчёт)": (
        "Добровільні відповіді користувача (самооцінка, не розрахунок)", "Optional user responses (self-assessment, not calculation)",
    ),
    "Отметки не заполнены. Отчёт не назначает их автоматически.": (
        "Позначки не заповнено. Звіт не призначає їх автоматично.", "Ratings were not provided. The report does not assign them automatically.",
    ),
    "Как проверить совпадение с опытом": ("Як перевірити збіг із досвідом", "How to check against experience"),
    "Вспомни один недавний конкретный эпизод. Что произошло? Что ты сделал? Как реагировали другие? Что можно было сделать иначе? Сравни событие с трактовкой, включая то, что с ней не совпадает.": (
        "Згадай один недавній конкретний епізод. Що сталося? Що ти зробив? Як реагували інші? Що можна було зробити інакше? Порівняй подію з інтерпретацією, зокрема те, що з нею не збігається.",
        "Recall one recent, specific episode. What happened? What did you do? How did others react? What could you have done differently? Compare it with the interpretation, including what does not fit.",
    ),
    "Личный план": ("Особистий план", "Personal plan"),
    "Неделя осознанного действия": ("Тиждень усвідомленої дії", "A week of mindful action"),
    "Рабочий лист · добровольный эксперимент": ("Робочий аркуш · добровільний експеримент", "Worksheet · optional experiment"),
    "Один шаг": ("Один крок", "One step"),
    "Каждый день: что попробовал, что изменилось, что не подошло?": (
        "Щодня: що спробував, що змінилося, що не підійшло?", "Each day: what did you try, what changed, what did not fit?",
    ),
    "Редакция 2 · исходный справочник Neon + согласованное расширение. Число дня рождения. Автор платформы: Yevhenii Bondariev.": (
        "Редакція 2 · вихідний довідник Neon + узгоджене розширення. Число дня народження. Автор платформи: Yevhenii Bondariev.",
        "Edition 2 · original Neon reference + approved expansion. Day-of-birth number. Platform author: Yevhenii Bondariev.",
    ),
    "Открыть портал Numerology": ("Відкрити портал Numerology", "Open Numerology portal"),
}

# The uppercase strings used by the running header come only from this
# whitelist; arbitrary Cyrillic headings must not be guessed or translated.
_CHAPTERS = (
    "Обзор", "Внутреннее устройство", "Сила в проявлении", "Тень и точки напряжения",
    "Отношения и границы", "Работа и материальная реализация", "Цикл развития",
    "Жизненная ситуация", "Самонаблюдение", "Применение", "Психоматрица",
    "Социальный портрет", "Жизненные проявления", "Личные заметки", "Расчёт",
    "Личность", "Сила и тень", "Отношения", "Реализация", "Цикл", "Практика",
    "Наблюдения", "Личный план",
)
_UPPER_CHAPTERS = {chapter.upper(): chapter for chapter in _CHAPTERS}
_LOCALIZED_UPPER_CHAPTERS = tuple(
    {LABELS[chapter][column].upper() for chapter in _CHAPTERS} for column in (0, 1)
)
_HEADER = re.compile(r"ЧИСЛО (0[1-9])( {1,2}· {1,2})(.+)")
_DATE = re.compile(
    r"(\d{2}\.\d{2}\.\d{4}) · (День рождения|Полная дата · архивный метод)( · ПРИМЕР)?"
)
_NUMBERS = re.compile(r"Рабочие числа: (-?\d+(?: (?:·|/) -?\d+)*)")
_ARITHMETIC = re.compile(r"Расчёт: ([\d +→=\-]+)")
_CONSCIOUSNESS = re.compile(r"Число сознания ([1-9])")
_SITUATION = re.compile(r"СИТУАЦИЯ (0[1-9])")
_BIRTH_STATS = re.compile(
    r"([\d ]+) зарегистрированных рождений в США, 1994–2003\. Доля числа ([1-9]): "
    r"(\d+,\d{2})%\. Это частота рождения, а не распространённость черт характера\."
)

# Prefixes introduced explicitly by the renderer; the attached text is already
# localized editorial data and is kept byte-for-byte (except known source labels).
_BODY_PREFIXES = ("Контрпример", "Триггер", "Реакция", "Последствия", "Альтернатива")
_BAR_SUFFIX = " Полосы масштабированы к максимальной частоте."
_SOURCE_PREFIX = "Источник ↗ "


def translate(value: str, locale: str) -> str:
    """Translate one PDF presentation value, preserving unknown source text."""
    column = {"uk": 0, "en": 1}.get(locale)
    if column is None or not isinstance(value, str):
        return value
    if value in LABELS:
        return LABELS[value][column]

    if match := _HEADER.fullmatch(value):
        number = ("ЧИСЛО", "NUMBER")[column]
        if match[3] in _UPPER_CHAPTERS:
            chapter = LABELS[_UPPER_CHAPTERS[match[3]]][column].upper()
            return f"{number} {match[1]}{match[2]}{chapter}"
        # Also accept an already-localized chapter if the caller translated
        # the title before constructing the running header.
        if match[3] in _LOCALIZED_UPPER_CHAPTERS[column]:
            return f"{number} {match[1]}{match[2]}{match[3]}"
    if match := _DATE.fullmatch(value):
        suffix = f" · {LABELS['ПРИМЕР'][column]}" if match[3] else ""
        return f"{match[1]} · {LABELS[match[2]][column]}{suffix}"
    if match := _NUMBERS.fullmatch(value):
        label = ("Робочі числа", "Working numbers")[column]
        return f"{label}: {match[1]}"
    if match := _ARITHMETIC.fullmatch(value):
        return f"{LABELS['Расчёт'][column]}: {match[1]}"
    if match := _CONSCIOUSNESS.fullmatch(value):
        return f"{LABELS['Число сознания'][column]} {match[1]}"
    if match := _SITUATION.fullmatch(value):
        return f"{('СИТУАЦІЯ', 'SITUATION')[column]} {match[1]}"
    if match := _BIRTH_STATS.fullmatch(value):
        count, number, percent = match.groups()
        if column == 0:
            return (
                f"{count} зареєстрованих народжень у США, 1994–2003. Частка числа {number}: "
                f"{percent}%. Це частота народжень, а не поширеність рис характеру."
            )
        return (
            f"{count} registered births in the US, 1994–2003. Share of number {number}: "
            f"{percent}%. This is birth frequency, not prevalence of personality traits."
        )

    if value.startswith(_SOURCE_PREFIX) and len(value) > len(_SOURCE_PREFIX):
        label = value[len(_SOURCE_PREFIX):]
        prefix = ("Джерело ↗ ", "Source ↗ ")[column]
        # Source labels which come from the editorial catalog are preserved.
        return prefix + LABELS.get(label, (label, label))[column]
    if value.endswith(_BAR_SUFFIX):
        method = value[:-len(_BAR_SUFFIX)]
        return method + " " + LABELS[_BAR_SUFFIX.strip()][column]
    for prefix in _BODY_PREFIXES:
        marker = prefix + ": "
        if value.startswith(marker) and len(value) > len(marker):
            return LABELS[prefix][column] + ": " + value[len(marker):]
    return value
