"""Opt-in private bridge. Only verified Telegram ID and a one-use token leave bot."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import aiohttp

TOKEN = re.compile(r"[A-Za-z0-9_-]{32}")


@dataclass(frozen=True)
class PortalBridge:
    origin: str
    token: str = field(repr=False)

    @classmethod
    def from_env(cls):
        origin = os.getenv("NUMEROLOGY_PORTAL_BRIDGE_ORIGIN", "").strip().rstrip("/")
        secret = os.getenv("NUMEROLOGY_PORTAL_BRIDGE_TOKEN", "")
        try:
            parsed = urlsplit(origin)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                    or parsed.port not in (None, 443) or parsed.path or parsed.query or parsed.fragment
                    or not re.fullmatch(r"[A-Za-z0-9.-]+", parsed.hostname) or len(secret) < 32
                    or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}",secret) or secret == os.getenv("NUMEROLOGY_BOT_TOKEN")):
                return None
        except ValueError:
            return None
        return cls(origin, secret)

    async def _call(self, action, payload):
        try:
            async with (
                aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4), trust_env=False) as session,
                session.post(
                    f"{self.origin}/api/telegram/v1/{action}",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.token}"},
                    allow_redirects=False,
                ) as response,
            ):
                if response.status != 200:
                    return None
                value = bytearray()
                async for chunk in response.content.iter_chunked(1024):
                    value.extend(chunk)
                    if len(value) > 4096:
                        return None
                import json
                result = json.loads(value)
                return result if isinstance(result, dict) else None
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return None

    async def claim(self, token, user_id):
        if not TOKEN.fullmatch(token):
            return None
        result = await self._call("claim", {"token": token, "telegram_id": user_id})
        code = result.get("code") if result else None
        return code if isinstance(code, str) and re.fullmatch(r"[0-9]{6}",code) else None

    async def issue(self, user_id):
        result = await self._call("issue", {"telegram_id": user_id})
        token = result.get("token") if result else None
        if isinstance(token,str) and TOKEN.fullmatch(token):
            return f"{self.origin}/telegram/login#{token}"
        return None

    async def news_delivery(self,user_id,action="status"):
        if type(user_id) is not int or not 0<user_id<2**63 or action not in ("status","connect","disconnect"):
            return None
        result=await self._call("news-delivery",{"telegram_id":user_id,"action":action})
        if not result or set(result)!={"status"} or result["status"] not in ("unavailable","not_linked","consent_required","connected","disconnected"):
            return None
        return result["status"]

    async def notification_preferences(self,user_id,topic=None):
        if type(user_id) is not int or not 0<user_id<2**63 or topic not in (None,"news","reminders","all"):
            return None
        result=await self._call("notifications",{"telegram_id":user_id,"action":"status" if topic is None else "disable",
                                                  "topic":topic or ""})
        if result=={"status":"not_linked"}:
            return result
        if not result or set(result)!={"status","preferences"} or result["status"]!="ok":
            return None
        prefs=result["preferences"]
        if not isinstance(prefs,dict) or set(prefs)!={"news","reminders"} or any(v not in ("off","pending","active") for v in prefs.values()):
            return None
        return result


WORDS = {
    "ru": ("Код привязки: {}. Введи его на портале. Не пересылай другим.",
           "Не получилось связать аккаунт. Получи новую ссылку в настройках портала.",
           "Одноразовый вход в мой кабинет", "Ссылка действует 90 секунд. Не пересылай её.",
           "Сначала свяжи Telegram в настройках кабинета или войди обычным способом."),
    "uk": ("Код прив’язки: {}. Введи його на порталі. Не пересилай іншим.",
           "Не вдалося пов’язати акаунт. Отримай нове посилання в налаштуваннях порталу.",
           "Одноразовий вхід до мого кабінету", "Посилання діє 90 секунд. Не пересилай його.",
           "Спочатку прив’яжи Telegram у налаштуваннях кабінету або увійди звичайним способом."),
    "en": ("Linking code: {}. Enter it on the portal. Do not forward it.",
           "Linking failed. Get a new link in the portal settings.",
           "One-time access to my workspace", "The link is valid for 90 seconds. Do not forward it.",
           "Link Telegram in your portal settings first, or sign in normally."),
}
