"""A three-language private chat flow; no persistent birth date or answers."""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram import F, Router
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

from numerology_bot import cta, cycle
from numerology_bot.cycle_image import preview as cycle_preview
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
from numerology_bot.guide_catalog import Guide, GuideCatalog
from numerology_bot.i18n import LANGUAGES, ui
from numerology_bot.magazine import COPY as JOURNAL
from numerology_bot.monitoring import Metrics
from numerology_bot.observations import LABELS
from numerology_bot.pdf_report import render_pdf
from numerology_bot.report import details, summary
from numerology_bot.stars_flow import MESSAGES, StarsPDF

WELCOME = "🧬 GENESIS\n\nОбери мову · Выбери язык · Choose a language"
CLOSED = "Пілот закритий · Пилот закрыт · Private pilot"
EXAMPLE = date(1992, 9, 14)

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
    editorial: Editorial | None = None
    journal: Journal = field(default_factory=Journal)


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


def languages():
    return _keyboard([[_button(label, f"language:{key}")] for key, label in LANGUAGES.items()])


def menu_keys(lang, url=None):
    return _keyboard([
        [_button(NAV_LABELS[lang][2], "menu:create")],
        [_button(NAV_LABELS[lang][7], "menu:pair")],
        [_button(NAV_LABELS[lang][3], "menu:example")],
        [_button(JOURNAL[lang].behavior, "menu:practice")],
        [_button(NAV_LABELS[lang][5], "menu:help"),
         _button(NAV_LABELS[lang][6], "menu:language")],
        *portal_row(lang, url),
    ])


def bottom_keys(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=NAV_LABELS[lang][1])]],
        resize_keyboard=True,
        is_persistent=True,
    )


def menu_text(lang: str) -> str:
    return f"🧬 {ui(lang, 'menu')}\n\n{COPY[lang]['welcome']}\n\n{ui(lang, 'notice')}"


def help_text(lang: str, *, paid: bool = False) -> str:
    result = ui(lang, "guide") + "\n\n" + ui(lang, "notice")
    return result + "\n\n" + MESSAGES[lang]["retention"] if paid else result


def help_keys(lang: str) -> InlineKeyboardMarkup:
    return _keyboard([[
        _button(NAV_LABELS[lang][3], "menu:example"),
        _button(NAV_LABELS[lang][1], "menu:back"),
    ]])


def prompt_keys(lang):
    return _keyboard([[_button(NAV_LABELS[lang][1], "menu:back")]])


def portal_row(lang: str, url: str | None) -> list:
    return [[InlineKeyboardButton(text="🧬 GENESIS · " + cta.BUTTON[lang], url=url)]] if url else []


def pair_keys(visit: Visit, url: str | None, *, result=False) -> InlineKeyboardMarkup:
    local = COPY[visit.lang]
    marker = f"pair:{visit.nonce}:"
    if result:
        return _keyboard([
            [_button("🗂 " + local["choose"], marker + "choose")],
            [_button("🔄 " + local["restart"], "menu:pair")],
            [_button(NAV_LABELS[visit.lang][1], "menu:back")],
            *portal_row(visit.lang, url),
        ])
    return _keyboard([
        *[[_button(f"{icon} {label}", marker + str(i))]
          for i, (icon, label) in enumerate(zip(PAIR_ICONS, local["focuses"], strict=True))],
        [_button(NAV_LABELS[visit.lang][1], "menu:back")],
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
        [_button(local.behavior, marker + "behavior")],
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
                 guide_catalog: GuideCatalog | None = None) -> Router:
    url = portal_link(portal_url)
    router = Router(name="numerology")
    payments = stars or StarsPDF(metrics=metrics)
    catalog = editorial_catalog or EditorialCatalog()
    guides = guide_catalog or GuideCatalog()

    def journal_keys(visit, rows=(), *, portal=False):
        lang = visit.lang
        local = JOURNAL[lang]
        rest = []
        if visit.profile:
            rest.append([_button(NAV_LABELS[lang][4], f"num:{visit.nonce}:download")])
        rest.append([_button(local.back if visit.profile else ui(lang, "back"), f"mag:{visit.nonce}:back")])
        return _keyboard([*rows, *(portal_row(lang, url) if portal else []), *rest])

    async def behavior_card(message, visit):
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
            rows = [[_button(local.changed, marker + "redo")]]
        await message.edit_text(text, reply_markup=journal_keys(visit, rows, portal=state.view == "plan"))

    async def begin_portrait(user_id: int, lang: str, profile: Profile, *, sample=False):
        visit = visits.put(user_id, lang, profile, sample=sample)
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
        if not message.from_user or not permits(message.from_user.id):
            await message.answer(CLOSED)
            return False
        return True

    async def accessible_query(query: CallbackQuery) -> bool:
        if (not isinstance(query.message, Message) or query.message.chat.type != "private"
                or query.message.chat.id != query.from_user.id or not permits(query.from_user.id)):
            await query.answer(CLOSED, show_alert=True)
            return False
        return True

    async def send_pdf(message: Message, user_id: int, visit: Visit):
        paid, amount = await payments.mode()
        if paid is None:
            await message.answer(MESSAGES[visit.lang]["unavailable"],
                                 reply_markup=payments.support_keyboard(visit.lang))
            return
        try:
            data = await asyncio.to_thread(render_pdf, visit.profile, visit.lang, visit.scores,
                                           sample=visit.sample, portal_url=url, editorial=visit.editorial)
        except Exception:
            if metrics:
                metrics.pdf_failed += 1
            raise
        if visits.get(user_id) is not visit:
            return
        if paid:
            await payments.offer(message, visit, amount, data)
        else:
            try:
                await message.answer_document(
                    BufferedInputFile(data, filename="GENESIS-portrait.pdf"),
                    caption=cta.INVITE[visit.lang] + "\n\n" + cta.SEPARATE[visit.lang] if url else None,
                    reply_markup=_keyboard(portal_row(visit.lang, url)) if url else None,
                )
            except Exception:
                if metrics:
                    metrics.pdf_failed += 1
                raise
            if metrics:
                metrics.pdf_delivered += 1

    async def show_home(message: Message, lang: str):
        await message.answer(menu_text(lang), reply_markup=menu_keys(lang, url))

    async def begin_pair(user_id, lang, emit):
        state = visits.put(user_id, lang)
        state.pair_mode = True
        await emit(COPY[lang]["first"], reply_markup=_keyboard([[
            _button(NAV_LABELS[lang][1], "menu:back"),
        ]]))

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
            await begin_pair(query.from_user.id, lang, query.message.answer)
        elif mode == "portrait":
            visits.put(query.from_user.id, lang)
            await query.message.answer(ui(lang, "ask"), reply_markup=bottom_keys(lang))

    @router.message(CommandStart(), F.chat.type == "private")
    async def start(message: Message):
        if await access(message):
            visits.forget(message.from_user.id)
            await message.answer(WELCOME, reply_markup=languages())

    @router.callback_query(F.data.startswith("language:"))
    async def set_language(query: CallbackQuery):
        if not await accessible_query(query):
            return
        lang = query.data.removeprefix("language:")
        if lang not in LANGUAGES:
            await query.answer()
            return
        visits.put(query.from_user.id, lang)
        await query.answer()
        await query.message.edit_text(menu_text(lang), reply_markup=menu_keys(lang, url))
        await query.message.answer(NAV_HINT[lang], reply_markup=bottom_keys(lang))

    @router.callback_query(F.data.startswith("menu:"))
    async def menu_action(query: CallbackQuery):
        if not await accessible_query(query):
            return
        await query.answer()
        visit = visits.get(query.from_user.id)
        action = query.data.removeprefix("menu:")
        if action == "language":
            visits.forget(query.from_user.id)
            await query.message.edit_text(WELCOME, reply_markup=languages())
            return
        if not visit:
            lang = recovery_locale(query, None)
            if not lang:
                await query.message.edit_text(WELCOME, reply_markup=languages())
                return
            visit = visits.put(query.from_user.id, lang)
        if action == "practice":
            await behavior_card(query.message, visit)
        elif action == "help":
            await query.message.edit_text(help_text(visit.lang, paid=payments.settings.enabled), reply_markup=help_keys(visit.lang))
        elif action == "back":
            if visit.pair_mode:
                visits.put(query.from_user.id, visit.lang)
            await query.message.edit_text(menu_text(visit.lang), reply_markup=menu_keys(visit.lang, url))
        elif action == "pair":
            await begin_pair(query.from_user.id, visit.lang, query.message.edit_text)
        elif action == "example":
            sample = await begin_portrait(query.from_user.id, visit.lang, calculate(EXAMPLE), sample=True)
            if sample is None:
                return
            await query.message.edit_text(_present(sample), reply_markup=actions(sample, url=url))
        elif action == "create":
            visits.put(query.from_user.id, visit.lang)
            await query.message.edit_text(ui(visit.lang, "ask"), reply_markup=prompt_keys(visit.lang))

    @router.message(Command("forget"), F.chat.type == "private")
    async def forget(message: Message):
        if await access(message):
            visit = visits.get(message.from_user.id)
            visits.forget(message.from_user.id)
            await message.answer(ui(visit.lang, "forgot") if visit else WELCOME, reply_markup=languages())

    @router.callback_query(F.data.startswith("pair:"))
    async def pair_navigation(query: CallbackQuery):
        if not await accessible_query(query):
            return
        visit = visits.get(query.from_user.id)
        _, marker, action = query.data.split(":", 2) if query.data.count(":") == 2 else ("", "", "")
        if not visit or not visit.pair_mode or len(visit.pair_dates) != 2 or marker != visit.nonce:
            await show_recovery(query, visit, pair=True)
            return
        await query.answer()
        if action == "choose":
            await query.message.edit_text(COPY[visit.lang]["focus"], reply_markup=pair_keys(visit, url))
        elif action in {"0", "1", "2"}:
            first, second = map(calculate, visit.pair_dates)
            await query.message.edit_text(pair_card(first, second, visit.lang, int(action)),
                                          reply_markup=pair_keys(visit, url, result=True))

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
                await message.edit_text(menu_text(lang) if lang else WELCOME,
                                        reply_markup=menu_keys(lang, url) if lang else languages())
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
                await message.edit_text(menu_text(visit.lang), reply_markup=menu_keys(visit.lang, url))
            return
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
            await behavior_card(message, visit)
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
                reply_markup=journal_keys(visit, [[_button(local.image, marker + "wheel")]]),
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
        if action == "download":
            await send_pdf(message, query.from_user.id, visit)
        elif action in {"brief", "details"}:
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
            visits.put(query.from_user.id, visit.lang)
            await message.edit_text(ui(visit.lang, "ask"), reply_markup=prompt_keys(visit.lang))

    @router.message(F.chat.type == "private", F.text.in_(NAV_LOOKUP))
    async def bottom_action(message: Message):
        if not await access(message):
            return
        user_id = message.from_user.id
        label_lang, action = NAV_LOOKUP[message.text]
        current = visits.get(user_id)
        lang = current.lang if current else label_lang
        if action in {"start", "language"}:
            if action == "start":
                visits.forget(user_id)
            await message.answer(WELCOME, reply_markup=languages())
            return
        if action == "pdf":
            if current and current.profile:
                await send_pdf(message, user_id, current)
            else:
                await message.answer(PDF_HINT[lang])
            return
        if not current:
            visits.put(user_id, lang)
        if action == "home":
            if current and current.pair_mode:
                visits.put(user_id, lang)
            await show_home(message, lang)
        elif action == "pair":
            await begin_pair(user_id, lang, message.answer)
        elif action == "help":
            await message.answer(help_text(lang, paid=payments.settings.enabled), reply_markup=help_keys(lang))
        elif action == "example":
            sample = await begin_portrait(user_id, lang, calculate(EXAMPLE), sample=True)
            if sample is None:
                return
            await message.answer(_present(sample), reply_markup=actions(sample, url=url))
        elif action == "create":
            visits.put(user_id, lang)
            await message.answer(ui(lang, "ask"), reply_markup=prompt_keys(lang))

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
                await message.answer(local["second"], reply_markup=_keyboard([[
                    _button(NAV_LABELS[current.lang][1], "menu:back"),
                ]]))
            else:
                if len(current.pair_dates) == 1:
                    current.pair_dates += (birth,)
                await message.answer(local["focus"], reply_markup=pair_keys(current, url))
            return
        visit = await begin_portrait(user_id, current.lang, calculate(birth))
        if visit is None:
            return
        await message.answer(_present(visit), reply_markup=actions(visit, url=url))
    return router
