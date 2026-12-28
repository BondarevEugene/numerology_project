"""Start one dedicated Telegram polling process."""
import asyncio
import logging
import os
import re
import sqlite3
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramConflictError

from numerology_bot.advice_client import AdviceClient, run_delivery
from numerology_bot.editorial import EditorialCatalog
from numerology_bot.guide_catalog import GuideCatalog
from numerology_bot.monitoring import Metrics, MonitorSettings, run_monitor
from numerology_bot.news_campaign_client import CampaignClient, run_campaign_worker
from numerology_bot.news_client import NewsClient
from numerology_bot.personality_v2 import PersonalityCatalog
from numerology_bot.portal_bridge import PortalBridge
from numerology_bot.stars import Orders, Settings
from numerology_bot.stars_flow import StarsPDF
from numerology_bot.telegram import Visits, build_router

LOG = logging.getLogger("numerology")


class SetupError(Exception):
    """Safe configuration error that never embeds a token."""


def configuration() -> tuple[str, frozenset[int] | None]:
    token = os.getenv("NUMEROLOGY_BOT_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{25,128}", token):
        raise SetupError("Configure a dedicated NUMEROLOGY_BOT_TOKEN privately.")
    if os.getenv("NUMEROLOGY_PUBLIC", "").lower() == "true":
        return token, None
    raw = os.getenv("NUMEROLOGY_PILOT_IDS", "").strip()
    if not re.fullmatch(r"[0-9]{1,16}(?:\s*,\s*[0-9]{1,16}){0,29}", raw):
        raise SetupError("Configure NUMEROLOGY_PILOT_IDS before starting the closed pilot.")
    ids = frozenset(int(part) for part in raw.split(","))
    if min(ids) <= 0:
        raise SetupError("Pilot IDs must be positive Telegram user IDs.")
    return token, ids


async def clean_expired(visits: Visits, orders: Orders | None = None):
    while True:
        await asyncio.sleep(60)
        visits.purge()
        if orders:
            try:
                await asyncio.to_thread(orders.prune)
            except (OSError, sqlite3.Error) as error:
                LOG.warning("Payment retention sweep failed (%s)", type(error).__name__)


async def run():
    token, allowed = configuration()
    router = Dispatcher()
    visits = Visits()
    url = os.getenv("GENESIS_PORTAL_URL")
    if url is None:
        url = os.getenv("NUMEROLOGY_PORTAL_URL", "")
    settings = Settings.from_env()
    try:
        orders = Orders.from_env()
        if orders:
            await asyncio.to_thread(orders.prune)
    except (OSError, ValueError, sqlite3.Error) as error:
        LOG.error("Payment storage is unavailable (%s)", type(error).__name__)
        orders = None
    monitor_settings = MonitorSettings.from_env()
    metrics = Metrics() if monitor_settings else None
    editorial_catalog = EditorialCatalog.from_env()
    daily = AdviceClient.from_env()
    bridge=PortalBridge.from_env()
    news=NewsClient.from_env()
    campaign=CampaignClient.from_env(bridge,news)
    router.include_router(build_router(
        allowed, visits, portal_url=url, stars=StarsPDF(settings, orders, metrics=metrics), metrics=metrics,
        editorial_catalog=editorial_catalog, guide_catalog=GuideCatalog.from_env(), portal_bridge=bridge,
        personality_catalog=PersonalityCatalog.from_env(), daily=daily, news=news, campaign_delivery=campaign is not None,
    ))
    async with Bot(token) as bot:
        # Never delete an existing webhook or its updates. A reused token must
        # not take another deployment offline.
        info = await bot.get_webhook_info()
        if info.url:
            raise SetupError("This token already uses a webhook. Use a new dedicated bot.")
        clean = asyncio.create_task(clean_expired(visits, orders))
        monitor = None
        delivery = asyncio.create_task(run_delivery(bot, daily, allowed)) if daily else None
        news_worker=asyncio.create_task(run_campaign_worker(bot,campaign,allowed)) if campaign and campaign.worker_enabled else None
        if monitor_settings and metrics:
            bot.session.middleware.register(metrics.observe_polling)
            monitor = asyncio.create_task(run_monitor(bot, monitor_settings, metrics))
        try:
            await router.start_polling(bot, allowed_updates=router.resolve_used_update_types(),
                                       close_bot_session=False, handle_as_tasks=False)
        finally:
            await editorial_catalog.close()
            tasks = tuple(task for task in (clean, monitor, delivery, news_worker) if task is not None)
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiogram").setLevel(logging.CRITICAL)
    try:
        asyncio.run(run())
    except SetupError as error:
        LOG.error("%s", error)
        raise SystemExit(2) from None
    except TelegramConflictError:
        LOG.error("Another process is already polling this dedicated bot.")
        raise SystemExit(2) from None
    except Exception as error:  # noqa: BLE001 - top-level barrier against token-bearing tracebacks
        LOG.error("Telegram startup failed (%s)", type(error).__name__)
        raise SystemExit(2) from None
