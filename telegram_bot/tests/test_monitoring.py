import asyncio
import re
from types import SimpleNamespace

import pytest
from aiogram import Bot
from aiogram.methods import GetUpdates
from aiogram.types import User
from test_telegram_flow import RecordingSession

from numerology_bot import __main__ as entry
from numerology_bot import monitoring as mon

URL = "https://omni.example" + mon.PATH
TOKEN = "dedicated-monitor-" + "x" * 32


def test_monitor_config_default_and_exact_https(monkeypatch):
    monkeypatch.delenv("NUMEROLOGY_MONITOR_URL", raising=False)
    monkeypatch.delenv("NUMEROLOGY_MONITOR_TOKEN", raising=False)
    assert mon.MonitorSettings.from_env() is None
    monkeypatch.setenv("NUMEROLOGY_MONITOR_TOKEN", TOKEN)
    for endpoint in (URL + "?", URL + "#", URL + "/", URL.replace("https:", "http:"),
                     URL.replace("omni.example", "user@omni.example"),
                     URL.replace("omni.example", "omni.example:8443"), "https://example.com"):
        monkeypatch.setenv("NUMEROLOGY_MONITOR_URL", endpoint)
        assert mon.MonitorSettings.from_env() is None
    monkeypatch.setenv("NUMEROLOGY_MONITOR_URL", URL)
    settings = mon.MonitorSettings.from_env()
    assert settings == mon.MonitorSettings(URL, TOKEN)
    assert TOKEN not in repr(settings)
    monkeypatch.setenv("NUMEROLOGY_PRICING_TOKEN", TOKEN)
    assert mon.MonitorSettings.from_env() is None


def test_http_contract_and_no_redirect():
    requests = []

    class Response:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *exc):
            pass

    class Transport:
        status = 204

        def post(self, endpoint, **kwargs):
            requests.append((endpoint, kwargs))
            response = Response()
            response.status = self.status
            return response

    async def case():
        client = Transport()
        metrics = mon.Metrics()
        payload = metrics.snapshot(123)
        assert re.fullmatch(r"[0-9a-f]{32}", payload["instance_id"])
        assert await mon.send_snapshot(client, mon.MonitorSettings(URL, TOKEN), payload)
        assert requests[0] == (URL, {"json": {
            "telegram_id": 123, "instance_id": metrics.instance_id, "sequence": 1,
            "polling_ok": False, "pdf_delivered": 0, "pdf_failed": 0,
        }, "allow_redirects": False, "headers": {"Authorization": f"Bearer {TOKEN}"}})
        for status in (200, 301, 401, 500):
            client.status = status
            assert not await mon.send_snapshot(client, mon.MonitorSettings(URL, TOKEN), payload)
    asyncio.run(case())


@pytest.mark.parametrize("enabled", [False, True])
def test_entrypoint_lifecycle_and_aiogram_getupdates_middleware(monkeypatch, enabled):
    class Session(RecordingSession):
        poll_error = False

        async def make_request(self, bot, method, timeout=None):
            if isinstance(method, GetUpdates):
                if self.poll_error:
                    raise OSError
                return []
            from aiogram.methods import GetMe, GetWebhookInfo
            from aiogram.types import WebhookInfo

            if isinstance(method, GetMe):
                return User(id=12345678, is_bot=True, first_name="Fixture")
            if isinstance(method, GetWebhookInfo):
                return WebhookInfo(url="", has_custom_certificate=False, pending_update_count=0)
            return await super().make_request(bot, method, timeout)

    async def case():
        ready = asyncio.Event()
        stopped = asyncio.Event()
        observed = []
        session = Session()

        async def track(bot, settings, metrics):
            assert settings == mon.MonitorSettings(URL, TOKEN)
            identity = await bot.me()
            observed.append((metrics, identity.id))
            ready.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        async def polling(dispatcher, bot, **kwargs):
            assert "message" in kwargs["allowed_updates"]
            if enabled:
                await asyncio.wait_for(ready.wait(), 1)
            assert await bot(GetUpdates()) == []
            if enabled:
                metrics, telegram_id = observed[0]
                assert metrics.snapshot(telegram_id)["polling_ok"] is True
                session.poll_error = True
                with pytest.raises(OSError):
                    await bot(GetUpdates())
                assert metrics.snapshot(telegram_id)["polling_ok"] is False
                session.poll_error = False
                await bot(GetUpdates())
                assert metrics.snapshot(telegram_id)["polling_ok"] is True
                metrics.poll_last_completed -= mon.POLL_FRESHNESS + 1
                assert metrics.snapshot(telegram_id)["polling_ok"] is False

        if enabled:
            monkeypatch.setenv("NUMEROLOGY_MONITOR_URL", URL)
            monkeypatch.setenv("NUMEROLOGY_MONITOR_TOKEN", TOKEN)
        else:
            monkeypatch.delenv("NUMEROLOGY_MONITOR_URL", raising=False)
            monkeypatch.delenv("NUMEROLOGY_MONITOR_TOKEN", raising=False)
        monkeypatch.setattr(entry, "configuration", lambda: ("12345678:" + "x" * 35, frozenset({20})))
        monkeypatch.setattr(entry.Orders, "from_env", lambda: None)
        monkeypatch.setattr(entry, "Bot", lambda token: Bot(token, session=session))
        monkeypatch.setattr(entry, "run_monitor", track)
        monkeypatch.setattr(entry.Dispatcher, "start_polling", polling)
        await entry.run()
        assert stopped.is_set() == enabled
        assert bool(observed) == enabled

    asyncio.run(case())


def test_reporter_recovers_after_gone_receiver_without_logging_secrets(monkeypatch, caplog):
    sleeps = []
    packets = []

    async def cadence(seconds):
        sleeps.append(seconds)
        if len(sleeps) > 3:
            raise asyncio.CancelledError

    async def send(session, settings, payload):
        packets.append(payload)
        if len(packets) < 3:
            raise OSError(settings.token)
        return True

    async def identity():
        return SimpleNamespace(id=876)

    monkeypatch.setattr(mon.asyncio, "sleep", cadence)
    monkeypatch.setattr(mon, "send_snapshot", send)
    metrics = mon.Metrics()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(mon.run_monitor(SimpleNamespace(me=identity), mon.MonitorSettings(URL, TOKEN), metrics))
    assert sleeps == [60] * 4
    assert [item["sequence"] for item in packets] == [1, 2, 3]
    assert all(item["telegram_id"] == 876 for item in packets)
    assert caplog.text.count("snapshot not accepted") == 1
    assert TOKEN not in caplog.text and URL not in caplog.text
