"""A three-language private chat flow; no persistent birth date or answers."""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass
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
    Message,
)

from numerology_bot.engine import Profile, calculate, parse_birth_date
from numerology_bot.i18n import LANGUAGES, ui
from numerology_bot.observations import LABELS
from numerology_bot.pdf_report import render_pdf
from numerology_bot.report import details, summary

WELCOME = "◈ NUMEROLOGY\n\nОбери мову · Выбери язык · Choose a language"
CLOSED = "Пілот закритий · Пилот закрыт · Private pilot"
EXAMPLE = date(1992, 9, 14)


@dataclass(slots=True)
class Visit:
    nonce: str
    expiry: float
    lang: str
    profile: Profile | None = None
    scores: tuple[int, ...] = ()
    sample: bool = False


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


def menu_keys(lang):
    return _keyboard([
        [_button("✦ " + ui(lang, "create"), "menu:create")],
        [_button(ui(lang, "help"), "menu:help"), _button(ui(lang, "language"), "menu:language")],
    ])


def actions(visit: Visit, *, expanded: bool = False):
    def button(label: str, command: str):
        return _button(label, f"num:{visit.nonce}:{command}")

    rows = [
        [button(ui(visit.lang, "brief" if expanded else "details"), "brief" if expanded else "details"),
         button(ui(visit.lang, "pdf"), "download")],
        [button(ui(visit.lang, "new"), "reset")],
    ]
    if expanded:
        rows.insert(1, [button(LABELS[visit.lang]["button"], "observe")])
    return _keyboard(rows)


def today():
    return datetime.now(ZoneInfo("Europe/Kyiv")).date()


def _present(visit):
    title = ui(visit.lang, "example") + "\n\n" if visit.sample else ""
    return title + summary(visit.profile, visit.lang)


async def _question(message, visit):
    localized = LABELS[visit.lang]
    i = len(visit.scores)
    if i >= 3:
        choices = "\n".join(f"{label}: {value}/5" for label, value in zip(localized["short"], visit.scores, strict=True))
        await message.edit_text(f"{localized['title']}\n\n{choices}\n\n{localized['done']}",
                                reply_markup=actions(visit, expanded=True))
        return
    await message.edit_text(
        f"{localized['title']} · {i+1}/3\n\n{localized['intro']}:\n{localized['items'][i]}\n\n{localized['scale']}",
        reply_markup=_keyboard([
            [_button(str(value), f"num:{visit.nonce}:answer:{i}:{value}") for value in range(1, 6)],
            [_button(ui(visit.lang, "back"), f"num:{visit.nonce}:details")],
        ]),
    )


def build_router(allowed: frozenset[int] | None, visits: Visits) -> Router:
    router = Router(name="numerology")

    @router.errors()
    async def report_error(error: ErrorEvent):
        logging.getLogger("numerology").warning("Update failed (%s)", type(error.exception).__name__)
        return True

    def permits(user_id: int | None) -> bool:
        return user_id is not None and (allowed is None or user_id in allowed)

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
        await query.message.edit_text(f"◈ {ui(lang, 'menu')}\n\n{ui(lang, 'intro')}", reply_markup=menu_keys(lang))

    @router.callback_query(F.data.startswith("menu:"))
    async def menu_action(query: CallbackQuery):
        if not await accessible_query(query):
            return
        await query.answer()
        visit = visits.get(query.from_user.id)
        action = query.data.removeprefix("menu:")
        if not visit or action == "language":
            visits.forget(query.from_user.id)
            await query.message.edit_text(WELCOME, reply_markup=languages())
        elif action == "help":
            await query.message.edit_text(ui(visit.lang, "guide") + "\n\n" + ui(visit.lang, "notice"),
                                          reply_markup=_keyboard([[
                                              _button(ui(visit.lang, "example"), "menu:example"),
                                              _button(ui(visit.lang, "back"), "menu:back"),
                                          ]]))
        elif action == "back":
            lang = visit.lang
            await query.message.edit_text(f"◈ {ui(lang, 'menu')}\n\n{ui(lang, 'intro')}", reply_markup=menu_keys(lang))
        elif action == "example":
            sample = visits.put(query.from_user.id, visit.lang, calculate(EXAMPLE), sample=True)
            await query.message.edit_text(_present(sample), reply_markup=actions(sample))
        elif action == "create":
            visits.put(query.from_user.id, visit.lang)
            await query.message.edit_text(ui(visit.lang, "ask"))

    @router.message(Command("forget"), F.chat.type == "private")
    async def forget(message: Message):
        if await access(message):
            visit = visits.get(message.from_user.id)
            visits.forget(message.from_user.id)
            await message.answer(ui(visit.lang, "forgot") if visit else WELCOME, reply_markup=languages())

    @router.callback_query(F.data.startswith("num:"))
    async def navigate(query: CallbackQuery):
        if not await accessible_query(query):
            return
        message = query.message
        parts = query.data.split(":")
        visit = visits.get(query.from_user.id)
        if len(parts) < 3 or not visit or not visit.profile or parts[1] != visit.nonce:
            await query.answer(ui(visit.lang if visit else "en", "closed"), show_alert=True)
            return
        action = parts[2]
        await query.answer()
        if action == "download":
            data = await asyncio.to_thread(render_pdf, visit.profile, visit.lang, visit.scores, sample=visit.sample)
            if visits.get(query.from_user.id) is not visit:
                return
            await message.answer_document(BufferedInputFile(data, filename="Numerology-portrait.pdf"))
        elif action in {"brief", "details"}:
            expanded = action == "details"
            await message.edit_text(details(visit.profile, visit.lang) if expanded else _present(visit),
                                    reply_markup=actions(visit, expanded=expanded))
        elif action == "observe":
            await _question(message, visit)
        elif action == "answer" and len(parts) == 5:
            i = len(visit.scores)
            if i < 3 and parts[3] == str(i) and parts[4] in {"1", "2", "3", "4", "5"}:
                visit.scores += (int(parts[4]),)
                await _question(message, visit)
        elif action == "reset":
            visits.put(query.from_user.id, visit.lang)
            await message.edit_text(ui(visit.lang, "ask"))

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
        visit = visits.put(user_id, current.lang, calculate(birth))
        await message.answer(_present(visit), reply_markup=actions(visit))
    return router
