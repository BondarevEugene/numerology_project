import asyncio
from datetime import date
from io import BytesIO

from aiogram import Bot, Dispatcher
from aiogram.methods import SendDocument
from aiogram.types import Update
from pypdf import PdfReader
from test_telegram_flow import RecordingSession

from numerology_bot.engine import calculate
from numerology_bot.personality_v2 import KEYS, VISUAL, PersonalityCatalog
from numerology_bot.telegram import Visits, build_router


def test_extended_pdf_from_real_bot_handler_and_ru_only():
    async def scenario():
        visits = Visits()
        session = RecordingSession()
        bot = Bot("12345678:"+"x"*35, session=session)
        seen = []
        async def read(n, lang):
            seen.append((n, lang))
            return {"number": n, "locale": lang, "revision": 2, "title": "Тестовая редакция", "content": {
                "theme": "Тема", "motto": "Тема", "cycle": [{"number": x, "label": "Тема"} for x in (8, 2, 5)],
                "sections": {key: {"title": "Тема", "body": "Тестовый источник."} for key in KEYS},
                "visual": {key: "Тема" for key in VISUAL}}}
        dp = Dispatcher()
        dp.include_router(build_router(frozenset({20}), visits, personality_catalog=PersonalityCatalog(read)))
        user = {"id": 20, "is_bot": False, "first_name": "Fixture"}
        for seq, locale in enumerate(("ru", "uk"), 1):
            visit = visits.put(20, locale, calculate(date(2000, 2, 17)))
            cb = {"id": str(seq), "from": user, "chat_instance": "fixture", "data": f"num:{visit.nonce}:download",
                  "message": {"message_id": 4, "date": 1700000000, "chat": {"id": 20, "type": "private"},
                              "from": user, "text": "fixture"}}
            await dp.feed_update(bot, Update.model_validate({"update_id": seq, "callback_query": cb}, context={"bot": bot}))
            result = next(call for call in reversed(session.calls) if isinstance(call, SendDocument))
            assert len(PdfReader(BytesIO(result.document.data)).pages) == (10 if locale == "ru" else 4)
        assert seen == [(8, "ru")]
        await bot.session.close()
    asyncio.run(scenario())
