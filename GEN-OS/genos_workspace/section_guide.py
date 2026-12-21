"""Short first-use guides connect the cabinet's real workflows."""

from html import escape

from .i18n import current_locale

# What this page does, a concrete action in it, and the next usable destination.
GUIDES = {
    "/account": (
        ("Проверь, какой шаг предложен и почему. Неделя, главы и курсы считаются отдельно.",
         "Перевір, який крок запропоновано і чому. Тиждень, розділи й курси рахуються окремо.",
         "See the suggested next action and why. Weeks, chapters and courses are tracked separately."),
        "/start", ("Выбрать направление", "Обрати напрям", "Choose a track"),
    ),
    "/start": (
        ("Начни с одного из трёх направлений. Замер не обязателен: можно сразу собрать неделю практики.",
         "Почни з одного з трьох напрямів. Вимірювання необов’язкове: можна одразу скласти тиждень практики.",
         "Start on any of the three tracks. Measurements are optional: you can build a practice week right away."),
        "#start-tracks", ("Сравнить направления", "Порівняти напрями", "Compare tracks"),
    ),
    "/start/baseline": (
        ("Сохрани одно наблюдение с датой, если хочешь позже сравнить его с таким же. Это не диагноз и не оценка личности.",
         "Збережи одне спостереження з датою, якщо згодом хочеш порівняти його з таким самим. Це не діагноз і не оцінка особистості.",
         "Save a dated observation if you want to compare it with the same measure later. It is not a diagnosis or personality rating."),
        "/progress", ("Где появится запись", "Де з’явиться запис", "Where the entry appears"),
    ),
    "/start/body": (
        ("Собери неделю движения, отмечай фактические занятия и выбери следующий шаг после пересмотра.",
         "Склади тиждень руху, позначай фактичні заняття й обери наступний крок після перегляду.",
         "Build a movement week, log what you did, and choose the next step after review."),
        "/start/baseline", ("Мои метрики", "Мої метрики", "My metrics"),
    ),
    "/start/week": (
        ("Отметь одно сегодняшнее действие. Его выполнение появится в истории и счётчике своего направления.",
         "Познач одну сьогоднішню дію. Її виконання з’явиться в історії та лічильнику свого напряму.",
         "Check in on one action today. The result appears in your history and the counter for that track."),
        "/progress", ("Посмотреть счётчики", "Переглянути лічильники", "See your counters"),
    ),
    "/opportunities": (
        ("Выбери профессию и открой одну соседнюю ветку. Сравни общие и недостающие навыки; сходство не означает вероятность успеха.",
         "Обери професію й відкрий одну сусідню гілку. Порівняй спільні та відсутні навички; схожість не означає ймовірність успіху.",
         "Choose a career and open a neighboring branch. Compare shared and missing skills; overlap is not a success probability."),
        "/", ("Выбрать профессию", "Обрати професію", "Choose a career"),
    ),
    "/growth": (
        ("После самооценки выбери один конкретный пробел. Сопоставь предложенное действие с задачами профессии.",
         "Після самооцінювання обери одну конкретну прогалину. Зістав запропоновану дію із завданнями професії.",
         "After self-assessing, pick one specific gap and compare the suggested action with the work that role involves."),
        "/learning/find", ("Найти материал по навыку", "Знайти матеріал за навичкою", "Find a resource by skill"),
    ),
    "/competency-map": (
        ("Открой требование и проследи цепочку: навык, компетенция и практика. Примеры не заменяют реальные объявления.",
         "Відкрий вимогу й простеж ланцюжок: навичка, компетентність і практика. Приклади не замінюють реальних оголошень.",
         "Open a requirement and follow its skill, competency and practice. Examples do not stand in for live job listings."),
        "/learning/find", ("Найти обучение", "Знайти навчання", "Find learning materials"),
    ),
    "/": (
        ("Выбери профессию и отметь знакомые навыки. Сохрани самооценку, чтобы потом сравнить результаты.",
         "Обери професію й познач знайомі навички. Збережи самооцінку, щоб згодом порівняти результати.",
         "Choose a career and mark skills you know. Save your self-assessment to compare it later."),
        "/growth", ("Открыть план развития", "Відкрити план розвитку", "Open the development plan"),
    ),
    "/practice": (
        ("Выбери кейс, дай ответ и сохрани попытку. Вернись к ней позже, чтобы сравнить формулировки.",
         "Обери кейс, дай відповідь і збережи спробу. Повернися до неї згодом, щоб порівняти формулювання.",
         "Try a case and save your attempt. Return later to compare how you phrased it."),
        "/history", ("Открыть журнал попыток", "Відкрити журнал спроб", "Open the attempt log"),
    ),
    "/learning": (
        ("Найди материал под навык и попробуй применить идею. Внешний курс можно вести вручную в трекере.",
         "Знайди матеріал під навичку й спробуй застосувати ідею. Зовнішній курс можна вести вручну у трекері.",
         "Find a resource for a skill and try applying it. You can log external courses manually."),
        "/progress/courses", ("Открыть трекер курсов", "Відкрити трекер курсів", "Open the course tracker"),
    ),
    "/progress": (
        ("Сравни выполненное с оставшимся. Задачи, самооценки и записи о курсах показывают разный прогресс.",
         "Порівняй виконане з тим, що залишилося. Завдання, самооцінки та записи про курси показують різний прогрес.",
         "Compare completed and remaining work. Tasks, self-assessments and course entries track different kinds of progress."),
        "/start/week", ("Вернуться к практике", "Повернутися до практики", "Return to practice"),
    ),
    "/route": (
        ("Здесь учебный маршрут на примере техподдержки. Свои профессиональные ветки можно собрать отдельно.",
         "Тут навчальний маршрут на прикладі техпідтримки. Власні професійні гілки можна скласти окремо.",
         "This is a worked route using technical support. Build your own career branches separately."),
        "/opportunities", ("Построить свои ветки", "Побудувати власні гілки", "Build my own branches"),
    ),
    "/transfer": (
        ("Реши два кейса с одним навыком в разных ситуациях. Сравни, что перенеслось, а что пришлось изменить.",
         "Розв’яжи два кейси з однією навичкою в різних ситуаціях. Порівняй, що перенеслося, а що довелося змінити.",
         "Try two cases that use one skill in different settings. Compare what transferred and what you had to change."),
        "/opportunities", ("Сравнить профессии на карте", "Порівняти професії на карті", "Compare careers on the map"),
    ),
}


def render(path):
    if path not in GUIDES:
        return ""
    index = {"ru": 0, "uk": 1, "en": 2}.get(current_locale(), 0)
    body, url, action = GUIDES[path]
    heading = ("Что делать в этом разделе", "Що робити в цьому розділі", "How to use this section")[index]
    return (
        f'<details class="cab-section-guide"><summary>{escape(heading)}</summary>'
        f'<div><p>{escape(body[index])}</p><a href="{escape(url)}">{escape(action[index])}</a></div></details>'
    )
