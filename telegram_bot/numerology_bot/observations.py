"""Optional short self-observation, not scored as a psychological instrument."""

LABELS = {
    "ru": {
        "button": "Самонаблюдение", "title": "Мои наблюдения", "intro": "За последние 7 дней",
        "items": ("Мне удавалось выделить время на важную задачу.",
                  "После общения я чаще чувствовал(а) прилив сил.",
                  "Когда я уставал(а), мне удавалось взять паузу."),
        "short": ("Время на важное", "Ресурс от общения", "Пауза при усталости"),
        "scale": "1 — почти никогда, 5 — почти всегда. Здесь нет правильных ответов.",
        "done": "Это твои ответы, не результат расчёта и не психологическая оценка.",
        "pdf": "Самооценка частоты за последние 7 дней",
        "none": "Самонаблюдение ещё не пройдено. В отчёт попадут только твои ответы, если ты решишь их дать.",
    },
    "uk": {
        "button": "Самоспостереження", "title": "Мої спостереження", "intro": "За останні 7 днів",
        "items": ("Мені вдавалося знайти час на важливу справу.",
                  "Після спілкування я частіше відчував(ла) приплив сил.",
                  "Коли я втомлювався(лася), мені вдавалося зробити паузу."),
        "short": ("Час на важливе", "Ресурс від спілкування", "Пауза при втомі"),
        "scale": "1 — майже ніколи, 5 — майже завжди. Правильних відповідей немає.",
        "done": "Це твої відповіді, не результат обчислення й не психологічна оцінка.",
        "pdf": "Самооцінка частоти за останні 7 днів",
        "none": "Самоспостереження ще не пройдено. До звіту увійдуть лише твої відповіді, якщо ти вирішиш їх дати.",
    },
    "en": {
        "button": "Self-observation", "title": "My observations", "intro": "Over the last 7 days",
        "items": ("I made time for an important task.",
                  "I tended to feel more energized after talking with people.",
                  "I took a break when I felt tired."),
        "short": ("Time for what matters", "Energy from talking", "Taking a break"),
        "scale": "1 = almost never; 5 = almost always. There are no right answers.",
        "done": "These are your answers, not a calculation or a psychological assessment.",
        "pdf": "Self-reported frequency over the last 7 days",
        "none": "Self-observation is not yet complete. Your report will include answers only if you choose to give them.",
    },
}
