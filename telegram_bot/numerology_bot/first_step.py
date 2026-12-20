"""An optional self-observation recap, independent of the date and archetype."""

from dataclasses import dataclass

from numerology_bot.magazine import COPY

SOURCE_URL = "https://doi.org/10.1016/S0065-2601(06)38002-1"


@dataclass(frozen=True, slots=True)
class FirstStep:
    blocker: int
    action: int

    def __post_init__(self) -> None:
        if self.blocker not in range(3) or self.action not in range(4):
            raise ValueError("Unknown journal choice")

    def cards(self, lang: str) -> tuple[tuple[str, str], ...]:
        journal = COPY[lang]
        words = WORDS[lang]
        plan, check = journal.plans[self.blocker]
        return (
            (words.observed, journal.outcomes[self.action]),
            (words.barrier, journal.blockers[self.blocker]),
            (words.experiment, plan),
            (words.evidence, check),
        )


@dataclass(frozen=True, slots=True)
class Words:
    title: str
    subtitle: str
    observed: str
    barrier: str
    experiment: str
    evidence: str
    week_title: str
    week_prompt: str
    source: str
    in_pdf: str
    add_date: str


WORDS = {
    "ru": Words(
        "Мой первый шаг", "На основе твоих ответов, не даты рождения.",
        "Что я уже пробовал", "Что мне помешало", "Что я попробую на этой неделе", "Как проверю результат",
        "Через неделю", "Что получилось? Что стоит повторить или изменить?",
        "Источник метода «если → то»: Gollwitzer и Sheeran (2006)",
        "Этот план появится в свежем бесплатном PDF.",
        "Чтобы добавить план в PDF, вернись в меню, выбери «Разбор по дате» и скачай отчёт.",
    ),
    "uk": Words(
        "Мій перший крок", "За твоїми відповідями, а не за датою народження.",
        "Що я вже спробував(-ла)", "Що мені завадило", "Що я спробую цього тижня", "Як перевірю результат",
        "Через тиждень", "Що вдалося? Що варто повторити або змінити?",
        "Джерело методу «якщо → то»: Gollwitzer і Sheeran (2006)",
        "Цей план з’явиться в новому безплатному PDF.",
        "Щоб додати план до PDF, повернися в меню, обери «Розбір за датою» та завантаж звіт.",
    ),
    "en": Words(
        "My first step", "Based on your answers, not your date of birth.",
        "What I already tried", "What got in my way", "What I’ll try this week", "How I’ll check the result",
        "One week later", "What worked? What would I repeat or change?",
        "Source for if–then planning: Gollwitzer and Sheeran (2006)",
        "This plan will appear in a newly generated free PDF.",
        "To add the plan to your PDF, go back to the menu, choose Birth-date reading, and download the report.",
    ),
}
