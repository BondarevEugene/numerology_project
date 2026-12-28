"""Default-off Telegram campaign worker; one durable claim, immediate recheck, one send."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import aiohttp
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions

LOG=logging.getLogger("numerology.campaign")
TICKET=re.compile(r"[A-Za-z0-9_-]{32}")


@dataclass(frozen=True)
class CampaignClient:
    origin: str
    token: str = field(repr=False)
    worker_enabled: bool = False

    @classmethod
    def from_env(cls,bridge,news):
        origin=os.getenv("NUMEROLOGY_NEWS_CAMPAIGN_ORIGIN",bridge.origin if bridge else "").strip().rstrip("/")
        token=os.getenv("NUMEROLOGY_NEWS_CAMPAIGN_TOKEN","")
        enabled=os.getenv("NUMEROLOGY_NEWS_CAMPAIGN_WORKER","0").lower() in ("1","true")
        if not bridge or not news or origin!=bridge.origin or origin!=news.origin or token==bridge.token or token==os.getenv("NUMEROLOGY_ADVICE_DELIVERY_TOKEN",""):
            return None
        try:
            parts=urlsplit(origin)
            if (parts.scheme!="https" or not parts.hostname or parts.username or parts.password or parts.path
                    or parts.query or parts.fragment or parts.port not in (None,443)
                    or not re.fullmatch(r"[A-Za-z0-9.-]+",parts.hostname)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}",token) or len(set(token))<12):
                return None
        except ValueError:
            return None
        return cls(origin,token,enabled)

    async def call(self,action,payload):
        if action not in ("claim","authorize","receipt"):
            return None
        try:
            async with (
                aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4),trust_env=False) as session,
                session.post(f"{self.origin}/api/news-campaign/v1/{action}",json=payload,
                             headers={"Authorization":"Bearer "+self.token},allow_redirects=False) as response,
            ):
                if response.status!=200:
                    return None
                data=bytearray()
                async for chunk in response.content.iter_chunked(1024):
                    data.extend(chunk)
                    if len(data)>8192:
                        return None
                value=json.loads(data)
                return value if isinstance(value,dict) else None
        except (aiohttp.ClientError,TimeoutError,ValueError,RecursionError):
            return None


async def deliver_one(bot,client,allowed):
    claim=await client.call("claim",{})
    if not claim or claim.get("status")!="claimed" or not isinstance(claim.get("ticket"),str) or not TICKET.fullmatch(claim["ticket"]):
        return False
    ticket=claim["ticket"]
    ready=await client.call("authorize",{"ticket":ticket})
    if not ready or ready.get("status")!="ready":
        return False
    state="unknown"
    chat,text,aid,label=ready.get("chat"),ready.get("text"),ready.get("article_id"),ready.get("label")
    if (type(chat) is not int or not 0<chat<2**63 or type(aid) is not int or not 0<aid<=9_999_999_999
            or not isinstance(text,str) or not 0<len(text)<=2000 or not isinstance(label,str) or not 0<len(label)<=64
            or any(0xD800<=ord(c)<=0xDFFF for c in text+label)) or allowed is not None and chat not in allowed:
        state="skipped"
    else:
        try:
            await bot.send_message(chat,text,parse_mode=None,
                 reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=label,callback_data=f"news:item:{aid}")]]),
                 link_preview_options=LinkPreviewOptions(is_disabled=True))
            state="sent"
        except TelegramForbiddenError:
            state="blocked"
        except (TelegramBadRequest,TelegramRetryAfter):
            state="failed"
        except Exception:  # noqa: BLE001 - outcome may be ambiguous; never automatically retry a send
            state="unknown"
    await client.call("receipt",{"ticket":ticket,"state":state})
    return True


async def run_campaign_worker(bot,client,allowed):
    if not client.worker_enabled:
        return
    while True:
        try:
            await deliver_one(bot,client,allowed)
        except Exception:  # noqa: BLE001 - isolate worker from existing polling and payments
            LOG.warning("News campaign worker unavailable")
        await asyncio.sleep(20)
