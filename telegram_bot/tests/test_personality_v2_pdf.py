import asyncio
import json
import sqlite3
from datetime import date
from io import BytesIO

import pytest
from aiogram import Bot, Dispatcher
from aiogram.methods import SendDocument
from aiogram.types import Update
from numerology_bot.engine import calculate
from numerology_bot.knowledge_store import KnowledgeCatalog, open_knowledge, seed_rows
from numerology_bot.personality_v2 import PersonalityCatalog
from numerology_bot.portrait_patterns import PatternsCatalog, records, seed_patterns
from numerology_bot.portrait_report import load_report
from numerology_bot.social_knowledge import SocialCatalog, seed_social
from numerology_bot.telegram import Visits, build_router
from pypdf import PdfReader
from test_telegram_flow import RecordingSession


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


def test_russian_pair_callback_uses_same_editorial_catalog(tmp_path):
    async def scenario():
        visits = Visits()
        session = RecordingSession()
        bot = Bot("12345678:" + "x" * 35, session=session)
        patterns = PatternsCatalog(tmp_path / "patterns.sqlite3")
        dp = Dispatcher()
        dp.include_router(build_router(frozenset({20}), visits, patterns_catalog=patterns))
        visit = visits.put(20, "ru")
        visit.pair_mode = True
        visit.pair_dates = (date(2000, 2, 17), date(2000, 2, 1))
        user = {"id": 20, "is_bot": False, "first_name": "Fixture"}
        row = seed_patterns()["pairs"]["1-8"]
        required = (("conflict", "agreement"), ("family", "friendship"), ("work", "agreement"))
        try:
            for i, fields in enumerate(required):
                cb = {
                    "id": str(i), "from": user, "chat_instance": "fixture",
                    "data": f"pair:{visit.nonce}:{i}",
                    "message": {
                        "message_id": 4, "date": 1700000000,
                        "chat": {"id": 20, "type": "private"},
                        "from": user, "text": "fixture",
                    },
                }
                await dp.feed_update(bot, Update.model_validate(
                    {"update_id": i, "callback_query": cb}, context={"bot": bot},
                ))
                text = session.calls[-1].text
                assert row["title"] in text
                assert "Процентов совместимости нет" in text
                assert all(row[field] in text for field in fields)
                assert "17.02.2000" not in text
        finally:
            await bot.session.close()

    asyncio.run(scenario())
