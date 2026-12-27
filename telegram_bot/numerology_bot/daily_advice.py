"""Preview-only editorial catalogue. Date is a rotation index, never a forecast."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

SYMBOLIC = ("work", "hobby", "relationships", "growth")
UNIVERSAL = ("nutrition", "health", "rest")
DOMAINS = SYMBOLIC + UNIVERSAL
SOURCES = {
    "nutrition": "https://www.who.int/news-room/fact-sheets/detail/healthy-diet",
    "health": "https://www.who.int/initiatives/behealthy/physical-activity",
    "rest": "https://www.cdc.gov/sleep/about/",
}
DOMAIN_LABELS = {
    "work": "Работа и навыки", "hobby": "Увлечения",
    "relationships": "Отношения", "growth": "Личное развитие",
    "nutrition": "Питание", "health": "Движение и здоровье",
    "rest": "Сон и восстановление",
}
PATH = Path(__file__).with_name("daily_advice_v1_ru.json")


@dataclass(frozen=True)
class AdviceCard:
    id: str
    number: int
    locale: str
    domain: str
    title: str
    action: str
    question: str
    kind: str
    source: str


def validate_catalog(value):
    if value.get("version") != 1 or value.get("locale") != "ru" or value.get("status") != "editorial_review":
        raise ValueError("Unsupported draft editorial catalog")
    cards = []
    seen = set()
    for raw in value["cards"]:
        card = AdviceCard(**raw)
        if card.id in seen or card.locale != "ru" or type(card.number) is not int or card.number not in range(10):
            raise ValueError("Invalid identity")
        if card.number == 0:
            if card.domain not in UNIVERSAL or card.kind != "general_wellbeing" or card.source != SOURCES[card.domain]:
                raise ValueError("Health topics must be shared and sourced")
        elif card.domain not in SYMBOLIC or card.kind != "symbolic_practice":
            raise ValueError("Invalid symbolic topic")
        for field,limit in ((card.title,100),(card.action,480),(card.question,180)):
            if not isinstance(field,str) or not field.strip() or len(field)>limit:
                raise ValueError("Invalid editorial text")
        seen.add(card.id)
        cards.append(card)
    for number in range(1,10):
        for domain in SYMBOLIC:
            if sum(c.number == number and c.domain == domain for c in cards) != 3:
                raise ValueError("Incomplete number")
    for domain in UNIVERSAL:
        if sum(c.number == 0 and c.domain == domain for c in cards) < 6:
            raise ValueError("Incomplete shared topic")
    return tuple(cards)


@lru_cache(maxsize=1)
def load_draft():
    value=json.loads(PATH.read_text(encoding="utf-8"))
    return validate_catalog(value)


def pool(number, *, topics=None, locale="ru"):
    if type(number) is not int or not 1<=number<=9 or locale != "ru":
        raise ValueError("Unavailable locale or number")
    selected=set(DOMAINS if topics is None else topics)
    if not selected or not selected.issubset(DOMAINS):
        raise ValueError("Invalid topics")
    # Stable mixing. Shared wellbeing is not calculated from the number.
    cards=[c for c in load_draft() if c.number in (number,0) and c.domain in selected]
    # Editorial draft includes 132 different cards; no repeats within a pool cycle.
    by_domain={domain:sorted((card for card in cards if card.domain==domain),
                             key=lambda card: hashlib.sha256(f"v1:{card.number}:{card.id}".encode()).digest())
               for domain in DOMAINS if domain in selected}
    # Interleave topics while they have cards; universal ordering is independent of the chosen number.
    result=[]
    for index in range(max(len(group) for group in by_domain.values())):
        result.extend(group[index] for group in by_domain.values() if index<len(group))
    return tuple(result)


def preview_daily(number, day: date, *, topics=None, locale="ru"):
    if type(day) is not date:
        raise ValueError("A calendar day is required")
    cards=pool(number,topics=topics,locale=locale)
    return cards[day.toordinal()%len(cards)]


def format_preview(card):
    """Plain text; never sent to a Telegram user automatically."""
    label=("Общая рекомендация, не связанная с числом." if card.kind=="general_wellbeing" else
           "Редакционная тема для самонаблюдения, не прогноз.")
    source = f"\nИсточник: {card.source}" if card.kind=="general_wellbeing" else ""
    return f"{DOMAIN_LABELS[card.domain]} · {card.title}\n\n{card.action}\n\nВопрос: {card.question}\n\n{label}{source}"
