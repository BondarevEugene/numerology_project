import asyncio
from datetime import UTC, datetime
from io import BytesIO

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    SendDocument,
    SendMessage,
)
from aiogram.types import Chat, KeyboardButton, Message, ReplyKeyboardMarkup, Update
from pypdf import PdfReader

from numerology_bot.explorer import portal_link
from numerology_bot.i18n import LANGUAGES
from numerology_bot.monitoring import Metrics
from numerology_bot.telegram import (
    MAIN_CHOICES,
    NAV_LABELS,
    PORTAL_TAP,
    Visits,
    bottom_keys,
    build_router,
)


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
            assert [button.text for row in session.calls[-1].reply_markup.keyboard for button in row] == list(LANGUAGES.values())
            await incoming(LANGUAGES["uk"])
            keyboard = session.calls[-1].reply_markup
            assert isinstance(keyboard, ReplyKeyboardMarkup) and keyboard.is_persistent
            assert tuple(tuple(button.text for button in row) for row in keyboard.keyboard) == MAIN_CHOICES["uk"]
            await incoming("↓ PDF")
            assert "Спочатку" in session.calls[-1].text
            await incoming("⌂ Головне меню")
            assert MAIN_CHOICES["uk"][0][0] in str(session.calls[-1].reply_markup)
            await incoming("❔ Допомога")
            assert "menu:example" in str(session.calls[-1].reply_markup)
            await incoming("◉ Приклад")
            assert visits.get(20).sample
            await incoming("↓ PDF")
            assert isinstance(session.calls[-1], SendDocument)
            await incoming("🌐 Мова")
            assert LANGUAGES["ru"] in str(session.calls[-1].reply_markup)
            await incoming("↻ Старт")
            assert visits.get(20) is None
            assert LANGUAGES["uk"] in str(session.calls[-1].reply_markup)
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
            assert "Відкрити Numerology" in result.reply_markup.inline_keyboard[0][0].text
            assert "Символічні трактування не є психологічною діагностикою чи прогнозом." in result.caption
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



def test_genesis_bottom_only_order_and_native_primary_style():
    from numerology_bot.telegram import Visit, actions, menu_keys

    for lang in NAV_LABELS:
        menu = menu_keys(lang)
        wire = menu.model_dump(exclude_none=True)
        assert "inline_keyboard" not in wire
        assert tuple(tuple(b["text"] for b in row) for row in wire["keyboard"]) == MAIN_CHOICES[lang]
        assert all(b.keys() <= {"text", "style"} for row in wire["keyboard"] for b in row)
        if "style" in KeyboardButton.model_fields:
            assert wire["keyboard"][0][0]["style"] == "success"
            assert sum("style" in b for row in wire["keyboard"] for b in row) == 1
        reading = actions(Visit("synthetic", 9, lang), url="https://portal.example/")
        assert reading.inline_keyboard[0][0].callback_data == "num:synthetic:download"
        assert reading.inline_keyboard[-1][0].url == "https://portal.example/"


def test_portal_link_requires_bounded_https_without_credentials():
    assert portal_link("https://portal.example/numerology") == "https://portal.example/numerology"
    for raw in ("", "http://portal.example", "https://user@portal.example", "https://x.test:banana",
                "https://one.test with-spaces", "tg://resolve?domain=fake", "https://portal.example/" + "x" * 512):
        assert portal_link(raw) is None


async def _keyboard_interaction(lang, portal_url):
    session = RecordingSession()
    bot = Bot("12345678:" + "x" * 35, session=session)
    dispatcher = Dispatcher()
    visits = Visits()
    dispatcher.include_router(build_router(
        frozenset({20}), visits, portal_url=portal_url, pair_depth_catalog=None,
    ))
    seq = 0

    async def send(text=None, *, callback=None, markup=None):
        nonlocal seq
        seq += 1
        user = {"id": 20, "first_name": "Fixture", "is_bot": False, "language_code": lang}
        message = {"message_id": 30, "date": 1700000000, "from": user, "chat": {"type": "private", "id": 20},
                   "text": text or "fixture"}
        if markup is not None:
            message["reply_markup"] = markup
        update = {"message": message} if callback is None else {"callback_query": {
            "id": str(seq), "from": user, "chat_instance": "fixture", "data": callback, "message": message,
        }}
        await dispatcher.feed_update(bot, Update.model_validate({"update_id": seq, **update}, context={"bot": bot}))
        return session.calls[-1]

    def bottom(call, expected):
        assert isinstance(call, SendMessage) and isinstance(call.reply_markup, ReplyKeyboardMarkup)
        assert tuple(tuple(button.text for button in row) for row in call.reply_markup.keyboard) == expected

    try:
        bottom(await send("/start"), (tuple(LANGUAGES.values()),))
        bottom(await send(LANGUAGES[lang]), MAIN_CHOICES[lang])
        help_card = await send(MAIN_CHOICES[lang][2][1])
        assert [key.callback_data for line in help_card.reply_markup.inline_keyboard for key in line] == ["menu:example"]
        example = await send(callback="menu:example")
        assert visits.get(20).sample
        assert example.reply_markup.inline_keyboard[0][0].callback_data.endswith(":download")
        bottom(await send(NAV_LABELS[lang][1]), MAIN_CHOICES[lang])

        portal = await send(PORTAL_TAP)
        if portal_url:
            assert sum(len(line) for line in portal.reply_markup.inline_keyboard) == 1
            assert portal.reply_markup.inline_keyboard[0][0].url == portal_url
        else:
            assert portal.reply_markup is None
        assert "17.02.2001" not in portal.text

        bottom(await send(MAIN_CHOICES[lang][0][0]), ((NAV_LABELS[lang][1],),))
        result = await send("17.02.2001")
        assert result.reply_markup.inline_keyboard[0][0].callback_data.endswith(":download")
        assert isinstance(await send(callback=result.reply_markup.inline_keyboard[0][0].callback_data), SendDocument)
        bottom(await send(NAV_LABELS[lang][1]), MAIN_CHOICES[lang])
        bottom(await send(MAIN_CHOICES[lang][1][0]), ((NAV_LABELS[lang][1],),))
        first_date = await send("17.02.2001")
        if lang == "ru":
            # The existing reply keyboard remains visible under the new
            # explicit second-date consent card.
            consent_button = first_date.reply_markup.inline_keyboard[0][0]
            assert consent_button.callback_data.endswith(":consent")
            await send(callback=consent_button.callback_data)
        else:
            bottom(first_date, ((NAV_LABELS[lang][1],),))
        compatibility = await send("23.03.2000")
        assert len(compatibility.reply_markup.inline_keyboard) == (5 if lang == "ru" else 3)
        bottom(await send(NAV_LABELS[lang][1]), MAIN_CHOICES[lang])

        # An already delivered legacy main menu keeps dispatching old callbacks.
        old = {"inline_keyboard": [[{"text": MAIN_CHOICES[lang][0][0], "callback_data": "menu:create"}],
                                   [{"text": MAIN_CHOICES[lang][1][0], "callback_data": "menu:pair"}]]}
        before = len(session.calls)
        bottom(await send(callback="menu:create", markup=old), ((NAV_LABELS[lang][1],),))
        assert any(type(call).__name__ == "EditMessageReplyMarkup" for call in session.calls[before:])
    finally:
        await bot.session.close()


def test_one_bottom_main_keyboard_through_real_aiogram_for_each_language():
    for lang in LANGUAGES:
        asyncio.run(_keyboard_interaction(lang, "https://portal.example/closed"))
    asyncio.run(_keyboard_interaction("ru", ""))
