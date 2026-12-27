"""Opt-in advice transport; one worker in the existing polling process."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import aiohttp
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions

LOG = logging.getLogger("numerology.advice")
LABELS = {"ru":"☀ Совет дня", "uk":"☀ Порада дня (RU)", "en":"☀ Daily practice (RU)"}
INTRO = (
    "☀ Совет дня / Daily practice\n\n"
    "Одна короткая практика и вопрос для размышления, не прогноз. Пока только на русском.\n"
    "Подписка добровольная, один совет в сутки. Нужен связанный кабинет (/portal). "
    "Для доставки сохраняются выбранное число, темы, время, часовой пояс и зашифрованный ID чата. "
    "Отписаться или удалить подписку: /daily_off или /forget.\n\n"
    "Выбери число. Далее будет выбор времени (Киев) и подтверждение. "
    "Другой часовой пояс или темы: /daily_on 8 08:00 Europe/Kyiv work,hobby"
)


@dataclass(frozen=True)
class AdviceClient:
    origin: str
    token: str = field(repr=False)

    @classmethod
    def from_env(cls):
        origin=os.getenv("NUMEROLOGY_PORTAL_BRIDGE_ORIGIN","").strip().rstrip("/")
        token=os.getenv("NUMEROLOGY_ADVICE_DELIVERY_TOKEN","")
        try:
            url=urlsplit(origin)
            if (url.scheme!="https" or not url.hostname or url.username or url.password
                    or url.path or url.query or url.fragment or url.port not in (None,443)
                    or not re.fullmatch(r"[A-Za-z0-9.-]+",url.hostname)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}",token)
                    or token in (os.getenv("NUMEROLOGY_BOT_TOKEN"),os.getenv("NUMEROLOGY_PORTAL_BRIDGE_TOKEN"))):
                return None
        except ValueError:
            return None
        return cls(origin,token)

    async def call(self, action, payload):
        try:
            async with (
                aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5),trust_env=False) as session,
                session.post(f"{self.origin}/api/advice/v1/{action}",json=payload,
                             headers={"Authorization":"Bearer "+self.token},allow_redirects=False) as response,
            ):
                if response.status!=200:
                    return None
                value=bytearray()
                async for chunk in response.content.iter_chunked(1024):
                    value.extend(chunk)
                    if len(value)>4096:
                        return None
                result=json.loads(value)
                return result if isinstance(result,dict) else None
        except (aiohttp.ClientError,TimeoutError,ValueError):
            return None

    async def subscribe(self,chat,number,at,zone,topics):
        result=await self.call("subscribe",{"chat":chat,"number":number,"timezone":zone,
                                            "time":at,"topics":topics,"locale":"ru"})
        return result or {}

    async def unsubscribe(self,chat):
        result=await self.call("unsubscribe",{"chat":chat})
        return bool(result and result.get("status")=="unsubscribed")


def numbers():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=str(n),callback_data=f"advice:number:{n}") for n in row]
        for row in ((1,2,3),(4,5,6),(7,8,9))
    ]+[[InlineKeyboardButton(text="Отписаться",callback_data="advice:off")]])


def hours(number):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{h}:00 · Киев",callback_data=f"advice:confirm:{number}:{h}") for h in ("08","12","18")],
        [InlineKeyboardButton(text="Назад",callback_data="advice:back")]
    ])


def confirm(number,hour):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Подписаться · {hour}:00 · RU",callback_data=f"advice:on:{number}:{hour}")],
        [InlineKeyboardButton(text="Назад",callback_data=f"advice:number:{number}")]
    ])


def response_text(result):
    if result.get("status")=="subscribed":
        return f"Подписка включена. Первый совет: {result['first_day']}. Отписка: /daily_off."
    if result.get("status")=="not_linked":
        return "Сначала привяжи Telegram в личном кабинете /portal."
    if result.get("status")=="paused":
        return "Рассылка пока на паузе. Настройки не изменены."
    return "Не удалось подтвердить подписку. Проверь настройки в кабинете /portal или повтори /daily."


async def deliver_one(bot,client,allowed):
    task=await client.call("claim",{})
    if not task or task.get("status")!="ready":
        return False
    chat,ticket,body=task.get("chat"),task.get("ticket"),task.get("text")
    if (type(chat) is not int or not 0<chat<2**63 or not isinstance(ticket,str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{32}",ticket) or not isinstance(body,str)
            or not 0<len(body)<=3000):
        return False
    state="unknown"
    try:
        if allowed is not None and chat not in allowed:
            state="skipped"
        else:
            await bot.send_message(chat,"☀ Совет дня\n\n"+body+"\n\nОтписаться: /daily_off",
                                   parse_mode=None,link_preview_options=LinkPreviewOptions(is_disabled=True))
            state="sent"
    except TelegramForbiddenError:
        state="blocked"
    except TelegramBadRequest:
        state="failed"
    except Exception:  # noqa: BLE001 - ambiguous result: never resend
        LOG.warning("Daily advice delivery outcome unknown")
    await client.call("ack",{"ticket":ticket,"state":state})
    return True


async def run_delivery(bot,client,allowed):
    while True:
        try:
            for _ in range(20):
                if not await deliver_one(bot,client,allowed):
                    break
        except Exception:  # noqa: BLE001 - worker must not stop polling
            LOG.warning("Daily advice worker unavailable")
        await asyncio.sleep(60)
