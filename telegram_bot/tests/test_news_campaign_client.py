"""Campaign worker receives a lease and never retries an ambiguous delivery."""
import asyncio

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMessage

from numerology_bot.news_campaign_client import CampaignClient, deliver_one
from numerology_bot.news_client import NewsClient
from numerology_bot.portal_bridge import PortalBridge

TICKET="t"*32
READY={"status":"ready","chat":12345,"article_id":7,"text":"Новость <literal>\n/notifications","label":"Открыть","locale":"ru"}


def test_worker_recheck_allowlist_and_ambiguous_no_retry():
    async def scenario():
        class Client:
            def __init__(self,ready):
                self.ready=ready
                self.calls=[]
            async def call(self,action,payload):
                self.calls.append((action,payload))
                if action=="claim":
                    return {"status":"claimed","ticket":TICKET}
                if action=="authorize":
                    return self.ready
                return {"status":"ok"}
        class Bot:
            def __init__(self,error=None):
                self.calls=[]
                self.error=error
            async def send_message(self,*args,**kw):
                self.calls.append((args,kw))
                if self.error:
                    raise self.error

        for ready,allowed,error,expected,attempts in (
            (READY,{12345},None,"sent",1),
            (READY,{999},None,"skipped",0),
            (READY,{12345},TimeoutError(),"unknown",1),
            (READY,{12345},TelegramForbiddenError(method=SendMessage(chat_id=12345,text="x"),message="blocked"),"blocked",1),
            (READY|{"chat":True},None,None,"skipped",0),
        ):
            client=Client(ready); bot=Bot(error)
            assert await deliver_one(bot,client,allowed)
            assert len(bot.calls)==attempts
            assert client.calls==[("claim",{}),("authorize",{"ticket":TICKET}),("receipt",{"ticket":TICKET,"state":expected})]
        client=Client({"status":"not_ready"}); bot=Bot()
        assert not await deliver_one(bot,client,None)
        assert not bot.calls and client.calls==[("claim",{}),("authorize",{"ticket":TICKET})]
    asyncio.run(scenario())


def test_worker_is_off_by_default_and_requires_matching_origins(monkeypatch):
    origin="https://portal.example.test"
    bridge=PortalBridge(origin,"a"*40); news=NewsClient(origin)
    assert CampaignClient.from_env(bridge,news) is None
    monkeypatch.setenv("NUMEROLOGY_NEWS_CAMPAIGN_TOKEN","Abcdef1234567_"*4)
    monkeypatch.delenv("NUMEROLOGY_NEWS_CAMPAIGN_WORKER",raising=False)
    assert not CampaignClient.from_env(bridge,news).worker_enabled
    monkeypatch.setenv("NUMEROLOGY_NEWS_CAMPAIGN_WORKER","1")
    assert CampaignClient.from_env(bridge,news).worker_enabled
    monkeypatch.setenv("NUMEROLOGY_NEWS_CAMPAIGN_ORIGIN","https://other.example.test")
    assert CampaignClient.from_env(bridge,news) is None
