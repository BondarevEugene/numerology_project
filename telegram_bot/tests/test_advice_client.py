import asyncio
from unittest.mock import AsyncMock

from numerology_bot.advice_client import confirm, deliver_one, hours, numbers


def test_subscription_confirmation_buttons():
    assert numbers().inline_keyboard[0][0].callback_data=="advice:number:1"
    assert hours(8).inline_keyboard[0][0].callback_data=="advice:confirm:8:08"
    assert confirm(8,"08").inline_keyboard[0][0].callback_data=="advice:on:8:08"


def test_worker_no_retry_and_pilot_filter():
    async def check():
        for allowed,fail,state in ((None,False,"sent"),(None,True,"unknown"),(frozenset({2}),False,"skipped")):
            task={"status":"ready","chat":1,"ticket":"T"*32,"text":"Практика"}
            client=AsyncMock()
            client.call.side_effect=[task,{"status":"ok"}]
            bot=AsyncMock()
            if fail:
                bot.send_message.side_effect=TimeoutError()
            assert await deliver_one(bot,client,allowed)
            assert bot.send_message.call_count==int(state!="skipped")
            assert client.call.call_args_list[-1].args==("ack",{"ticket":"T"*32,"state":state})
    asyncio.run(check())
