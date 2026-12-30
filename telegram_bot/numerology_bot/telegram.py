"""A three-language private chat flow; no persistent birth date or answers."""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import OrderedDict
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import gettempdir
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LinkPreviewOptions,
    Message,
    ReplyKeyboardMarkup,
)

from numerology_bot import (
    advice_client,
    cta,
    cycle,
    news_client,
    notification_preferences,
)
from numerology_bot.cycle_image import preview as cycle_preview
from numerology_bot.daily_advice import DOMAINS as ADVICE_DOMAINS
from numerology_bot.editorial import Editorial, EditorialCatalog
from numerology_bot.engine import Profile, calculate, parse_birth_date
from numerology_bot.explorer import (
    COPY,
    PAIR_ICONS,
    TOPIC_ICONS,
    pair_card,
    portal_link,
    topic_card,
)
from numerology_bot.first_step import WORDS as STEP_WORDS
from numerology_bot.first_step import FirstStep
from numerology_bot.guide_catalog import Guide, GuideCatalog
from numerology_bot.i18n import LANGUAGES, ui
from numerology_bot.knowledge_store import KnowledgeCatalog
from numerology_bot.localized_catalog import LocalizationUnavailable, LocalizedCatalog
from numerology_bot.magazine import COPY as JOURNAL
from numerology_bot.monitoring import Metrics
from numerology_bot.observations import LABELS
from numerology_bot.pair_depth import PairDepthCatalog
from numerology_bot.paired_report import calculate_comparison, render_pair_pdf
from numerology_bot.pdf_report import render_pdf
from numerology_bot.personality_v2 import PersonalityCatalog
from numerology_bot.portal_bridge import WORDS as BRIDGE_WORDS
from numerology_bot.portal_bridge import PortalBridge
from numerology_bot.portrait_patterns import PatternsCatalog
from numerology_bot.portrait_report import PortraitReport, load_report
from numerology_bot.report import details, summary
from numerology_bot.social_knowledge import SocialCatalog
from numerology_bot.stars_flow import MESSAGES, StarsPDF
from numerology_bot.year_card import LABEL as YEAR_LABEL
from numerology_bot.year_card import campaign_year, phase_for, story_card

WELCOME = "◇ NUMEROLOGY\n\nОбери мову · Выбери язык · Choose a language"
CLOSED = "Пілот закритий · Пилот закрыт · Private pilot"
EXAMPLE = date(1992, 9, 14)
_DEFAULT_PATTERNS = object()
_DEFAULT_PAIR_DEPTH = object()
_DEFAULT_LOCALIZED = object()
SHORT_NOTICE = {
    "uk": "Це коротка версія українською; повний переклад ще не доступний.",
    "en": "This is the shorter English edition; the complete translation is not yet available.",
}
PAIR_CONSENT = (
    "Получено согласие на использование второй даты либо это вымышленный пример? "
    "После расчёта полная вторая дата не сохраняется в памяти бота и не входит в PDF. "
    "Парный PDF содержит только числа, матрицы и темы для разговора. "
    "В полном личном PDF по твоему выбору выводится первая дата; парный раздел добавляется только по отдельной кнопке."
)

NAV_ACTIONS = ("start", "home", "create", "example", "pdf", "help", "language", "pair")
LEGACY_NAV = {
    "uk": ("↻ Старт", "⌂ Головне меню", "✦ Створити портрет", "◉ Приклад", "↓ PDF", "❔ Допомога", "🌐 Мова"),
    "ru": ("↻ Старт", "⌂ Главное меню", "✦ Создать портрет", "◉ Пример", "↓ PDF", "❔ Помощь", "🌐 Язык"),
    "en": ("↻ Start", "⌂ Main menu", "✦ Create portrait", "◉ Example", "↓ PDF", "❔ Help", "🌐 Language"),
}
LEGACY_NAV = {lang: (*labels, "◇ " + COPY[lang]["pair"]) for lang, labels in LEGACY_NAV.items()}
NAV_LABELS = {
    lang: ("🔄 " + old[0].split(" ", 1)[1], "🏠 " + old[1].split(" ", 1)[1],
           "🧠 " + ui(lang, "create"), "🧪 " + old[3].split(" ", 1)[1],
           "📄 " + ui(lang, "pdf"), "❔ " + ui(lang, "help"), old[6], "🤝 " + COPY[lang]["pair"])
    for lang, old in LEGACY_NAV.items()
}
NAV_LOOKUP = {
    label: (lang, action)
    for table in (LEGACY_NAV, NAV_LABELS)
    for lang, labels in table.items()
    for action, label in zip(NAV_ACTIONS, labels, strict=True)
}
MAIN_CHOICES = {
    "ru": (("🧠 Разбор по дате", "🧪 Как я действую"), ("🤝 Совместимость", "◇ NUMEROLOGY"),
           ("🌐 Язык", "❔ Помощь"), ("◇ Мой год",)),
    "uk": (("🧠 Розбір за датою", "🧪 Як я дію"), ("🤝 Сумісність", "◇ NUMEROLOGY"),
           ("🌐 Мова", "❔ Допомога"), ("◇ Мій рік",)),
    "en": (("🧠 Birth-date reading", "🧪 How I act"), ("🤝 Compatibility", "◇ NUMEROLOGY"),
           ("🌐 Language", "❔ Help"), ("◇ My year",)),
}
MAIN_ACTIONS = (("create", "practice"), ("pair", "portal"), ("language", "help"), ("year",))
for _locale, _rows in MAIN_CHOICES.items():
    for _labels, _actions in zip(_rows, MAIN_ACTIONS, strict=True):
        for _label, _action in zip(_labels, _actions, strict=True):
            if _action != "portal":
                NAV_LOOKUP[_label] = (_locale, _action)
PORTAL_TAP = "◇ NUMEROLOGY"
PORTAL_LABELS = {PORTAL_TAP, "🧬 GENESIS"}
LANGUAGE_LOOKUP = {label: lang for lang, label in LANGUAGES.items()}
MENU_INTRO = {
    "ru": ("С чего хочешь начать? Все разделы на клавиатуре внизу.", "Портал Numerology сейчас недоступен."),
    "uk": ("З чого хочеш почати? Усі розділи на клавіатурі внизу.", "Портал Numerology зараз недоступний."),
    "en": ("Where would you like to start? All sections are on the keyboard below.", "The Numerology portal is unavailable."),
}
NAV_HINT = {
    "uk": "🏠 Додому можна повернутися з будь-якого кроку.",
    "ru": "🏠 В главное меню можно вернуться с любого шага.",
    "en": "🏠 You can return to the main menu from any step.",
}
PDF_HINT = {
    "uk": "Спочатку відкрий розбір психотипу або приклад.",
    "ru": "Сначала открой разбор психотипа или пример.",
    "en": "Open a psychotype reading or the example first.",
}


@dataclass(slots=True)
class Journal:
    guide: Guide | None = None
    blocker: int | None = None
    act: int | None = None
    view: str = ""
    year: tuple[int, int] | None = None

    def first_step(self) -> FirstStep | None:
        if self.blocker is None or self.act is None:
            return None
        return FirstStep(self.blocker, self.act)

    def carry_answers(self, previous: Journal) -> None:
        self.blocker, self.act = previous.blocker, previous.act


@dataclass(slots=True)
class Visit:
    nonce: str
    expiry: float
    lang: str
    profile: Profile | None = None
    scores: tuple[int, ...] = ()
    sample: bool = False
    pair_mode: bool = False
    pair_dates: tuple[date, ...] = ()
    pair_consent: bool = False
    pair_result: dict | None = None
    pair_publication: PortraitReport | None = None
    editorial: Editorial | None = None
    journal: Journal = field(default_factory=Journal)
    flow_keyboard: bool = False
    editorial_retry_used: bool = False


class Visits:
    def __init__(self, *, ttl: int = 900, bound: int = 1000, clock=time.monotonic):
        self.ttl = ttl
        self.bound = bound
        self.clock = clock
        self.items: OrderedDict[int, Visit] = OrderedDict()

    def purge(self):
        while self.items and next(iter(self.items.values())).expiry <= self.clock():
            self.items.popitem(last=False)

    def get(self, user_id: int) -> Visit | None:
        self.purge()
        return self.items.get(user_id)

    def put(self, user_id: int, lang: str, profile: Profile | None = None, *, sample=False) -> Visit:
        self.purge()
        self.items.pop(user_id, None)
        result = Visit(secrets.token_hex(6), self.clock() + self.ttl, lang, profile, sample=sample)
        self.items[user_id] = result
        if len(self.items) > self.bound:
            self.items.popitem(last=False)
        return result

    def forget(self, user_id: int):
        self.items.pop(user_id, None)


def _button(text: str, callback: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback)


def _keyboard(rows: list) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _bottom(rows):
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)


def languages():
    return _bottom([[KeyboardButton(text=label) for label in LANGUAGES.values()]])


def menu_keys(lang, *, advice=False, news=False, notifications=False):
    primary_style = {"style": "success"} if "style" in KeyboardButton.model_fields else {}
    return _bottom([[KeyboardButton(text=label, **(primary_style if i == j == 0 else {}))
                     for j, label in enumerate(row)] for i, row in enumerate(MAIN_CHOICES[lang])]
                    + ([[KeyboardButton(text=advice_client.LABELS[lang])]] if advice else [])
                    + ([[KeyboardButton(text=news_client.LABELS[lang])]] if news else [])
                    + ([[KeyboardButton(text=notification_preferences.LABELS[lang])]] if notifications else []))


def bottom_keys(lang: str) -> ReplyKeyboardMarkup:
    return _bottom([[KeyboardButton(text=NAV_LABELS[lang][1])]])


def menu_text(lang: str) -> str:
    return f"🧬 {ui(lang, 'menu')}\n\n{MENU_INTRO[lang][0]}\n\n{ui(lang, 'notice')}"


def help_text(lang: str, *, paid: bool = False) -> str:
    result = ui(lang, "guide") + "\n\n" + ui(lang, "notice")
    return result + "\n\n" + MESSAGES[lang]["retention"] if paid else result


def help_keys(lang: str) -> InlineKeyboardMarkup:
    return _keyboard([[_button(NAV_LABELS[lang][3], "menu:example")]])


def portal_row(lang: str, url: str | None) -> list:
    return [[InlineKeyboardButton(text="◇ NUMEROLOGY · " + cta.BUTTON[lang], url=url)]] if url else []


def pair_keys(visit: Visit, url: str | None, *, result=False) -> InlineKeyboardMarkup:
    local = COPY[visit.lang]
    marker = f"pair:{visit.nonce}:"
    pdf_actions = (
        [
            [_button("📄 Парный PDF · бесплатно", marker + "pdf")],
            [_button("📘 Личный PDF + парный раздел", marker + "fullpdf")],
        ]
        if visit.lang == "ru" and visit.pair_consent and visit.pair_result is not None else []
    )
    if result:
        duo = []
        if url:
            parts = urlsplit(url)
            labels = {"ru": "Пригласить мою цифровую половину", "uk": "Запросити мою цифрову половинку", "en": "Invite my digital other half"}
            duo = [[InlineKeyboardButton(text=labels[visit.lang], url=urlunsplit((parts.scheme, parts.netloc, "/cabinet/duo", "lang=" + visit.lang, "")))]]
        return _keyboard([
            *pdf_actions,
            *duo,
            [_button("🗂 " + local["choose"], marker + "choose")],
            [_button("🔄 " + local["restart"], "menu:pair")],
            *portal_row(visit.lang, url),
        ])
    return _keyboard([
        *[[_button(f"{icon} {label}", marker + str(i))]
          for i, (icon, label) in enumerate(zip(PAIR_ICONS, local["focuses"], strict=True))],
        *pdf_actions,
    ])


def topic_keys(visit: Visit) -> InlineKeyboardMarkup:
    marker = f"num:{visit.nonce}:"
    keys = ("temperament", "planning", "relationships", "expression", "priorities")
    return _keyboard([
        *[[_button(f"{icon} {ui(visit.lang, key)}", marker + f"topic{i}")]
          for i, (icon, key) in enumerate(zip(TOPIC_ICONS, keys, strict=True))],
        [_button("↩️ " + NAV_COPY[visit.lang]["result"], marker + "brief")],
    ])


def topic_navigation(visit: Visit) -> InlineKeyboardMarkup:
    lang = visit.lang
    marker = f"num:{visit.nonce}:"
    return _keyboard([
        [_button("🗂 " + NAV_COPY[lang]["topics"], marker + "topics")],
        [_button("↩️ " + NAV_COPY[lang]["result"], marker + "brief")],
    ])


NAV_COPY = {
    "ru": {"topics": "К списку тем", "result": "К психотипу"},
    "uk": {"topics": "До списку тем", "result": "До психотипу"},
    "en": {"topics": "Back to topics", "result": "Back to psychotype"},
}


def actions(visit: Visit, *, expanded: bool = False, url: str | None = None):
    def button(label: str, command: str):
        return _button(label, f"num:{visit.nonce}:{command}")

    lang = visit.lang
    toggle = "brief" if expanded else "details"
    local = JOURNAL[lang]
    marker = f"mag:{visit.nonce}:"
    rows = [
        [button(NAV_LABELS[lang][4], "download")],
        [_button(local.story, marker + "story")],
        [_button(local.scene, marker + "scene")],
        [_button("🧭 " + STEP_WORDS[lang].title, marker + "behavior")],
        [_button(local.year, marker + "year")],
        [button("🗂 " + COPY[lang]["topics"], "topics"), button(ui(lang, toggle), toggle)],
        [button("📅 " + ui(lang, "new"), "reset")],
        *portal_row(lang, url),
    ]
    if expanded:
        rows.insert(5, [button("📝 " + LABELS[lang]["button"], "observe")])
    return _keyboard(rows)


RECOVERY = {
    "uk": ("Цього розбору психотипу більше немає в пам’яті бота.",
           "Цей розбір сумісності більше не доступний у пам’яті бота.",
           "Ввести дату знову", "Ввести обидві дати знову"),
    "ru": ("Этого разбора психотипа больше нет в памяти бота.",
           "Этого разбора совместимости больше нет в памяти бота.",
           "Ввести дату снова", "Ввести обе даты снова"),
    "en": ("This psychotype reading is no longer in the bot’s memory.",
           "This compatibility reading is no longer in the bot’s memory.",
           "Enter the date again", "Enter both dates again"),
}


# Labels from messages already sent before the navigation refresh.
LEGACY_BUTTONS = {
    "uk": {"◉ Дослідити портрет", "Створити портрет"},
    "ru": {"◉ Изучить портрет", "Создать портрет"},
    "en": {"◉ Explore the portrait", "Create a portrait"},
}
LEGACY_TOPIC_ICONS = ("◉", "⚑", "◇", "✦", "◎")
LEGACY_PAIR_ICONS = ("◉", "◇", "⚑")


def recovery_locale(query: CallbackQuery, visit: Visit | None) -> str | None:
    if visit:
        return visit.lang
    # Old buttons do not encode language. Recognize only known UI labels,
    # never recover birth dates or calculations from Telegram message text.
    markup = query.message.reply_markup if isinstance(query.message, Message) else None
    if markup:
        labels = {button.text for row in markup.inline_keyboard for button in row}
        candidates = {}
        labels_plain = {label.split(" ", 1)[-1] for label in labels if " " in label}
        for lang in LANGUAGES:
            known = {ui(lang, k) for k in ("details", "brief", "pdf", "new", "temperament",
                                           "planning", "relationships", "expression", "priorities")}
            known.update((*LEGACY_BUTTONS[lang], *LEGACY_NAV[lang], *NAV_LABELS[lang],
                          *NAV_COPY[lang].values(), COPY[lang]["portal"], COPY[lang]["topics"],
                          JOURNAL[lang].story, JOURNAL[lang].scene, JOURNAL[lang].behavior,
                          JOURNAL[lang].year, JOURNAL[lang].back, *JOURNAL[lang].blockers, *JOURNAL[lang].actions,
                          *(label for row in MAIN_CHOICES[lang] for label in row if label != PORTAL_TAP),
                          COPY[lang]["choose"], COPY[lang]["restart"]))
            known.update(f"{icon} {name}" for icons in (PAIR_ICONS, LEGACY_PAIR_ICONS)
                         for icon, name in zip(icons, COPY[lang]["focuses"], strict=True))
            known.update(f"{icon} {ui(lang, key)}" for icons in (TOPIC_ICONS, LEGACY_TOPIC_ICONS)
                         for icon, key in zip(
                             icons, ("temperament", "planning", "relationships", "expression", "priorities"),
                             strict=True,
                         ))
            # Emojis are presentation only. A unique localized label remains identifiable either way.
            known.update((ui(lang, "create"), ui(lang, "help"), ui(lang, "language")))
            for label in (labels | labels_plain) & known:
                candidates.setdefault(label, set()).add(lang)
        unique = {next(iter(matched)) for matched in candidates.values() if len(matched) == 1}
        if len(unique) == 1:
            return unique.pop()
    locale = (query.from_user.language_code or "").lower().replace("_", "-").split("-", 1)[0]
    return locale if locale in LANGUAGES else None


def today():
    return datetime.now(ZoneInfo("Europe/Kyiv")).date()


def _present(visit):
    title = ui(visit.lang, "example") + "\n\n" if visit.sample else ""
    return title + summary(visit.profile, visit.lang, editorial=visit.editorial)


async def _question(message, visit, url=None):
    localized = LABELS[visit.lang]
    i = len(visit.scores)
    if i >= 3:
        choices = "\n".join(f"{label}: {value}/5" for label, value in zip(localized["short"], visit.scores, strict=True))
        await message.edit_text(f"{localized['title']}\n\n{choices}\n\n{localized['done']}",
                                reply_markup=actions(visit, expanded=True, url=url))
        return
    await message.edit_text(
        f"{localized['title']} · {i+1}/3\n\n{localized['intro']}:\n{localized['items'][i]}\n\n{localized['scale']}",
        reply_markup=_keyboard([
            [_button(str(value), f"num:{visit.nonce}:answer:{i}:{value}") for value in range(1, 6)],
            [_button(ui(visit.lang, "back"), f"num:{visit.nonce}:details")],
        ]),
    )


def build_router(allowed: frozenset[int] | None, visits: Visits, *, portal_url: str = "",
                 stars: StarsPDF | None = None, metrics: Metrics | None = None,
                 editorial_catalog: EditorialCatalog | None = None,
                 guide_catalog: GuideCatalog | None = None,
                 portal_bridge: PortalBridge | None = None,
                 personality_catalog: PersonalityCatalog | None = None,
                 knowledge_catalog: KnowledgeCatalog | None = None,
                 social_catalog: SocialCatalog | None = None,
                 patterns_catalog=_DEFAULT_PATTERNS,
                 pair_depth_catalog=_DEFAULT_PAIR_DEPTH,
                 localized_catalog=_DEFAULT_LOCALIZED,
                 daily: advice_client.AdviceClient | None = None,
                 news: news_client.NewsClient | None = None, campaign_delivery: bool = False) -> Router:
    url = portal_link(portal_url)
    router = Router(name="numerology")
    payments = stars or StarsPDF(metrics=metrics)
    catalog = editorial_catalog or EditorialCatalog()
    guides = guide_catalog or GuideCatalog()
    # Retain the personality_catalog argument for callers of older releases;
    # the full Russian report no longer combines two independent revisions.
    knowledge_catalog = knowledge_catalog or KnowledgeCatalog.from_env(
        Path(gettempdir()) / "numerology-knowledge-v1.sqlite3"
    )
    social_catalog = social_catalog or SocialCatalog.from_env(
        Path(gettempdir()) / "numerology-social-v1.sqlite3"
    )
    if patterns_catalog is _DEFAULT_PATTERNS:
        patterns_catalog = PatternsCatalog.from_env(
            Path(gettempdir()) / "numerology-patterns-v1.sqlite3"
        )
    if pair_depth_catalog is _DEFAULT_PAIR_DEPTH:
        pair_depth_catalog = PairDepthCatalog.from_env(
            Path(gettempdir()) / "numerology-pair-depth-v1.sqlite3"
        )
    if localized_catalog is _DEFAULT_LOCALIZED:
        localized_catalog = LocalizedCatalog.from_env(
            Path(gettempdir()) / "numerology-localized-v1.sqlite3"
        )

    def modern_pair(visit):
        return visit.lang == "ru" and patterns_catalog is not None

    def pair_consent_keys(visit):
        return _keyboard([
            [_button("✓ Есть согласие / вымышленная дата", f"pair:{visit.nonce}:consent")],
            [_button("↩️ Отменить", "menu:home")],
        ])

    def journal_keys(visit, rows=(), *, portal=False):
        lang = visit.lang
        local = JOURNAL[lang]
        rest = []
        if visit.profile:
            rest.append([_button(NAV_LABELS[lang][4], f"num:{visit.nonce}:download")])
            rest.append([_button(local.back, f"mag:{visit.nonce}:back")])
        return _keyboard([*rows, *(portal_row(lang, url) if portal else []), *rest])

    # An on-demand link only; never sends birth dates, observations or
    # authentication tokens to the browser. Only the configured suite origin.
    def cycle_portal_rows(lang):
        if portal_bridge is None:
            return []
        labels = {"ru": "Календарь и наблюдения", "uk": "Календар і спостереження", "en": "Calendar and observations"}
        return [[InlineKeyboardButton(text=labels[lang], url=portal_bridge.origin + "/cabinet/cycles")]]

    async def behavior_card(emit, visit):
        local, state = JOURNAL[visit.lang], visit.journal
        marker = f"mag:{visit.nonce}:"
        if state.blocker is None:
            state.view = "block"
            text = f"{local.behavior} · 1/3\n\n{local.situation}"
            rows = [[_button(label, marker + f"block{i}")] for i, label in enumerate(local.blockers)]
        elif state.act is None:
            state.view = "act"
            text = f"{local.behavior} · 2/3\n\n{local.past}"
            rows = [[_button(label, marker + f"act{i}")] for i, label in enumerate(local.actions)]
        else:
            state.view = "plan"
            plan, fact = local.plans[state.blocker]
            text = (f"{local.behavior} · 3/3\n\n{local.outcomes[state.act]}\n\n"
                    f"{local.plan}\n{plan}\n\n{local.evidence}\n{fact}\n\n{local.not_assessment}")
            if not visit.pair_mode and not visit.sample and not payments.settings.enabled:
                words = STEP_WORDS[visit.lang]
                text += "\n\n" + (words.in_pdf if visit.profile else words.add_date)
            rows = [[_button(local.changed, marker + "redo")]]
        await emit(text, reply_markup=journal_keys(visit, rows, portal=state.view == "plan"))

    async def begin_portrait(user_id: int, lang: str, profile: Profile, *, sample=False, flow_keyboard=False):
        previous = visits.get(user_id)
        visit = visits.put(user_id, lang, profile, sample=sample)
        if not sample and previous and previous.profile is None and not previous.pair_mode:
            visit.journal.carry_answers(previous.journal)
        visit.flow_keyboard = flow_keyboard
        visit.editorial = await catalog.get(profile.archetype, lang)
        return visit if visits.get(user_id) is visit else None

    @router.errors()
    async def report_error(error: ErrorEvent):
        logging.getLogger("numerology").warning("Update failed (%s)", type(error.exception).__name__)
        return True

    def permits(user_id: int | None) -> bool:
        return user_id is not None and (allowed is None or user_id in allowed)

    payments.attach(router, permits=permits)

    async def access(message: Message) -> bool:
        if not message.from_user or message.chat.id != message.from_user.id or not permits(message.from_user.id):
            await message.answer(CLOSED)
            return False
        return True

    async def accessible_query(query: CallbackQuery) -> bool:
        if (not isinstance(query.message, Message) or query.message.chat.type != "private"
                or query.message.chat.id != query.from_user.id or not permits(query.from_user.id)):
            await query.answer(CLOSED, show_alert=True)
            return False
        return True

    async def refresh_fallback(visit: Visit):
        if visit.editorial is not None or visit.profile is None:
            return
        number = visit.profile.archetype
        editorial = catalog.cached(number, visit.lang)
        if editorial is None and not visit.editorial_retry_used:
            visit.editorial_retry_used = True
            editorial = await catalog.get(number, visit.lang)
        if editorial is not None:
            visit.editorial = editorial

    async def send_pdf(message: Message, user_id: int, visit: Visit, *, pair=None, birth=None,
                       publication: PortraitReport | None = None):
        paid, amount = await payments.mode()
        if paid is None:
            await message.answer(MESSAGES[visit.lang]["unavailable"],
                                 reply_markup=payments.support_keyboard(visit.lang))
            return
        if not paid:
            await refresh_fallback(visit)
            if visits.get(user_id) is not visit:
                return
        first_step = visit.journal.first_step() if not paid and not visit.sample else None
        short_notice = None
        try:
            report = publication
            if report is None and (
                visit.lang == "ru" or (
                    localized_catalog is not None and visit.lang in localized_catalog.ready
                )
            ):
                try:
                    report = await load_report(
                        birth if birth is not None else visit.profile.birth,
                        knowledge_catalog, social_catalog, patterns_catalog=patterns_catalog,
                        locale=visit.lang, localized_catalog=localized_catalog,
                    )
                except LocalizationUnavailable:
                    # Only the same-language standard edition is allowed; no
                    # partially translated report or Russian text substitution.
                    if visit.lang == "ru":
                        raise
                if visits.get(user_id) is not visit:
                    return
            if report is not None:
                observations = tuple(zip(LABELS[visit.lang]["short"], visit.scores, strict=True)) if len(visit.scores) == 3 else ()
                data = await asyncio.to_thread(
                    report.render, portal_url=url, sample=visit.sample,
                    observations=observations,
                    first_step=first_step.cards(visit.lang) if first_step else (),
                    pair=pair,
                )
            else:
                short_notice = SHORT_NOTICE[visit.lang]
                data = await asyncio.to_thread(render_pdf, visit.profile, visit.lang, visit.scores,
                                               sample=visit.sample, portal_url=url, editorial=visit.editorial,
                                               first_step=first_step)
        except Exception:
            if metrics:
                metrics.pdf_failed += 1
            raise
        if visits.get(user_id) is not visit:
            return
        if paid:
            if short_notice:
                await message.answer(short_notice)
            await payments.offer(message, visit, amount, data)
        else:
            try:
                caption = "\n\n".join(part for part in (
                    short_notice, cta.INVITE[visit.lang] if url else None,
                    cta.SEPARATE[visit.lang] if url else None,
                ) if part)
                await message.answer_document(
                    BufferedInputFile(data, filename="Numerology-portrait.pdf"),
                    caption=caption or None,
                    reply_markup=_keyboard(portal_row(visit.lang, url)) if url else None,
                )
            except Exception:
                if metrics:
                    metrics.pdf_failed += 1
                raise
            if metrics:
                metrics.pdf_delivered += 1

    async def show_home(message: Message, lang: str, visit: Visit | None):
        if visit is not None:
            visit.flow_keyboard = False
        await message.answer(menu_text(lang), reply_markup=menu_keys(lang, advice=daily is not None, news=news is not None, notifications=portal_bridge is not None))

    async def enter_flow(message: Message, visit: Visit):
        if not visit.flow_keyboard:
            visit.flow_keyboard = True
            await message.answer(NAV_HINT[visit.lang], reply_markup=bottom_keys(visit.lang))

    async def begin_pair(user_id: int, lang: str, message: Message):
        state = visits.put(user_id, lang)
        state.pair_mode = state.flow_keyboard = True
        await message.answer(COPY[lang]["first"], reply_markup=bottom_keys(lang))

    async def clear_old_menu(message: Message):
        markup = message.reply_markup
        if not markup:
            return
        old = {button.callback_data for row in markup.inline_keyboard for button in row}
        # Only migrate the old multi-section dashboard, never erase PDF,
        # checkout, text-topic or other contextual actions on old result cards.
        if len(old.intersection({"menu:create", "menu:pair", "menu:practice", "menu:help"})) >= 2:
            with suppress(TelegramBadRequest):
                await message.edit_reply_markup(reply_markup=None)

    async def switch_language(message: Message, user_id: int, lang: str):
        await show_home(message, lang, visits.put(user_id, lang))

    def bridge_locale(message):
        visit = visits.get(message.from_user.id)
        lang = visit.lang if visit else (message.from_user.language_code or "en").lower().split("-",1)[0]
        return lang if lang in BRIDGE_WORDS else "en"

    async def open_linked_portal(message, lang):
        if portal_bridge is None:
            return False
        words = BRIDGE_WORDS[lang]
        ticket = await portal_bridge.issue(message.from_user.id)
        if ticket:
            await message.answer(words[3], reply_markup=_keyboard([[InlineKeyboardButton(text=words[2], url=ticket)]]),
                                 link_preview_options=LinkPreviewOptions(is_disabled=True))
        else:
            await message.answer(words[4], reply_markup=_keyboard([[InlineKeyboardButton(text=words[2], url=portal_bridge.origin+"/telegram")]]),
                                 link_preview_options=LinkPreviewOptions(is_disabled=True))
        return True

    year_words = {
        "ru": ("Тема года и 12 месяцев. Карточка для Stories без полного дня рождения.",
               "Рассчитать на сайте", "Карточка по текущему расчёту", "Сначала открой личный расчёт."),
        "uk": ("Тема року й 12 місяців. Картка для Stories без повної дати народження.",
               "Розрахувати на сайті", "Картка за поточним розрахунком", "Спочатку відкрий особистий розрахунок."),
        "en": ("Yearly theme and 12 months. A Stories card without a full birth date.",
               "Calculate on the website", "Card from current reading", "Open a personal reading first."),
    }

    def year_link(lang):
        if not url:
            return None
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc, "/year", f"lang={lang}&source=telegram", ""))

    async def show_year(message, user_id, lang):
        words = year_words[lang]
        visit = visits.get(user_id)
        rows = []
        if year_link(lang):
            rows.append([InlineKeyboardButton(text=words[1], url=year_link(lang))])
        if visit and visit.profile and not visit.sample and not visit.pair_mode:
            rows.append([_button(words[2], "annual:" + visit.nonce)])
        await message.answer(f"{YEAR_LABEL[lang]} {campaign_year()}\n\n{words[0]}",
                             reply_markup=_keyboard(rows) if rows else None)

    async def run_menu(message: Message, user_id: int, lang: str, action: str):
        current = visits.get(user_id)
        if action == "year":
            await show_year(message, user_id, lang)
            return
        if action in {"start", "language"}:
            visits.forget(user_id)
            await message.answer(WELCOME, reply_markup=languages())
            return
        if action == "pdf":
            if current and current.profile:
                await send_pdf(message, user_id, current)
            else:
                await message.answer(PDF_HINT[lang])
            return
        if current is None or (action == "home" and current.pair_mode):
            current = visits.put(user_id, lang)
        if action == "home":
            await show_home(message, lang, current)
        elif action == "pair":
            await begin_pair(user_id, lang, message)
        elif action == "help":
            await message.answer(help_text(lang, paid=payments.settings.enabled), reply_markup=help_keys(lang))
        elif action == "portal":
            if await open_linked_portal(message, lang):
                return
            copy = MENU_INTRO[lang][1]
            await message.answer(cta.INVITE[lang] if url else copy,
                                 reply_markup=_keyboard(portal_row(lang, url)) if url else None,
                                 link_preview_options=LinkPreviewOptions(is_disabled=True))
        elif action == "practice":
            await enter_flow(message, current)
            await behavior_card(message.answer, current)
        elif action == "example":
            sample = await begin_portrait(user_id, lang, calculate(EXAMPLE), sample=True,
                                          flow_keyboard=current.flow_keyboard)
            if sample is not None:
                await enter_flow(message, sample)
                await message.answer(_present(sample), reply_markup=actions(sample, url=url))
        elif action == "create":
            state = visits.put(user_id, lang)
            if current.profile is None and not current.pair_mode:
                state.journal.carry_answers(current.journal)
            state.flow_keyboard = True
            await message.answer(ui(lang, "ask"), reply_markup=bottom_keys(lang))

    async def show_recovery(query: CallbackQuery, visit: Visit | None, *, pair=False):
        lang = recovery_locale(query, visit)
        await query.answer()
        if not lang:
            # Retain recovery intent through the language picker.
            mode = "pair" if pair else "portrait"
            await query.message.answer(WELCOME, reply_markup=_keyboard([
                [_button(label, f"recover:{mode}:{key}")] for key, label in LANGUAGES.items()
            ]))
            return
        mode = "pair" if pair else "portrait"
        copy = RECOVERY[lang]
        await query.message.answer(copy[int(pair)], reply_markup=_keyboard([
            [_button(copy[2 + int(pair)], f"recover:{mode}:{lang}")],
        ]))

    @router.callback_query(F.data.startswith("recover:"))
    async def recover(query: CallbackQuery):
        if not await accessible_query(query):
            return
        _, _, target = query.data.partition(":")
        mode, _, lang = target.partition(":")
        await query.answer()
        if lang not in LANGUAGES:
            return
        if mode == "pair":
            await begin_pair(query.from_user.id, lang, query.message)
        elif mode == "portrait":
            await run_menu(query.message, query.from_user.id, lang, "create")

    @router.message(CommandStart(), F.chat.type == "private")
    async def start(message: Message):
        if await access(message):
            payload = (message.text or "").split(maxsplit=1)
            if len(payload)==2 and payload[1].startswith("pair_"):
                words = BRIDGE_WORDS[bridge_locale(message)]
                code = await portal_bridge.claim(payload[1][5:], message.from_user.id) if portal_bridge else None
                await message.answer(words[0].format(code) if code else words[1])
                return
            if len(payload) == 2 and payload[1] == "year":
                await show_year(message, message.from_user.id, bridge_locale(message))
                return
            visits.forget(message.from_user.id)
            await message.answer(WELCOME, reply_markup=languages())

    @router.message(Command("year"), F.chat.type == "private")
    async def year_command(message: Message):
        if await access(message):
            await show_year(message, message.from_user.id, bridge_locale(message))

    @router.callback_query(F.data.startswith("annual:"))
    async def annual_card(query: CallbackQuery):
        if not await accessible_query(query):
            return
        visit = visits.get(query.from_user.id)
        if (not visit or not visit.profile or visit.sample or visit.pair_mode
                or query.data != "annual:" + visit.nonce):
            lang = visit.lang if visit else "en"
            await query.answer(year_words[lang][3], show_alert=True)
            return
        await query.answer()
        year = campaign_year()
        birth = visit.profile.birth
        phase = phase_for(birth.day, birth.month, year)
        data = await asyncio.to_thread(story_card, visit.lang, year, phase)
        link = year_link(visit.lang)
        markup = _keyboard([[InlineKeyboardButton(text=year_words[visit.lang][1], url=link)]]) if link else None
        await query.message.answer_document(
            BufferedInputFile(data, f"Numerology-{year}-{phase}.png"),
            caption=f"{YEAR_LABEL[visit.lang]} {year} · {phase}\n{cycle.COPY[visit.lang][4]}",
            reply_markup=markup,
        )

    @router.message(Command("portal"), F.chat.type == "private")
    async def linked_portal(message: Message):
        if await access(message):
            lang=bridge_locale(message)
            if not await open_linked_portal(message,lang):
                await run_menu(message,message.from_user.id,lang,"portal")

    @router.message(F.chat.type == "private", F.text.in_(LANGUAGE_LOOKUP))
    async def select_language(message: Message):
        if await access(message):
            await switch_language(message, message.from_user.id, LANGUAGE_LOOKUP[message.text])

    @router.callback_query(F.data.startswith("language:"))
    async def set_language(query: CallbackQuery):
        if not await accessible_query(query):
            return
        lang = query.data.removeprefix("language:")
        await query.answer()
        if lang in LANGUAGES:
            # Retire the previous inline language picker when navigating from one.
            if query.message.reply_markup:
                with suppress(TelegramBadRequest):
                    await query.message.edit_reply_markup(reply_markup=None)
            await switch_language(query.message, query.from_user.id, lang)

    @router.callback_query(F.data.startswith("menu:"))
    async def menu_action(query: CallbackQuery):
        if not await accessible_query(query):
            return
        await query.answer()
        await clear_old_menu(query.message)
        name = query.data.removeprefix("menu:")
        if name in {"language", "start"}:
            await run_menu(query.message, query.from_user.id, "en", name)
            return
        visit = visits.get(query.from_user.id)
        lang = recovery_locale(query, visit)
        if not lang:
            await query.message.answer(WELCOME, reply_markup=languages())
            return
        await run_menu(query.message, query.from_user.id, lang, "home" if name == "back" else name)

    @router.message(Command("notifications"),F.chat.type=="private")
    @router.message(F.chat.type=="private",F.text.in_(notification_preferences.LABELS.values()))
    async def notifications_intro(message: Message):
        if await access(message):
            await notification_preferences.show(message,portal_bridge,message.from_user.id,bridge_locale(message),delivery=campaign_delivery)

    @router.callback_query(F.data.startswith("notifications:off:"))
    async def notifications_off(query: CallbackQuery):
        if not await accessible_query(query):
            return
        await query.answer()
        topic=query.data.removeprefix("notifications:off:")
        if topic not in ("news","reminders","all"):
            return
        visit=visits.get(query.from_user.id)
        lang=visit.lang if visit else (query.from_user.language_code or "en").lower().split("-",1)[0]
        await notification_preferences.show(query.message,portal_bridge,query.from_user.id,
                                            lang if lang in notification_preferences.COPY else "en",topic,delivery=campaign_delivery)

    @router.callback_query(F.data.startswith("notifications:delivery:"))
    async def notifications_delivery(query: CallbackQuery):
        if not await accessible_query(query):
            return
        await query.answer()
        action=query.data.removeprefix("notifications:delivery:")
        if action not in ("connect","disconnect") or not campaign_delivery:
            return
        visit=visits.get(query.from_user.id)
        lang=visit.lang if visit else (query.from_user.language_code or "en").lower().split("-",1)[0]
        await notification_preferences.show(query.message,portal_bridge,query.from_user.id,
                                            lang if lang in notification_preferences.COPY else "en",
                                            delivery=True,delivery_action=action)

    @router.message(Command("news"), F.chat.type == "private")
    @router.message(F.chat.type == "private", F.text.in_(news_client.LABELS.values()))
    async def news_intro(message: Message):
        if await access(message):
            await news_client.show_list(message,news,bridge_locale(message))

    @router.callback_query(F.data.startswith("news:"))
    async def news_callback(query: CallbackQuery):
        if not await accessible_query(query):
            return
        await query.answer()
        lang=bridge_locale(query.message) if query.message.from_user and query.message.from_user.id==query.from_user.id else (
            visits.get(query.from_user.id).lang if visits.get(query.from_user.id) else
            (query.from_user.language_code or "en").lower().split("-",1)[0]
        )
        lang=lang if lang in news_client.LANGS else "en"
        parts=query.data.split(":")
        action=parts[1]
        if action=="list" and len(parts)==3 and parts[2] in news_client.LANGS:
            await news_client.show_list(query.message,news,parts[2])
            return
        if not news or len(parts)<3 or not news_client.ID.fullmatch(parts[2]):
            await query.message.answer(news_client.COPY[lang]["unavailable"],parse_mode=None)
            return
        # All ids are bounded; no URL or path may be supplied by the callback.
        if not (action=="item" and len(parts)==3 or action=="media" and len(parts)==4
                or action in ("page","file","album") and len(parts)==5):
            return
        item=await news.detail(int(parts[2]))
        if item is None:
            await query.message.answer(news_client.COPY[lang]["unavailable"],parse_mode=None)
            return
        if action!="item" and (not news_client.REV.fullmatch(parts[3]) or parts[3]!=item["revision"]):
            await query.message.answer(news_client.COPY[lang]["changed"],parse_mode=None)
            return
        if action=="item":
            await news_client.show_page(query.message,news,item,lang)
        elif action=="media":
            await query.message.answer(news_client.COPY[lang]["media"],reply_markup=news_client.media_keyboard(item,lang),parse_mode=None)
        elif action=="file" and news_client.ID.fullmatch(parts[4]):
            media=next((x for x in item["media"] if x["id"]==int(parts[4])),None)
            if media:
                await news_client.send_file(query.message,news,item,media,lang)
        elif action in ("page","album") and len(parts[4])<=2 and parts[4].isascii() and parts[4].isdigit():
            if action=="page":
                await news_client.show_page(query.message,news,item,lang,int(parts[4]))
            else:
                await news_client.send_album(query.message,news,item,int(parts[4]),lang)

    @router.message(Command("daily"), F.chat.type == "private")
    @router.message(F.chat.type == "private", F.text.in_(advice_client.LABELS.values()))
    async def daily_intro(message: Message):
        if await access(message):
            if daily:
                await message.answer(advice_client.INTRO, reply_markup=advice_client.numbers())
            else:
                await message.answer("Совет дня пока недоступен / Daily practice is not available.")

    @router.message(Command("daily_on"), F.chat.type == "private")
    async def daily_on(message: Message):
        if not await access(message):
            return
        args=(message.text or "").split()
        if not daily or len(args) not in (4,5) or args[1] not in "123456789" or len(args[1])!=1:
            await message.answer("Подписка RU: /daily_on 8 08:00 Europe/Kyiv work,hobby — или /daily.")
            return
        topics=args[4].split(",") if len(args)==5 else list(ADVICE_DOMAINS)
        result=await daily.subscribe(message.from_user.id,int(args[1]),args[2],args[3],topics)
        await message.answer(advice_client.response_text(result))

    @router.message(Command("daily_off"), F.chat.type == "private")
    async def daily_off(message: Message):
        # An off request is accepted even if the closed pilot no longer allows this user.
        if message.from_user and message.chat.id==message.from_user.id:
            ok=await daily.unsubscribe(message.from_user.id) if daily else False
            await message.answer("Подписка удалена." if ok else "Не удалось подтвердить отписку. Повтори /daily_off или отвяжи Telegram в кабинете.")

    @router.callback_query(F.data.startswith("advice:"))
    async def daily_callback(query: CallbackQuery):
        if not await accessible_query(query):
            return
        await query.answer()
        if not daily:
            await query.message.answer("Совет дня пока недоступен.")
            return
        parts=query.data.split(":")
        action=parts[1]
        if action=="off" and len(parts)==2:
            ok=await daily.unsubscribe(query.from_user.id)
            await query.message.answer("Подписка удалена." if ok else "Не удалось подтвердить отписку. Повтори /daily_off.")
        elif action=="back" and len(parts)==2:
            await query.message.edit_text(advice_client.INTRO,reply_markup=advice_client.numbers())
        elif len(parts)>=3 and parts[2] in tuple(str(n) for n in range(1,10)):
            number=int(parts[2])
            if action=="number" and len(parts)==3:
                await query.message.edit_text("Выбери удобное время (Europe/Kyiv).",reply_markup=advice_client.hours(number))
            elif action=="confirm" and len(parts)==4 and parts[3] in ("08","12","18"):
                await query.message.edit_text(f"Число {number} · {parts[3]}:00 Киев · русский · все 7 тем. Один совет в день, без прогнозов.",
                                              reply_markup=advice_client.confirm(number,parts[3]))
            elif action=="on" and len(parts)==4 and parts[3] in ("08","12","18"):
                result=await daily.subscribe(query.from_user.id,number,parts[3]+":00","Europe/Kyiv",list(ADVICE_DOMAINS))
                await query.message.edit_text(advice_client.response_text(result))

    @router.message(Command("forget"), F.chat.type == "private")
    async def forget(message: Message):
        if await access(message):
            visit = visits.get(message.from_user.id)
            visits.forget(message.from_user.id)
            if daily and not await daily.unsubscribe(message.from_user.id):
                await message.answer("Подписку на советы не удалось удалить. Повтори /daily_off или отвяжи Telegram в кабинете.")
            await message.answer(ui(visit.lang, "forgot") if visit else WELCOME, reply_markup=languages())

    @router.callback_query(F.data.startswith("pair:"))
    async def pair_navigation(query: CallbackQuery):
        if not await accessible_query(query):
            return
        user_id = query.from_user.id
        visit = visits.get(user_id)
        _, marker, action = query.data.split(":", 2) if query.data.count(":") == 2 else ("", "", "")
        if not visit or not visit.pair_mode or marker != visit.nonce:
            await show_recovery(query, visit, pair=True)
            return
        if modern_pair(visit):
            if action == "consent" and len(visit.pair_dates) == 1 and visit.pair_result is None:
                await query.answer()
                visit.pair_consent = True
                await query.message.edit_text(COPY["ru"]["second"])
                return
            if not visit.pair_consent or visit.pair_result is None:
                await show_recovery(query, visit, pair=True)
                return
        elif len(visit.pair_dates) != 2:
            await show_recovery(query, visit, pair=True)
            return
        await query.answer()
        await enter_flow(query.message, visit)
        if action == "choose":
            await query.message.edit_text(COPY[visit.lang]["focus"], reply_markup=pair_keys(visit, url))
        elif action in {"pdf", "fullpdf"} and modern_pair(visit):
            # Only the first date belongs to the personal portrait. The second
            # date was already discarded after transient calculation and is
            # never included in either downloaded or paid artifact.
            if action == "fullpdf":
                await send_pdf(query.message, user_id, visit, pair=visit.pair_result,
                               birth=visit.pair_dates[0], publication=visit.pair_publication)
            else:
                data = await asyncio.to_thread(render_pair_pdf, visit.pair_result)
                if visits.get(user_id) is visit:
                    await query.message.answer_document(
                        BufferedInputFile(data, filename="Numerology-pair.pdf"),
                        caption="Символические темы для разговора, не прогноз или оценка отношений.",
                    )
        elif action in {"0", "1", "2"}:
            if modern_pair(visit):
                comparison = visit.pair_result
                row = comparison["pair_text"]
                deep = comparison.get("pair_depth")
                fields = (
                    (("Повод для разногласий", "conflict"), ("О чём договориться", "agreement")),
                    (("Семья", "family"), ("Дружба", "friendship")),
                    (("Деловое партнёрство", "work"), ("О чём договориться", "agreement")),
                )[int(action)]
                paragraphs = []
                for heading, key in fields:
                    block = f"{heading}\n{row[key]}"
                    if deep:
                        block += f"\nПример: {deep['examples'][key]}"
                    paragraphs.append(block)
                if deep:
                    paragraphs.append(f"Вопрос для разговора\n{deep['questions'][int(action)]}")
                details_text = "\n\n".join(paragraphs)
                a, b = comparison["first"]["number"], comparison["second"]["number"]
                text = (
                    f"{PAIR_ICONS[int(action)]} {COPY['ru']['focuses'][int(action)]}\n\n"
                    f"Числа {a} и {b} · {row['title']}\n\n"
                    f"{details_text}\n\n{COPY['ru']['pair_notice']}"
                )
            else:
                first, second = map(calculate, visit.pair_dates)
                text = pair_card(first, second, visit.lang, int(action))
            await query.message.edit_text(text, reply_markup=pair_keys(visit, url, result=True))

    @router.callback_query(F.data.startswith("mag:"))
    async def journal(query: CallbackQuery):
        if not await accessible_query(query):
            return
        message = query.message
        parts = query.data.split(":")
        visit = visits.get(query.from_user.id)
        if len(parts) != 3 or not visit or parts[1] != visit.nonce:
            if visit and visit.profile:
                await show_recovery(query, visit)
            else:
                lang = recovery_locale(query, visit)
                await query.answer()
                if lang:
                    await show_home(message, lang, visit)
                else:
                    await message.answer(WELCOME, reply_markup=languages())
            return
        await query.answer()
        action = parts[2]
        local = JOURNAL[visit.lang]
        marker = f"mag:{visit.nonce}:"
        popup = visit.journal
        if action == "back":
            if visit.profile:
                await message.edit_text(_present(visit), reply_markup=actions(visit, url=url))
            else:
                await show_home(message, visit.lang, visit)
            return
        await enter_flow(message, visit)
        if action in {"behavior", "redo", "block0", "block1", "block2", "act0", "act1", "act2", "act3"}:
            if action == "redo":
                popup.blocker = popup.act = None
            elif action.startswith("block"):
                if popup.view != "block":
                    return
                popup.blocker, popup.act = int(action[-1]), None
            elif action.startswith("act"):
                if popup.view != "act" or popup.blocker is None:
                    return
                popup.act = int(action[-1])
            await behavior_card(message.edit_text, visit)
            return
        if not visit.profile:
            return
        if action in {"story", "scene", "pick0", "pick1", "pick2"}:
            if popup.guide is None:
                popup.guide = await guides.get(visit.profile.archetype, visit.lang)
            if visits.get(query.from_user.id) is not visit:
                return
            guide = popup.guide
            if guide is None:
                await message.edit_text(local.unavailable, reply_markup=journal_keys(visit))
                return
            if action == "story":
                info = guide.story
                popup.view = "story"
                await message.edit_text(
                    f"{local.story} · {visit.profile.archetype}\n\n{info.name} · {info.dob_display}\n\n"
                    f"{info.hook}\n\n{info.body}\n\n{info.question}\n\n{local.story_disclaimer}",
                    reply_markup=journal_keys(visit, [
                        [InlineKeyboardButton(text=info.source_label, url=info.source_url)],
                        [_button(local.scene, marker + "scene")],
                    ]),
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                )
            elif action == "scene":
                popup.view = "scene"
                await message.edit_text(
                    f"{local.scene}\n\n{guide.scene.question}\n\n{local.dilemma_disclaimer}",
                    reply_markup=journal_keys(visit, [
                        [_button(choice.label, marker + f"pick{i}")] for i, choice in enumerate(guide.scene.choices)
                    ]),
                )
            elif popup.view == "scene":
                popup.view = "feedback"
                choice = guide.scene.choices[int(action[-1])]
                await message.edit_text(
                    f"{local.after}\n\n{choice.label}\n{choice.feedback}\n\n"
                    f"{local.practice}: {guide.scene.skill}\n{guide.scene.if_then}\n\n"
                    f"{local.evidence}: {guide.scene.observe}",
                    reply_markup=journal_keys(visit, [
                        [_button(local.behavior, marker + "behavior")],
                        [_button(local.changed, marker + "scene")],
                    ]),
                )
            return
        if action == "year":
            popup.view = "year"
            words = cycle.COPY[visit.lang]
            year, sums = cycle.personal_year(visit.profile.birth)
            phase = sums[-1]
            popup.year = (year, phase)
            birth = visit.profile.birth
            formula = f"{birth.day} + {birth.month} + {year} = " + " → ".join(map(str, sums))
            await message.edit_text(
                f"{local.year} · {year}\n\n{phase:02d} · {words[5][phase-1]}\n{words[6][phase-1]}\n\n"
                f"{formula}\n{words[3]}\n\n{words[4]}",
                reply_markup=journal_keys(visit, [
                    [_button(local.image, marker + "wheel")],
                    [_button({"ru": "Число сегодня", "uk": "Число сьогодні", "en": "Today's number"}[visit.lang],
                             marker + "calendar")],
                    *cycle_portal_rows(visit.lang),
                ]),
            )
        elif action == "calendar":
            # Only on explicit request within an active reading. No scheduler,
            # broadcast, reminder permission or personal-data handoff.
            popup.view = "calendar"
            period = datetime.now(UTC).date()
            year, month, day = cycle.calendar_cycles(visit.profile.birth, period)
            copy = {
                "ru": ("Символические числа · UTC", "Год", "Месяц", "День",
                       "Числа месяца и дня — только арифметика, без отдельной трактовки. Что ты сам заметил сегодня?",
                       "Источник формулы", "К теме года"),
                "uk": ("Символічні числа · UTC", "Рік", "Місяць", "День",
                       "Числа місяця й дня — лише арифметика, без окремого тлумачення. Що ти сам помітив сьогодні?",
                       "Джерело формули", "До теми року"),
                "en": ("Symbolic numbers · UTC", "Year", "Month", "Day",
                       "The month and day have arithmetic only, not separate interpretations. What did you notice today?",
                       "Calculation source", "Back to the year"),
            }[visit.lang]
            await message.edit_text(
                f"{copy[0]} · {period.isoformat()}\n\n"
                f"{copy[1]}: {year[-1]}\n{copy[2]}: {year[-1]} + {period.month} = "
                + " → ".join(map(str, month))
                + f"\n{copy[3]}: {month[-1]} + {period.day} = "
                + " → ".join(map(str, day))
                + f"\n\n{copy[4]}\n{cycle.COPY[visit.lang][4]}",
                reply_markup=journal_keys(visit, [
                    [_button(copy[6], marker + "year")],
                    [InlineKeyboardButton(text=copy[5], url=cycle.CALENDAR_METHOD_SOURCE)],
                    *cycle_portal_rows(visit.lang),
                ]),
            )
        elif action == "wheel" and popup.view == "year" and popup.year is not None:
            year, phase = popup.year
            try:
                graphic = await asyncio.to_thread(cycle_preview, visit.lang, year, phase)
            except (OSError, ValueError):
                await message.answer(local.image_error)
                return
            if visits.get(query.from_user.id) is visit:
                await message.answer_photo(BufferedInputFile(graphic, "GENESIS-cycle.png"),
                                           caption=f"{local.year} · {year} · {phase}\n{cycle.COPY[visit.lang][4]}")

    @router.callback_query(F.data.startswith("num:"))
    async def navigate(query: CallbackQuery):
        if not await accessible_query(query):
            return
        message = query.message
        parts = query.data.split(":")
        visit = visits.get(query.from_user.id)
        if len(parts) < 3 or not visit or not visit.profile or parts[1] != visit.nonce:
            await show_recovery(query, visit)
            return
        action = parts[2]
        await query.answer()
        if action not in {"download", "reset"}:
            await enter_flow(message, visit)
        if action == "download":
            await send_pdf(message, query.from_user.id, visit)
        elif action in {"brief", "details"}:
            await refresh_fallback(visit)
            if visits.get(query.from_user.id) is not visit:
                return
            expanded = action == "details"
            await message.edit_text(details(visit.profile, visit.lang, editorial=visit.editorial)
                                    if expanded else _present(visit),
                                    reply_markup=actions(visit, expanded=expanded, url=url))
        elif action == "topics":
            local = COPY[visit.lang]
            await message.edit_text(f"🗂 {local['topics']}\n\n{local['prompt']}",
                                    reply_markup=topic_keys(visit))
        elif action in {"topic0", "topic1", "topic2", "topic3", "topic4"}:
            await message.edit_text(topic_card(visit.profile, visit.lang, int(action[-1])),
                                    reply_markup=topic_navigation(visit))
        elif action == "observe":
            await _question(message, visit, url)
        elif action == "answer" and len(parts) == 5:
            i = len(visit.scores)
            if i < 3 and parts[3] == str(i) and parts[4] in {"1", "2", "3", "4", "5"}:
                visit.scores += (int(parts[4]),)
                await _question(message, visit, url)
        elif action == "reset":
            await run_menu(message, query.from_user.id, visit.lang, "create")

    @router.message(F.chat.type == "private", F.text.in_(NAV_LOOKUP.keys() | PORTAL_LABELS))
    async def bottom_action(message: Message):
        if not await access(message):
            return
        user_id = message.from_user.id
        current = visits.get(user_id)
        if message.text in PORTAL_LABELS:
            locale = (message.from_user.language_code or "").lower().replace("_", "-").split("-", 1)[0]
            label_lang, action = (locale if locale in LANGUAGES else "en"), "portal"
        else:
            label_lang, action = NAV_LOOKUP[message.text]
        await run_menu(message, user_id, current.lang if current else label_lang, action)

    @router.message(F.chat.type == "private", F.text)
    async def date_input(message: Message):
        if not await access(message):
            return
        user_id = message.from_user.id
        current = visits.get(user_id)
        if not current:
            await message.answer(WELCOME, reply_markup=languages())
            return
        try:
            birth = parse_birth_date(message.text, today=today())
        except ValueError:
            await message.answer(ui(current.lang, "bad_date"))
            return
        if current.pair_mode:
            local = COPY[current.lang]
            if len(current.pair_dates) == 0:
                current.pair_dates = (birth,)
                if modern_pair(current):
                    await message.answer(PAIR_CONSENT, reply_markup=pair_consent_keys(current))
                else:
                    await message.answer(local["second"], reply_markup=bottom_keys(current.lang))
            elif modern_pair(current):
                if not current.pair_consent:
                    await message.answer(PAIR_CONSENT, reply_markup=pair_consent_keys(current))
                    return
                if current.pair_result is None:
                    publication = await load_report(
                        current.pair_dates[0], knowledge_catalog, social_catalog,
                        patterns_catalog=patterns_catalog,
                    )
                    depth, _ = await pair_depth_catalog.get() if pair_depth_catalog else (None, None)
                    if visits.get(user_id) is not current:
                        return
                    comparison = calculate_comparison(
                        current.pair_dates[0], birth, publication.rows,
                        publication.patterns["pairs"], depth,
                    )
                    # Preserve only derived, number-keyed data in the session;
                    # the parsed second date is never retained on Visit or disk.
                    for person in ("first", "second"):
                        comparison[person].pop("birth", None)
                    current.pair_result = comparison
                    current.pair_publication = publication
                await message.answer(local["focus"], reply_markup=pair_keys(current, url))
            else:
                if len(current.pair_dates) == 1:
                    current.pair_dates += (birth,)
                await message.answer(local["focus"], reply_markup=pair_keys(current, url))
            return
        visit = await begin_portrait(user_id, current.lang, calculate(birth), flow_keyboard=current.flow_keyboard)
        if visit is None:
            return
        await enter_flow(message, visit)
        await message.answer(_present(visit), reply_markup=actions(visit, url=url))
    return router
