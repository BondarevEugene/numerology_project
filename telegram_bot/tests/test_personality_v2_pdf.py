import asyncio
import json
import sqlite3
from datetime import date
from io import BytesIO

import pytest
from aiogram import Bot, Dispatcher
from aiogram.methods import (
    AnswerPreCheckoutQuery,
    SendDocument,
    SendInvoice,
    SendMessage,
)
from aiogram.types import Update
from cryptography.fernet import Fernet
from pypdf import PdfReader
from test_telegram_flow import RecordingSession

from numerology_bot.engine import calculate
from numerology_bot.knowledge_store import KnowledgeCatalog, open_knowledge, seed_rows
from numerology_bot.personality_v2 import PersonalityCatalog
from numerology_bot.portrait_patterns import PatternsCatalog, records, seed_patterns
from numerology_bot.portrait_report import load_report
from numerology_bot.social_knowledge import SocialCatalog, seed_social
from numerology_bot.stars import Orders, Quote, Settings
from numerology_bot.stars_flow import StarsPDF
from numerology_bot.telegram import Visits, build_router


def _page_text(data):
    return [page.extract_text() for page in PdfReader(BytesIO(data)).pages]


@pytest.mark.parametrize("remote_available", [True, False])
def test_full_pdf_real_bot_handler_neon_or_sqlite_ru_only(tmp_path, remote_available):
    async def scenario():
        visits = Visits()
        session = RecordingSession()
        bot = Bot("12345678:" + "x" * 35, session=session)
        seen = []

        async def knowledge_reader(n, lang):
            seen.append(("knowledge", n, lang))
            if not remote_available:
                raise ConnectionError("fixture offline")
            return {"records": seed_rows()}

        async def social_reader(n, lang):
            seen.append(("social", n, lang))
            if not remote_available:
                raise ConnectionError("fixture offline")
            return {"records": seed_social()}

        async def patterns_reader(n, lang):
            seen.append(("patterns", n, lang))
            if not remote_available:
                raise ConnectionError("fixture offline")
            grouped = {}
            for kind, key, value in records(seed_patterns()):
                grouped.setdefault(kind, {})[key] = value
            return {"records": grouped}

        async def obsolete_reader(n, lang):
            pytest.fail("Full report must never mix the old remote base with the knowledge publication")

        knowledge = KnowledgeCatalog(tmp_path / "knowledge.sqlite3", knowledge_reader)
        social = SocialCatalog(tmp_path / "social.sqlite3", social_reader)
        patterns = PatternsCatalog(tmp_path / "patterns.sqlite3", patterns_reader)
        dp = Dispatcher()
        dp.include_router(build_router(
            frozenset({20}), visits, personality_catalog=PersonalityCatalog(obsolete_reader),
            knowledge_catalog=knowledge, social_catalog=social, patterns_catalog=patterns,
        ))
        user = {"id": 20, "is_bot": False, "first_name": "Fixture"}
        birth = date(2000, 2, 17)
        expected = await load_report(birth, knowledge, social, patterns_catalog=patterns)
        assert expected.source == expected.social_source == expected.patterns_source == ("neon" if remote_available else "sqlite")
        expected_pages = _page_text(expected.render())
        assert len(expected_pages) > 17
        assert any(seed_patterns()["days"]["17"]["title"] in p for p in expected_pages)
        local = await load_report(
            birth, KnowledgeCatalog(tmp_path / "local-knowledge.sqlite3"),
            SocialCatalog(tmp_path / "local-social.sqlite3"),
            patterns_catalog=PatternsCatalog(tmp_path / "local-patterns.sqlite3"),
        )
        assert local.source == local.social_source == local.patterns_source == "sqlite"
        assert _page_text(local.render()) == expected_pages
        try:
            for seq, locale in enumerate(("ru", "uk", "en"), 1):
                visit = visits.put(20, locale, calculate(birth))
                cb = {
                    "id": str(seq), "from": user, "chat_instance": "fixture",
                    "data": f"num:{visit.nonce}:download",
                    "message": {
                        "message_id": 4, "date": 1700000000,
                        "chat": {"id": 20, "type": "private"},
                        "from": user, "text": "fixture",
                    },
                }
                await dp.feed_update(bot, Update.model_validate(
                    {"update_id": seq, "callback_query": cb}, context={"bot": bot},
                ))
                result = next(call for call in reversed(session.calls) if isinstance(call, SendDocument))
                assert result.document.filename == "Numerology-portrait.pdf"
                pages = _page_text(result.document.data)
                if locale == "ru":
                    assert pages == expected_pages
                else:
                    assert len(pages) == 4
            assert seen == [("knowledge", 1, "ru"), ("social", 1, "ru"), ("patterns", 1, "ru")]
        finally:
            await bot.session.close()

    asyncio.run(scenario())


def test_corrupt_local_knowledge_uses_embedded_snapshot(tmp_path):
    async def scenario():
        path = tmp_path / "broken.sqlite3"
        path.write_bytes(b"not a database")
        offline = KnowledgeCatalog(path)
        social = SocialCatalog(tmp_path / "social.sqlite3")
        report = await load_report(date(2000, 2, 17), offline, social)
        assert report.source == "bundled"
        expected = await load_report(date(2000, 2, 17), KnowledgeCatalog(tmp_path / "good.sqlite3"), social)
        assert _page_text(report.render()) == _page_text(expected.render())

    asyncio.run(scenario())

def test_explicit_local_knowledge_publication_is_not_replaced_by_bundle(tmp_path):
    async def scenario():
        path = tmp_path / "knowledge.sqlite3"
        open_knowledge(path)
        with sqlite3.connect(path) as db:
            (raw,) = db.execute("SELECT content FROM numerology_knowledge_v1 WHERE number=8").fetchone()
            row = json.loads(raw)
            first_section = next(iter(row["base"]["content"]["sections"].values()))
            first_section["body"] = "Проверочный текст опубликованной локальной редакции."
            db.execute("UPDATE numerology_knowledge_v1 SET content=? WHERE number=8", (
                json.dumps(row, ensure_ascii=False),
            ))
        report = await load_report(
            date(2000, 2, 17), KnowledgeCatalog(path), SocialCatalog(tmp_path / "social.sqlite3"),
        )
        assert report.knowledge_source == "sqlite"
        assert any("Проверочный текст" in page for page in _page_text(report.render()))

    asyncio.run(scenario())



@pytest.mark.parametrize("paid", [False, True])
def test_russian_pair_consent_and_modern_downloads_use_same_editorial_catalog(tmp_path, paid):
    class PaymentsSession(RecordingSession):
        async def make_request(self, bot, method, timeout=None):
            if isinstance(method, AnswerPreCheckoutQuery):
                self.calls.append(method)
                return True
            return await super().make_request(bot, method, timeout)

    class DepthFixture:
        async def get(self):
            return {
                "1-8": {
                    "examples": {key: "Проверочный пример: " + key
                                 for key in ("family", "friendship", "work", "conflict", "agreement")},
                    "questions": ["Вопрос про общение?", "Вопрос про дружбу?", "Вопрос про планы?"],
                }
            }, "fixture"

    async def scenario():
        visits = Visits()
        session = PaymentsSession()
        bot = Bot("12345678:" + "x" * 35, session=session)
        patterns = PatternsCatalog(tmp_path / "patterns.sqlite3")
        depth = DepthFixture()
        store = Orders(tmp_path / "orders.db", Fernet.generate_key().decode())
        quote = [None]

        async def fetch(_):
            return quote[0]

        settings = Settings(
            paid, "https://omni.example/api/internal/bots/numerologicsbot/pdf-pricing",
            "test", "https://merchant.example/terms", "https://merchant.example/support",
        )
        dp = Dispatcher()
        dp.include_router(build_router(
            frozenset({20}), visits, patterns_catalog=patterns, pair_depth_catalog=depth,
            knowledge_catalog=KnowledgeCatalog(tmp_path / "knowledge.sqlite3"),
            social_catalog=SocialCatalog(tmp_path / "social.sqlite3"),
            stars=StarsPDF(settings, store, fetch=fetch),
        ))
        user = {"id": 20, "is_bot": False, "first_name": "Fixture", "language_code": "ru"}
        row = seed_patterns()["pairs"]["1-8"]
        deep, _ = await depth.get()
        required = (("conflict", "agreement"), ("family", "friendship"), ("work", "agreement"))
        sequence = 0

        async def incoming(*, text=None, callback=None, extra=None):
            nonlocal sequence
            sequence += 1
            message = {"message_id": 4, "date": 1700000000,
                       "chat": {"id": 20, "type": "private"}, "from": user}
            if extra is not None:
                payload = extra
            elif callback:
                payload = {"callback_query": {
                    "id": str(sequence), "from": user, "chat_instance": "fixture",
                    "data": callback, "message": {**message, "text": "fixture"},
                }}
            else:
                payload = {"message": {**message, "text": text}}
            await dp.feed_update(bot, Update.model_validate(
                {"update_id": sequence, **payload}, context={"bot": bot},
            ))

        def documents():
            return [call for call in session.calls if isinstance(call, SendDocument)]

        try:
            visits.put(20, "ru")
            await incoming(text="◇ Совместимость дат")
            visit = visits.get(20)
            marker = f"pair:{visit.nonce}:"
            await incoming(text="17.02.2000")
            assert "согласие" in session.calls[-1].text
            assert not visit.pair_consent and visit.pair_result is None
            # An attempted second date or handcrafted download before consent
            # cannot put the second date in session or produce a PDF.
            await incoming(text="01.02.2000")
            assert visit.pair_dates == (date(2000, 2, 17),)
            assert visit.pair_result is None
            await incoming(callback=marker + "pdf")
            assert not documents()
            await incoming(callback=marker + "consent")
            assert visit.pair_consent
            await incoming(text="01.02.2000")
            assert visit.pair_dates == (date(2000, 2, 17),)
            assert "birth" not in visit.pair_result["first"]
            assert "birth" not in visit.pair_result["second"]
            assert visit.profile is None
            assert visit.pair_publication.facts.birth == date(2000, 2, 17)
            actions = [button.callback_data for line in session.calls[-1].reply_markup.inline_keyboard
                       for button in line]
            assert marker + "pdf" in actions and marker + "fullpdf" in actions
            for i, fields in enumerate(required):
                await incoming(callback=marker + str(i))
                text = session.calls[-1].text
                assert row["title"] in text
                assert "Процентов совместимости нет" in text
                assert all(row[field] in text for field in fields)
                assert all(deep["1-8"]["examples"][field] in text for field in fields)
                assert deep["1-8"]["questions"][i] in text
                assert len(text) < 4096
                assert "01.02.2000" not in text
            await incoming(callback=marker + "pdf")
            standalone = documents()[-1]
            assert standalone.document.filename == "Numerology-pair.pdf"
            pair_pages = _page_text(standalone.document.data)
            assert len(pair_pages) == 4 and row["title"] in pair_pages[0]
            assert not any("17.02.2000" in page or "01.02.2000" in page for page in pair_pages)

            if paid:
                # Standalone is deliberately free; combined portrait cannot
                # bypass the established billing gate when the quote is absent.
                assert len(documents()) == 1
                await incoming(callback=marker + "fullpdf")
                assert "недоступна" in session.calls[-1].text
                assert len(documents()) == 1
                quote[0] = Quote(True, 11)
                await incoming(callback=marker + "fullpdf")
                offer = session.calls[-1]
                assert isinstance(offer, SendMessage) and "11 ⭐" in offer.text
                assert len(documents()) == 1
                agree = offer.reply_markup.inline_keyboard[1][0].callback_data
                await incoming(callback=agree)
                invoice = session.calls[-1]
                assert isinstance(invoice, SendInvoice) and invoice.prices[0].amount == 11
                await incoming(extra={"pre_checkout_query": {
                    "id": "fake-checkout", "from": user, "currency": "XTR",
                    "total_amount": 11, "invoice_payload": invoice.payload,
                }})
                assert isinstance(session.calls[-1], AnswerPreCheckoutQuery) and session.calls[-1].ok
                assert len(documents()) == 1
                await incoming(extra={"message": {
                    "message_id": 4, "date": 1700000000,
                    "chat": {"id": 20, "type": "private"}, "from": user,
                    "successful_payment": {
                        "currency": "XTR", "total_amount": 11, "invoice_payload": invoice.payload,
                        "telegram_payment_charge_id": "fake-charge", "provider_payment_charge_id": "",
                    },
                }})
            else:
                await incoming(callback=marker + "fullpdf")
            combined = documents()[-1]
            assert combined.document.filename == "Numerology-portrait.pdf"
            core = _page_text(combined.document.data)
            assert len(core) == 26
            assert any("17.02.2000" in page for page in core)
            assert not any("01.02.2000" in page for page in core)
            assert any(row["title"] in page for page in core[-4:])
            assert len(documents()) == 2
            await incoming(text="/forget")
            assert visits.get(20) is None
        finally:
            await bot.session.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("ready, unavailable", [(False, False), (True, True), (True, False)])
def test_telegram_explicit_localized_rollout_and_same_language_fallback(monkeypatch, ready, unavailable):
    from reportlab.pdfgen.canvas import Canvas

    from numerology_bot.localized_catalog import LocalizationUnavailable

    class LocalizedFixture:
        def __init__(self):
            self.ready = frozenset({"en"}) if ready else frozenset()

    class ReportFixture:
        def render(self, **kwargs):
            assert kwargs["pair"] is None
            stream = BytesIO()
            canvas = Canvas(stream)
            canvas.drawString(40, 700, "Fixture approved English edition")
            canvas.showPage()
            canvas.save()
            return stream.getvalue()

    async def scenario():
        localized = LocalizedFixture()
        calls = []

        async def load(birth, *catalogs, **kwargs):
            assert kwargs["localized_catalog"] is localized
            assert kwargs["locale"] == "en"
            calls.append(birth)
            if unavailable:
                raise LocalizationUnavailable("fixture")
            return ReportFixture()

        monkeypatch.setattr("numerology_bot.telegram.load_report", load)
        visits = Visits()
        session = RecordingSession()
        bot = Bot("12345678:" + "x" * 35, session=session)
        dp = Dispatcher()
        dp.include_router(build_router(
            frozenset({20}), visits, localized_catalog=localized,
        ))
        birth = date(2000, 2, 17)
        visit = visits.put(20, "en", calculate(birth))
        user = {"id": 20, "is_bot": False, "first_name": "Fixture"}
        cb = {
            "id": "1", "from": user, "chat_instance": "fixture",
            "data": f"num:{visit.nonce}:download",
            "message": {"message_id": 4, "date": 1700000000,
                        "chat": {"id": 20, "type": "private"}, "from": user, "text": "fixture"},
        }
        try:
            await dp.feed_update(bot, Update.model_validate(
                {"update_id": 1, "callback_query": cb}, context={"bot": bot},
            ))
            result = next(call for call in reversed(session.calls) if isinstance(call, SendDocument))
            pages = _page_text(result.document.data)
            assert calls == ([birth] if ready else [])
            if ready and not unavailable:
                assert "Fixture approved English edition" in pages[0]
                assert not result.caption
            else:
                assert len(pages) == 4
                assert "shorter English edition" in result.caption
                assert not any("Fixture approved English" in page for page in pages)
        finally:
            await bot.session.close()

    asyncio.run(scenario())
