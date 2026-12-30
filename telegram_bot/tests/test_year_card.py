"""Drive actual aiogram routers without reaching Telegram."""
import asyncio
from datetime import date

from aiogram import Bot, Dispatcher
from aiogram.methods import SendDocument, SendMessage
from aiogram.types import Update
from test_telegram_flow import RecordingSession

from numerology_bot.engine import calculate
from numerology_bot.telegram import MAIN_CHOICES, Visits, build_router
from numerology_bot.year_card import campaign_year, phase_for


def test_year_deeplink_and_current_reading():
    async def scenario():
        session=RecordingSession()
        bot=Bot("12345678:"+"x"*35,session=session)
        visits=Visits()
        dp=Dispatcher()
        dp.include_router(build_router(frozenset({20}), visits, portal_url="https://portal.example/numerology/"))
        actor={"id":20,"is_bot":False,"first_name":"Test","language_code":"uk"}
        message={"message_id":4,"date":1700000000,"chat":{"type":"private","id":20},"from":actor}
        seq=0

        async def incoming(text=None, callback=None):
            nonlocal seq
            seq+=1
            if callback:
                payload={"callback_query":{"id":str(seq),"from":actor,"chat_instance":"fake","data":callback,
                                           "message":{**message,"text":"year"}}}
            else:
                payload={"message":{**message,"text":text}}
            await dp.feed_update(bot,Update.model_validate({"update_id":seq,**payload},context={"bot":bot}))

        try:
            await incoming("/start year")
            result=session.calls[-1]
            assert isinstance(result,SendMessage)
            assert "Мій рік" in result.text
            assert result.reply_markup.inline_keyboard[0][0].url=="https://portal.example/year?lang=uk&source=telegram"
            assert visits.get(20) is None
            visit=visits.put(20,"ru",calculate(date(1990,5,17)))
            await incoming(MAIN_CHOICES["ru"][-1][0])
            assert visits.get(20) is visit
            button=session.calls[-1].reply_markup.inline_keyboard[-1][0]
            assert button.callback_data=="annual:"+visit.nonce
            await incoming(callback=button.callback_data)
            result=session.calls[-1]
            assert isinstance(result,SendDocument)
            assert result.document.filename==f"Numerology-{campaign_year()}-{phase_for(17,5,campaign_year())}.png"
            assert "1990" not in result.caption
            visits.forget(20)
            await incoming(callback=button.callback_data)
            assert not isinstance(session.calls[-1],SendDocument)
        finally:
            await bot.session.close()

    asyncio.run(scenario())
