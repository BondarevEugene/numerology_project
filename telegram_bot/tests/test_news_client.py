"""Actual Aiogram dispatcher plus mocked canonical HTTP, never sends Telegram traffic."""
import asyncio
import json
from datetime import UTC, datetime

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    SendDocument,
    SendMediaGroup,
    SendMessage,
    SendPhoto,
    SendVideo,
)
from aiogram.types import Chat, Message, Update

from numerology_bot import news_client
from numerology_bot.telegram import Visits, build_router


class RecordingSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls=[]

    async def close(self):
        pass

    async def stream_content(self,*args,**kwargs):
        yield b""

    async def make_request(self,bot,method,timeout=None):
        self.calls.append(method)
        if isinstance(method,AnswerCallbackQuery):
            return True
        result=Message(message_id=99,date=datetime.now(UTC),chat=Chat(id=20,type="private"),
                       text=getattr(method,"text",None)).as_(bot)
        return [result for _ in method.media] if isinstance(method,SendMediaGroup) else result


ITEM={"id":19,"slug":"test-news","title":"Новина 👋 <b>literal</b>","summary":"Опис",
      "locale":"uk","published_at":"2026-12-28T01:00:00+00:00","revision":"1a"*8,
      "text":"Розділ\n"+("🌐"*3000),"website":True,
      "media":[{"id":i,"title":f"Media {i}","alt":"<safe caption>","kind":kind,"mime":news_client.MIME[kind][0],"bytes":5}
               for i,kind in enumerate(("image","image","video","pdf"),1)],"albums":[[1,2]]}


def test_news_actual_dispatch_and_media(monkeypatch):
    async def scenario():
        paths=[]
        async def fake_read(self,path,maximum,*,mime=None):
            paths.append(path)
            if path=="/api/news/v1?lang=uk":
                return json.dumps({"version":1,"items":[{k:ITEM[k] for k in ("id","locale","title","summary","published_at")}]}).encode()
            if path=="/api/news/v1/19":
                return json.dumps({"version":1,"item":ITEM}).encode()
            if path.startswith("/api/news/v1/19/media/") and mime:
                return b"abcde"
            return None
        monkeypatch.setattr(news_client.NewsClient,"_read",fake_read)
        client=news_client.NewsClient("https://example.test")
        session=RecordingSession()
        bot=Bot("12345678:"+"x"*35,session=session)
        dp=Dispatcher()
        dp.include_router(build_router(frozenset({20}),Visits(),portal_url="https://example.test",news=client))
        seq=0
        async def incoming(text="/news",*,callback=None,sender=20,group=False):
            nonlocal seq
            seq+=1
            user={"id":sender,"is_bot":False,"first_name":"Test","language_code":"uk"}
            msg={"message_id":4,"date":1700000000,
                 "chat":{"type":"group" if group else "private","id":-100 if group else sender},
                 "from":user,"text":text}
            if callback:
                msg["from"]={"id":12345678,"is_bot":True,"first_name":"Bot"}
                payload={"callback_query":{"id":str(seq),"from":user,"chat_instance":"fake","data":callback,"message":msg}}
            else:
                payload={"message":msg}
            await dp.feed_update(bot,Update.model_validate({"update_id":seq,**payload},context={"bot":bot}))
        try:
            await incoming(group=True)
            assert not paths
            await incoming(sender=21)
            assert not paths
            await incoming()
            assert paths[-1].endswith("lang=uk")
            assert isinstance(session.calls[-1],SendMessage) and ITEM["title"] in session.calls[-1].text
            assert session.calls[-1].parse_mode is None
            await incoming(callback="news:item:19")
            assert "1 /" in session.calls[-1].text
            assert len(session.calls[-1].text.encode("utf-16-le"))//2<4096
            assert "example.test/articles/test-news" in str(session.calls[-1].reply_markup)
            await incoming(callback="news:page:19:"+ITEM["revision"]+":1")
            assert "2 /" in session.calls[-1].text
            await incoming(callback="news:media:19:"+ITEM["revision"])
            assert "news:file:19:" in str(session.calls[-1].reply_markup)
            prior=len(paths)
            await incoming(callback="news:file:19:"+"0"*16+":1")
            assert len(paths)==prior+1 and "змінилася" in session.calls[-1].text
            for mid,method in [(1,SendPhoto),(3,SendVideo),(4,SendDocument)]:
                await incoming(callback=f"news:file:19:{ITEM['revision']}:{mid}")
                assert isinstance(session.calls[-1],method)
                assert session.calls[-1].parse_mode is None and "<safe caption>" in session.calls[-1].caption
            await incoming(callback=f"news:album:19:{ITEM['revision']}:0")
            assert isinstance(session.calls[-1],SendMediaGroup) and len(session.calls[-1].media)==2
            await incoming(callback="news:list:en")
            assert "temporarily unavailable" in session.calls[-1].text.lower()
        finally:
            await bot.session.close()
    asyncio.run(scenario())


def test_contract_and_origin_reject_malformed_news(monkeypatch):
    assert news_client.validate_detail({"version":1,"item":ITEM},19)
    assert news_client.validate_detail({"version":1,"item":ITEM|{"slug":"../../secret"}},19) is None
    assert news_client.validate_detail({"version":1,"item":ITEM|{"media":[ITEM["media"][0]|{"bytes":99_000_000}]}},19) is None
    assert news_client.validate_detail({"version":1,"item":ITEM|{"albums":[[1,3]]}},19) is None
    for origin in ("http://portal.example","https://a@portal.example","https://portal.example/x","https://portal.example:5"):
        monkeypatch.setenv("NUMEROLOGY_NEWS_ORIGIN",origin)
        assert news_client.NewsClient.from_env() is None
    monkeypatch.delenv("NUMEROLOGY_NEWS_ORIGIN")
    assert news_client.NewsClient.from_env().origin==news_client.ORIGIN


def test_notifications_entrypoint_and_unsubscribe(monkeypatch):
    from numerology_bot.portal_bridge import PortalBridge

    async def scenario():
        requests=[]
        prefs={"news":"active","reminders":"pending"}
        async def call(self,action,payload):
            requests.append((action,payload))
            if payload["action"]=="disable":
                for topic in prefs if payload["topic"]=="all" else (payload["topic"],):
                    prefs[topic]="off"
            return {"status":"ok","preferences":dict(prefs)}
        monkeypatch.setattr(PortalBridge,"_call",call)
        bridge=PortalBridge("https://example.test","a"*40)
        session=RecordingSession()
        bot=Bot("12345678:"+"x"*35,session=session)
        dp=Dispatcher()
        dp.include_router(build_router(frozenset({20}),Visits(),portal_url="https://example.test",portal_bridge=bridge))
        seq=0
        async def incoming(text="/notifications",callback=None,sender=20,group=False):
            nonlocal seq
            seq+=1
            user={"id":sender,"is_bot":False,"first_name":"Tester","language_code":"uk"}
            msg={"message_id":4,"date":1700000000,"chat":{"type":"group" if group else "private","id":-100 if group else sender},
                 "from":user,"text":text}
            if callback:
                msg["from"]={"id":12345678,"is_bot":True,"first_name":"Bot"}
                payload={"callback_query":{"id":str(seq),"from":user,"chat_instance":"fake","data":callback,"message":msg}}
            else:
                payload={"message":msg}
            await dp.feed_update(bot,Update.model_validate({"update_id":seq,**payload},context={"bot":bot}))
        try:
            await incoming(group=True)
            await incoming(sender=21)
            assert not requests
            await incoming()
            assert "Мої сповіщення" in session.calls[-1].text
            assert "Згоду збережено" in session.calls[-1].text
            assert "notifications:off:news" in str(session.calls[-1].reply_markup)
            assert requests==[("notifications",{"telegram_id":20,"action":"status","topic":""})]
            await incoming(callback="notifications:off:news")
            assert "Вимкнено" in session.calls[-1].text
            assert "notifications:off:news" not in str(session.calls[-1].reply_markup)
            await incoming(callback="notifications:off:all")
            assert prefs=={"news":"off","reminders":"off"}
            assert "notifications:off:" not in str(session.calls[-1].reply_markup)
            assert "https://example.test/cabinet/notifications?lang=uk" in str(session.calls[-1].reply_markup)
            assert requests[-1]==("notifications",{"telegram_id":20,"action":"disable","topic":"all"})
        finally:
            await bot.session.close()
    asyncio.run(scenario())


def test_notification_delivery_connection_explicit_button(monkeypatch):
    from numerology_bot.portal_bridge import PortalBridge

    async def scenario():
        requests=[]
        connected=False
        async def call(self,action,payload):
            nonlocal connected
            requests.append((action,payload))
            if action=="notifications":
                return {"status":"ok","preferences":{"news":"active","reminders":"off"}}
            if payload["action"]=="connect":
                connected=True
            elif payload["action"]=="disconnect":
                connected=False
            return {"status":"connected" if connected else "disconnected"}
        monkeypatch.setattr(PortalBridge,"_call",call)
        session=RecordingSession()
        bot=Bot("12345678:"+"x"*35,session=session)
        dp=Dispatcher()
        dp.include_router(build_router(frozenset({20}),Visits(),portal_url="https://example.test",
                                        portal_bridge=PortalBridge("https://example.test","a"*40),campaign_delivery=True))
        seq=0
        async def incoming(callback=None):
            nonlocal seq
            seq+=1
            user={"id":20,"is_bot":False,"first_name":"Tester","language_code":"en"}
            msg={"message_id":4,"date":1700000000,"chat":{"type":"private","id":20},"from":user,"text":"/notifications"}
            payload={"message":msg}
            if callback:
                msg["from"]={"id":12345678,"is_bot":True,"first_name":"Bot"}
                payload={"callback_query":{"id":str(seq),"from":user,"chat_instance":"fake","data":callback,"message":msg}}
            await dp.feed_update(bot,Update.model_validate({"update_id":seq,**payload},context={"bot":bot}))
        try:
            await incoming()
            assert not connected and requests[-1]==("news-delivery",{"telegram_id":20,"action":"status"})
            assert "notifications:delivery:connect" in str(session.calls[-1].reply_markup)
            await incoming("notifications:delivery:connect")
            assert connected and requests[-1]==("news-delivery",{"telegram_id":20,"action":"connect"})
            assert "notifications:delivery:disconnect" in str(session.calls[-1].reply_markup)
            await incoming("notifications:delivery:disconnect")
            assert not connected and requests[-1]==("news-delivery",{"telegram_id":20,"action":"disconnect"})
        finally:
            await bot.session.close()
    asyncio.run(scenario())
