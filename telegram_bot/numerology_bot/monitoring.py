"""Opt-in process heartbeat. No update contents or customer identifiers leave the bot."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from aiogram.methods import GetUpdates
from aiohttp import ClientSession, ClientTimeout

PATH = "/api/internal/bots/numerologicsbot/monitoring"
CADENCE = 60
POLL_FRESHNESS = 90
TIMEOUT = 5
LOG = logging.getLogger("numerology.monitor")


@dataclass(frozen=True)
class MonitorSettings:
    endpoint: str
    token: str = field(repr=False)

    @classmethod
    def from_env(cls) -> MonitorSettings | None:
        endpoint = os.getenv("NUMEROLOGY_MONITOR_URL", "")
        token = os.getenv("NUMEROLOGY_MONITOR_TOKEN", "")
        if not endpoint and not token:
            return None
        try:
            uri = urlsplit(endpoint)
            valid = (uri.scheme == "https" and bool(uri.hostname) and uri.username is None
                     and uri.port in {None, 443} and not any(c in endpoint for c in "?#\\")
                     and uri.path == PATH and all(33 <= ord(c) < 127 for c in endpoint))
        except ValueError:
            valid = False
        if (not valid or not re.fullmatch(r"[A-Za-z0-9._~-]{32,256}", token)
                or token in {os.getenv("NUMEROLOGY_PRICING_TOKEN", "").strip(),
                             os.getenv("NUMEROLOGY_BOT_TOKEN", "").strip()}):
            LOG.warning("Monitoring not configured: specify a valid HTTPS endpoint and dedicated token")
            return None
        return cls(endpoint, token)


@dataclass
class Metrics:
    instance_id: str = field(default_factory=lambda: secrets.token_hex(16))
    sequence: int = 0
    pdf_delivered: int = 0
    pdf_failed: int = 0
    poll_last_result: bool = False
    poll_last_completed: float | None = None

    async def observe_polling(self, request, bot, method):
        if not isinstance(method, GetUpdates):
            return await request(bot, method)
        try:
            answer = await request(bot, method)
        except Exception:
            self.poll_last_result = False
            self.poll_last_completed = time.monotonic()
            raise
        self.poll_last_result = True
        self.poll_last_completed = time.monotonic()
        return answer

    def snapshot(self, telegram_id: int) -> dict:
        self.sequence += 1
        return {
            "telegram_id": telegram_id,
            "instance_id": self.instance_id,
            "sequence": self.sequence,
            "polling_ok": self.poll_last_result and self.poll_last_completed is not None
            and time.monotonic() - self.poll_last_completed <= POLL_FRESHNESS,
            "pdf_delivered": self.pdf_delivered,
            "pdf_failed": self.pdf_failed,
        }


async def send_snapshot(session, settings: MonitorSettings, payload: dict) -> bool:
    async with session.post(settings.endpoint, json=payload, allow_redirects=False,
                            headers={"Authorization": "Bearer " + settings.token}) as response:
        return response.status == 204


async def run_monitor(bot, settings: MonitorSettings, metrics: Metrics) -> None:
    telegram_id = None
    healthy = True
    async with ClientSession(timeout=ClientTimeout(total=TIMEOUT), trust_env=False) as session:
        while True:
            # One request in flight at most; no queue or tight retry loop.
            await asyncio.sleep(CADENCE)
            try:
                async with asyncio.timeout(TIMEOUT):
                    if telegram_id is None:
                        identity = await bot.me()
                        if type(identity.id) is not int or identity.id <= 0:
                            raise ValueError
                        telegram_id = identity.id
                    ok = await send_snapshot(session, settings, metrics.snapshot(telegram_id))
            except Exception:  # noqa: BLE001 - isolate optional telemetry from bot runtime
                # Never log exception text, response body, credentials or endpoint.
                ok = False
            if not ok and healthy:
                LOG.warning("Monitoring snapshot not accepted")
            elif ok and not healthy:
                LOG.info("Monitoring snapshots accepted again")
            healthy = ok
