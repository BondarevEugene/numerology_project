import asyncio
from unittest.mock import AsyncMock

from numerology_bot.portal_bridge import PortalBridge


def test_exact_configuration(monkeypatch):
    monkeypatch.setenv("NUMEROLOGY_PORTAL_BRIDGE_TOKEN", "a" * 40)
    monkeypatch.setenv("NUMEROLOGY_PORTAL_BRIDGE_ORIGIN", "https://example.test/")
    assert PortalBridge.from_env().origin == "https://example.test"
    for bad in ("http://example.test", "https://example.test/a", "https://x@example.test",
                "https://example.test?q=1"):
        monkeypatch.setenv("NUMEROLOGY_PORTAL_BRIDGE_ORIGIN", bad)
        assert PortalBridge.from_env() is None


def test_bridge_transfers_no_birth_or_profile(monkeypatch):
    instance = PortalBridge("https://example.test", "a" * 40)
    call = AsyncMock(return_value={"code": "012345"})
    monkeypatch.setattr(PortalBridge, "_call", call)
    assert asyncio.run(instance.claim("b" * 32, 987654)) == "012345"
    call.assert_awaited_once_with("claim", {"token": "b" * 32, "telegram_id": 987654})
    assert asyncio.run(instance.claim("bad", 987654)) is None
    call.reset_mock()
    call.return_value = {"token": "c" * 32}
    assert asyncio.run(instance.issue(987654)) == "https://example.test/telegram/login#" + "c" * 32
    call.assert_awaited_once_with("issue", {"telegram_id": 987654})
    call.return_value = {"token": "https://evil.test"}
    assert asyncio.run(instance.issue(987654)) is None


def test_notification_preferences_only_telegram_identity_and_opt_out(monkeypatch):
    instance=PortalBridge("https://example.test","a"*40)
    call=AsyncMock(return_value={"status":"ok","preferences":{"news":"active","reminders":"pending"}})
    monkeypatch.setattr(PortalBridge,"_call",call)
    assert asyncio.run(instance.notification_preferences(987654))["preferences"]["news"]=="active"
    call.assert_awaited_once_with("notifications",{"telegram_id":987654,"action":"status","topic":""})
    call.reset_mock()
    call.return_value={"status":"ok","preferences":{"news":"off","reminders":"pending"}}
    assert asyncio.run(instance.notification_preferences(987654,"news"))["preferences"]["news"]=="off"
    call.assert_awaited_once_with("notifications",{"telegram_id":987654,"action":"disable","topic":"news"})
    assert asyncio.run(instance.notification_preferences(987654,"subscribe")) is None
    call.return_value={"status":"ok","preferences":{"news":"active","reminders":"unknown"}}
    assert asyncio.run(instance.notification_preferences(987654)) is None


def test_news_delivery_endpoint_only_explicit_connection(monkeypatch):
    instance=PortalBridge("https://example.test","a"*40)
    call=AsyncMock(return_value={"status":"connected"})
    monkeypatch.setattr(PortalBridge,"_call",call)
    assert asyncio.run(instance.news_delivery(987654,"connect"))=="connected"
    call.assert_awaited_once_with("news-delivery",{"telegram_id":987654,"action":"connect"})
    assert asyncio.run(instance.news_delivery(987654,"send")) is None
    call.return_value={"status":"connected","email":"forbidden@example.test"}
    assert asyncio.run(instance.news_delivery(987654)) is None
