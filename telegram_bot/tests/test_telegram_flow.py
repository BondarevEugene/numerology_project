import asyncio
from datetime import UTC, datetime
from io import BytesIO

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageText,
    SendDocument,
    SendMessage,
)
from aiogram.types import Chat, Message, ReplyKeyboardMarkup, Update
from pypdf import PdfReader

from numerology_bot.explorer import portal_link
from numerology_bot.monitoring import Metrics
from numerology_bot.telegram import NAV_LABELS, Visits, bottom_keys, build_router


class RecordingSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def close(self):
        pass

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, AnswerCallbackQuery):
            return True
        data = Message(message_id=99, date=datetime.now(UTC),
                       chat=Chat(id=20, type="private"), text=getattr(method, "text", ""))
        return data.as_(bot)


def test_real_aiogram_handlers_from_language_to_pdf_and_expiry(monkeypatch):
    async def scenario():
        now = [100.0]
        visits = Visits(clock=lambda: now[0])
        session = RecordingSession()
        bot = Bot("12345678:" + "x" * 35, session=session)
        dp = Dispatcher()
        metrics = Metrics()
        dp.include_router(build_router(frozenset({20}), visits, portal_url="https://portal.example/", metrics=metrics))
        seq = 0

        def actor(i):
            return {"id": i, "is_bot": False, "first_name": "Tester"}

        async def incoming(text=None, *, callback=None, sender=20, group=False, markup=None, language_code=None):
            nonlocal seq
            seq += 1
            surface = {"message_id": 4, "date": 1700000000,
                       "chat": {"type": "group" if group else "private", "id": -100 if group else sender},
                       "from": actor(sender), "text": text or "menu"}
            if markup:
                surface["reply_markup"] = markup.model_dump(exclude_none=True)
            if callback:
                user = actor(sender)
                if language_code:
                    user["language_code"] = language_code
                payload = {"callback_query": {"id": str(seq), "from": user,
                            "chat_instance": "fake", "data": callback, "message": surface}}
            else:
                payload = {"message": surface}
            await dp.feed_update(bot, Update.model_validate({"update_id": seq, **payload}, context={"bot": bot}))
        try:
            await incoming("/start", group=True)
            assert not session.calls
            await incoming("/start", sender=21)
            assert "Private pilot" in session.calls[-1].text
            await incoming("/start")
            assert isinstance(session.calls[-1], SendMessage)
            assert [row[0].callback_data for row in session.calls[-1].reply_markup.inline_keyboard] == [
                "language:uk", "language:ru", "language:en",
            ]
            await incoming(callback="language:uk")
            assert isinstance(session.calls[-2], EditMessageText)
            assert "Дізнатися психотип" in str(session.calls[-2].reply_markup)
            keyboard = session.calls[-1].reply_markup
            assert isinstance(keyboard, ReplyKeyboardMarkup) and keyboard.is_persistent
            assert [button.text for row in keyboard.keyboard for button in row] == [NAV_LABELS["uk"][1]]
            await incoming("↓ PDF")
            assert "Спочатку" in session.calls[-1].text
            await incoming("⌂ Головне меню")
            assert "Дізнатися психотип" in str(session.calls[-1].reply_markup)
            await incoming("❔ Допомога")
            assert "menu:example" in str(session.calls[-1].reply_markup)
            await incoming("◉ Приклад")
            assert visits.get(20).sample
            await incoming("↓ PDF")
            assert isinstance(session.calls[-1], SendDocument)
            await incoming("🌐 Мова")
            assert "language:ru" in str(session.calls[-1].reply_markup)
            await incoming("↻ Старт")
            assert visits.get(20) is None
            assert "language:uk" in str(session.calls[-1].reply_markup)
            await incoming("✦ Створити портрет", group=True)
            assert visits.get(20) is None
            await incoming("✦ Створити портрет", sender=21)
            assert "Private pilot" in session.calls[-1].text
            await incoming("✦ Створити портрет")
            assert visits.get(20).profile is None
            await incoming("31.04.2000")
            assert "Перевір дату" in session.calls[-1].text
            await incoming("14.09.1992")
            assert "Психотип за датою" in session.calls[-1].text
            nonce = visits.get(20).nonce
            portrait_markup = session.calls[-1].reply_markup
            assert session.calls[-1].reply_markup.inline_keyboard[-1][0].url == "https://portal.example/"
            await incoming(callback=f"num:{nonce}:topics")
            assert "Розбір за темами" in session.calls[-1].text
            for i in range(5):
                await incoming(callback=f"num:{nonce}:topic{i}")
                assert f"{i + 1}/5" in session.calls[-1].text
                assert "Що спробувати" in session.calls[-1].text
                topic_rows = session.calls[-1].reply_markup.inline_keyboard
                assert [row[0].callback_data for row in topic_rows] == [
                    f"num:{nonce}:topics", f"num:{nonce}:brief",
                ]
                await incoming(callback=topic_rows[0][0].callback_data)
            await incoming(callback=f"num:{nonce}:details")
            assert "Самоспостереження" in str(session.calls[-1].reply_markup)
            await incoming(callback=f"num:{nonce}:observe")
            assert "1/3" in session.calls[-1].text
            for i in range(3):
                await incoming(callback=f"num:{nonce}:answer:{i}:4")
            assert "Це твої відповіді" in session.calls[-1].text
            await incoming(callback=f"num:{nonce}:download")
            result = session.calls[-1]
            assert isinstance(result, SendDocument)
            assert result.document.data.startswith(b"%PDF-")
            assert result.reply_markup.inline_keyboard[0][0].url == "https://portal.example/"
            assert "Побудувати мій маршрут" in result.reply_markup.inline_keyboard[0][0].text
            assert "а не за датою народження" in result.caption
            pdf = PdfReader(BytesIO(result.document.data))
            [annotation] = pdf.pages[-1]["/Annots"]
            assert annotation.get_object()["/A"]["/URI"] == "https://portal.example/"
            assert (metrics.pdf_delivered, metrics.pdf_failed) == (2, 0)

            with monkeypatch.context() as patch:
                def bad_render(*args, **kwargs):
                    raise RuntimeError("fixture")
                patch.setattr("numerology_bot.telegram.render_pdf", bad_render)
                await incoming(callback=f"num:{nonce}:download")
            assert (metrics.pdf_delivered, metrics.pdf_failed) == (2, 1)
            with monkeypatch.context() as patch:
                original_send = session.make_request

                async def bad_send(bot, method, timeout=None):
                    if isinstance(method, SendDocument):
                        raise OSError("fixture")
                    return await original_send(bot, method, timeout)
                patch.setattr(session, "make_request", bad_send)
                await incoming(callback=f"num:{nonce}:download")
            assert (metrics.pdf_delivered, metrics.pdf_failed) == (2, 2)
            now[0] += 900
            await incoming(callback=f"num:{nonce}:download", markup=portrait_markup, language_code="en")
            assert (metrics.pdf_delivered, metrics.pdf_failed) == (2, 2)
            await incoming(callback=f"num:{nonce}:topics", markup=portrait_markup, language_code="en")
            prompt = session.calls[-1]
            assert isinstance(prompt, SendMessage) and "більше немає" in prompt.text
            assert visits.get(20) is None
            button = prompt.reply_markup.inline_keyboard[0][0]
            assert button.text == "Ввести дату знову" and button.callback_data == "recover:portrait:uk"
            await incoming(callback=button.callback_data)
            assert "Введи дату народження" in session.calls[-1].text
            await incoming("14.09.1992")
            new_nonce = visits.get(20).nonce
            assert new_nonce != nonce
            await incoming(callback=f"num:{new_nonce}:topics")
            assert "Розбір за темами" in session.calls[-1].text

            await incoming(callback="language:ru")
            await incoming("17.07.1988")
            portrait_markup = session.calls[-1].reply_markup.model_copy(deep=True)
            old = visits.get(20).nonce
            portrait_markup.inline_keyboard[0][0].text = "◉ Изучить портрет"
            await incoming("↻ Старт")  # Simulates loss of active state.
            await incoming(callback=f"num:{old}:topics", markup=portrait_markup, language_code="uk")
            assert session.calls[-1].text == "Этого разбора психотипа больше нет в памяти бота."
            assert session.calls[-1].reply_markup.inline_keyboard[0][0].text == "Ввести дату снова"
            assert visits.get(20) is None

            await incoming("◇ Сумісність дат")
            assert "1/3" in session.calls[-1].text
            await incoming("31.02.1991")
            assert "Перевір дату" in session.calls[-1].text
            assert not visits.get(20).pair_dates
            await incoming("14.09.1992")
            assert "2/3" in session.calls[-1].text
            await incoming("11.04.1987")
            assert "3/3" in session.calls[-1].text
            pair_nonce = visits.get(20).nonce
            for i, theme in enumerate(("Спілкування", "Близькість і межі", "Спільні плани")):
                await incoming(callback=f"pair:{pair_nonce}:{i}")
                result = session.calls[-1]
                assert theme in result.text
                assert "14.09.1992" in result.text and "11.04.1987" in result.text
                assert "Без відсотків сумісності" in result.text
                assert result.reply_markup.inline_keyboard[-1][0].url == "https://portal.example/"
                await incoming(callback=f"pair:{pair_nonce}:choose")
                assert "3/3" in session.calls[-1].text
            await incoming("/forget")
            assert visits.get(20) is None
            await incoming(callback=f"pair:{pair_nonce}:0")
            assert session.calls[-1].text.endswith("Choose a language")
            assert session.calls[-1].reply_markup.inline_keyboard[0][0].callback_data == "recover:pair:uk"
            await incoming(callback="recover:pair:uk")
            assert visits.get(20).pair_mode
            assert not visits.get(20).pair_dates
            assert "1/3" in session.calls[-1].text
            await incoming(callback=f"num:{old}:topics", sender=21, markup=portrait_markup)
            assert isinstance(session.calls[-1], AnswerCallbackQuery) and session.calls[-1].show_alert
        finally:
            await bot.session.close()

    asyncio.run(scenario())



def test_bottom_keyboards_cover_every_language():
    for lang, labels in NAV_LABELS.items():
        markup = bottom_keys(lang)
        assert markup.resize_keyboard and markup.is_persistent
        assert tuple(button.text for row in markup.keyboard for button in row) == (labels[1],)



def test_genesis_menu_order_and_portal_privacy():
    from numerology_bot.telegram import Visit, actions, menu_keys

    for lang in NAV_LABELS:
        menu = menu_keys(lang, "https://portal.example/")
        assert [row[0].callback_data for row in menu.inline_keyboard[:5]] == [
            "menu:create", "menu:pair", "menu:example", "menu:practice", "menu:help",
        ]
        assert menu.inline_keyboard[0][0].text.startswith("🧠 ")
        assert menu.inline_keyboard[1][0].text.startswith("🤝 ")
        assert menu.inline_keyboard[4][1].text.startswith("🌐 ")
        cta = menu.inline_keyboard[-1][0]
        assert cta.text.startswith("🧬 GENESIS")
        assert cta.url == "https://portal.example/" and cta.callback_data is None
        reading = actions(Visit("synthetic", 9, lang), url=cta.url)
        assert reading.inline_keyboard[0][0].callback_data == "num:synthetic:download"
        assert [r[0].callback_data for r in reading.inline_keyboard[1:5]] == [
            "mag:synthetic:story", "mag:synthetic:scene", "mag:synthetic:behavior", "mag:synthetic:year",
        ]
        assert any(b.callback_data == "num:synthetic:topics" for r in reading.inline_keyboard for b in r)
        assert reading.inline_keyboard[-1][0].url == cta.url
        assert all(button.url is None for row in menu_keys(lang).inline_keyboard for button in row)


def test_portal_link_requires_bounded_https_without_credentials():
    assert portal_link("https://portal.example/numerology") == "https://portal.example/numerology"
    for raw in ("", "http://portal.example", "https://user@portal.example", "https://x.test:banana",
                "https://one.test with-spaces", "tg://resolve?domain=fake", "https://portal.example/" + "x" * 512):
        assert portal_link(raw) is None
