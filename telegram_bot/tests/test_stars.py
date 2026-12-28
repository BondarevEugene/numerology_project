import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime

from aiogram import Bot, Dispatcher
from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerPreCheckoutQuery,
    SendDocument,
    SendInvoice,
    SendMessage,
)
from aiogram.types import Update
from cryptography.fernet import Fernet
from test_telegram_flow import RecordingSession

from numerology_bot.engine import calculate
from numerology_bot.monitoring import Metrics
from numerology_bot.stars import (
    MIN_AMOUNT,
    QUOTE_TTL,
    RESEND_TTL,
    Orders,
    Quote,
    Settings,
    parse_quote,
    pricing_endpoint,
)
from numerology_bot.stars_flow import StarsPDF
from numerology_bot.telegram import Visits, build_router

PDF = b"%PDF-1.4\nfictional-only\n"
TERMS = "https://merchant.example/terms-v1"
SUPPORT = "https://merchant.example/payment-support"
URL = "https://omni.example/api/internal/bots/numerologicsbot/pdf-pricing"


def test_strict_pricing_contract_and_endpoint():
    assert parse_quote({"enabled":True,"currency":"XTR","amount":10}) == Quote(True,10)
    for bad in (True, 1.5, 0, "10", 10001, None):
        assert parse_quote({"enabled":True,"currency":"XTR","amount":bad}) is None
    assert parse_quote({"enabled":1,"currency":"XTR","amount":10}) is None
    assert parse_quote({"enabled":False,"currency":"USD","amount":10}) is None
    assert pricing_endpoint(URL) == URL
    assert pricing_endpoint(URL + "?token=secret") is None
    assert pricing_endpoint(URL.replace("https", "http")) is None
    assert pricing_endpoint(URL.replace("omni.example", "user:pass@omni.example")) is None


def test_ledger_freezes_order_rejects_wrong_owner_currency_amount_and_duplicate(tmp_path):
    path = tmp_path / "orders.db"
    key = Fernet.generate_key().decode()
    now = [1000]
    ledger = Orders(path,key,clock=lambda: now[0])
    order = ledger.offer(7,"visit1","ru",37,TERMS,PDF)
    assert ledger.offer(7,"visit1","ru",37,TERMS,PDF) == order
    assert ledger.offer(7,"other","ru",37,TERMS,PDF) is None
    assert ledger.issue(order.id,7,38,TERMS) is None
    assert ledger.issue(order.id,7,37,TERMS).state == "issued"
    assert ledger.issue(order.id,7,37,TERMS).id == order.id
    assert not ledger.approve(order.id,8,"XTR",37,"q-1")
    assert not ledger.approve(order.id,7,"USD",37,"q-1")
    assert not ledger.approve(order.id,7,"XTR",38,"q-1")
    assert ledger.approve(order.id,7,"XTR",37,"q-1")
    assert ledger.approve(order.id,7,"XTR",37,"q-1")
    assert not ledger.approve(order.id,7,"XTR",37,"q-2")
    assert ledger.receipt(7) is None
    assert b"fictional-only" not in path.read_bytes()

    now[0] += QUOTE_TTL + 10
    restarted = Orders(path,key,clock=lambda: now[0])
    restarted.prune()
    assert restarted.offer(7,"other","ru",39,TERMS,PDF) is None
    assert restarted.settle(order.id,8,"XTR",37,"charge1") is None
    assert restarted.settle(order.id,7,"XTR",38,"charge1") is None
    assert restarted.settle(order.id,7,"XTR",37,"charge1")[1] is True
    assert restarted.receipt(7)[1] == PDF
    assert restarted.receipt(8,order.id) is None
    restarted.mark_delivered(7,order.id)
    assert restarted.settle(order.id,7,"XTR",37,"charge1")[1] is False
    assert restarted.settle(order.id,7,"XTR",37,"charge2") is None
    other = restarted.offer(8,"v","en",37,TERMS,PDF)
    restarted.issue(other.id, 8,37,TERMS)
    restarted.approve(other.id,8,"XTR",37,"q-3")
    assert restarted.settle(other.id,8,"XTR",37,"charge1") is None
    now[0] += RESEND_TTL
    restarted.prune()
    assert restarted.receipt(7)[1] is None
    assert restarted.refund_details(order.id) == (7,"charge1")
    assert restarted.mark_refunded(order.id,7,"XTR",37,"charge1")
    assert restarted.receipt(7) is None
    assert restarted.refund_details(order.id) is None


def test_off_default_reuses_free_path_and_official_disabled_is_free(tmp_path):
    async def scenario():
        count = []
        async def fetch(settings):
            count.append(settings)
            return Quote(False, MIN_AMOUNT)
        assert await StarsPDF(fetch=fetch).mode() == (False,None)
        assert count == []
        paid = StarsPDF(Settings(enabled=True),fetch=fetch)
        assert await paid.mode() == (False,None)
        assert len(count)==1
        async def outage(_):
            return None
        assert await StarsPDF(Settings(enabled=True),fetch=outage).mode() == (None,None)
        store = Orders(tmp_path / "orders.db",Fernet.generate_key().decode())
        async def enabled(_):
            return Quote(True,10)
        assert await StarsPDF(Settings(enabled=True,terms=TERMS),store,fetch=enabled).mode() == (None,None)
    asyncio.run(scenario())


def test_aiogram_purchase_restart_resend_and_price_change(tmp_path, monkeypatch):
    class PaymentsSession(RecordingSession):
        async def make_request(self, bot, method, timeout=None):
            if isinstance(method, AnswerPreCheckoutQuery):
                self.calls.append(method)
                return True
            return await super().make_request(bot,method,timeout)
    async def case():
        session=PaymentsSession()
        bot=Bot("12345678:" + "x"*35,session=session)
        source=[Quote(True,10)]
        async def fetch(_):
            return source[0]
        key=Fernet.generate_key().decode()
        path=tmp_path / "orders.db"
        settings=Settings(True,URL,"test",TERMS,SUPPORT)
        store=Orders(path,key)
        visits=Visits()
        visit=visits.put(20,"ru",calculate(date(1992,9,14)))
        dp=Dispatcher()
        metrics = Metrics()
        dp.include_router(build_router(frozenset({20}),visits,stars=StarsPDF(settings,store,fetch=fetch,metrics=metrics),
                                       metrics=metrics))
        seq=0
        def actor(user=20):
            return {"id":user,"is_bot":False,"first_name":"Test","language_code":"ru"}
        def message(user=20,**fields):
            return {"message_id":4,"date":int(datetime.now(UTC).timestamp()),
                    "chat":{"id":user,"type":"private"},"from":actor(user),**fields}
        async def incoming(dispatcher=dp,**payload):
            nonlocal seq
            seq+=1
            await dispatcher.feed_update(bot,Update.model_validate({"update_id":seq,**payload},context={"bot":bot}))
        async def callback(value,user=20):
            await incoming(callback_query={"id":str(seq),"from":actor(user),"chat_instance":"fixture",
                                           "data":value,"message":message(user,text="fixture")})
        async def checkout(payload,amount,query_id="q1",user=20):
            await incoming(pre_checkout_query={"id":query_id,"from":actor(user),"currency":"XTR",
                                                "total_amount":amount,"invoice_payload":payload})
        try:
            source[0]=None
            await callback(f"num:{visit.nonce}:download")
            assert isinstance(session.calls[-1],SendMessage) and "недоступна" in session.calls[-1].text
            assert not any(isinstance(x,(SendDocument,SendInvoice)) for x in session.calls)
            source[0]=Quote(True,10)
            await callback(f"num:{visit.nonce}:download")
            offer=session.calls[-1]
            assert "10 ⭐" in offer.text
            assert offer.reply_markup.inline_keyboard[0][0].url == TERMS
            action=offer.reply_markup.inline_keyboard[1][0].callback_data
            assert not any(isinstance(x,SendInvoice) for x in session.calls)
            source[0]=Quote(True,11)
            await callback(action)
            assert isinstance(session.calls[-1],SendMessage) and "цена изменилась" in session.calls[-1].text.lower()
            await callback(f"num:{visit.nonce}:download")
            action=session.calls[-1].reply_markup.inline_keyboard[1][0].callback_data
            await callback(action,user=21)
            assert isinstance(session.calls[-1],SendMessage)
            assert not any(isinstance(x,SendInvoice) for x in session.calls)
            await callback(action)
            invoice=session.calls[-1]
            assert isinstance(invoice,SendInvoice)
            assert invoice.currency=="XTR" and invoice.prices[0].amount==11
            assert invoice.provider_token=="" and invoice.start_parameter
            assert "1992" not in invoice.payload
            await checkout(invoice.payload,10)
            assert isinstance(session.calls[-1],AnswerPreCheckoutQuery) and not session.calls[-1].ok
            await checkout(invoice.payload,11,query_id="qbad",user=21)
            assert not session.calls[-1].ok
            await checkout(invoice.payload,11)
            assert session.calls[-1].ok
            await checkout(invoice.payload,11,query_id="q2")
            assert not session.calls[-1].ok
            assert not any(isinstance(x,SendDocument) for x in session.calls)

            resumed=Dispatcher()
            stopped=replace(settings,enabled=False)
            resumed.include_router(build_router(frozenset({21}),Visits(),
                                                  stars=StarsPDF(stopped,Orders(path,key),fetch=fetch,
                                                                 metrics=metrics),metrics=metrics))
            payload={"currency":"XTR","total_amount":11,"invoice_payload":invoice.payload,
                     "telegram_payment_charge_id":"charge-fake","provider_payment_charge_id":""}
            await incoming(resumed,message=message(successful_payment=payload))
            pdf=session.calls[-1]
            assert isinstance(pdf,SendDocument) and pdf.document.data.startswith(b"%PDF-")
            assert pdf.document.filename == "Numerology-portrait.pdf"
            assert invoice.payload in pdf.caption
            assert (metrics.pdf_delivered, metrics.pdf_failed) == (1, 0)
            send_count=sum(isinstance(x,SendDocument) for x in session.calls)
            await incoming(resumed,message=message(successful_payment=payload))
            assert sum(isinstance(x,SendDocument) for x in session.calls)==send_count
            await incoming(resumed,message=message(text="/mypdf " + invoice.payload))
            assert isinstance(session.calls[-1],SendDocument)
            await incoming(resumed,message=message(21,text="/mypdf " + invoice.payload))
            assert isinstance(session.calls[-1],SendMessage)
            assert (metrics.pdf_delivered, metrics.pdf_failed) == (2, 0)
            original_send = session.make_request
            with monkeypatch.context() as patch:
                async def interrupted(bot, method, timeout=None):
                    if isinstance(method, SendDocument):
                        raise OSError("fixture")
                    return await original_send(bot, method, timeout)
                patch.setattr(session, "make_request", interrupted)
                await incoming(resumed,message=message(text="/mypdf " + invoice.payload))
            assert (metrics.pdf_delivered, metrics.pdf_failed) == (2, 1)
            await incoming(resumed,message=message(text="/mypdf " + invoice.payload))
            assert (metrics.pdf_delivered, metrics.pdf_failed) == (3, 1)
            await incoming(resumed,message=message(text="/paysupport"))
            assert session.calls[-1].reply_markup.inline_keyboard[0][0].url == SUPPORT
            assert isinstance(session.calls[-1],SendMessage)
            assert any(isinstance(x,AnswerCallbackQuery) for x in session.calls)
        finally:
            await bot.session.close()
    asyncio.run(case())
