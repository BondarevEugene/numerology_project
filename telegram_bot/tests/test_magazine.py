import asyncio
import json
from io import BytesIO

import pytest
from aiogram import Bot, Dispatcher
from aiogram.methods import SendDocument, SendPhoto
from aiogram.types import ReplyKeyboardMarkup, Update
from PIL import Image
from pypdf import PdfReader
from test_telegram_flow import RecordingSession

from numerology_bot.cycle import CALENDAR_METHOD_SOURCE, personal_year
from numerology_bot.first_step import SOURCE_URL
from numerology_bot.first_step import WORDS as STEP_WORDS
from numerology_bot.guide_catalog import ASSET, QUERY, GuideCatalog, bundled, validate
from numerology_bot.i18n import LANGUAGES
from numerology_bot.magazine import COPY
from numerology_bot.portal_bridge import PortalBridge
from numerology_bot.telegram import MAIN_CHOICES, Visits, build_router

PORTAL = "https://portal.example/closed"
BIO = "https://www.nps.gov/people/example.htm"
LOCALES = ("ru", "uk", "en")


def payload():
    return {"story": {"name": "Fixture biography", "dob_display": "01.01.1900", "hook": "A specific moment.",
                      "body": "A sourced account of a documented choice.", "question": "What matters here?",
                      "source_url": BIO, "source_label": "Fixture source"},
            "scene": {"question": "Three constraints and one decision.", "skill": "Tradeoff",
                      "if_then": "If work stops, ask one question.", "observe": "A concrete reply.",
                      "choices": [{"label": "Act now", "feedback": "Result A / cost A."},
                                  {"label": "Check first", "feedback": "Result B / cost B."},
                                  {"label": "Pause for a minute", "feedback": "Result C / cost C."}]}}


@pytest.mark.parametrize("bad", ["https://www.nps.gov.evil.test/a", "http://www.nps.gov/a",
                                "https://login@www.nps.gov/a", "https://www.nps.gov/a?redirect=x",
                                "https://www.nps.gov/a#redirect", "https://www.nps.gov:443/a",
                                "https://www.nps.gov/a\\b", "https://www.nps.gov/"])
def test_source_uses_strict_primary_hosts(bad):
    item = payload()
    item["story"]["source_url"] = bad
    if bad == "https://www.nps.gov/":
        assert validate(item) is not None
    else:
        assert validate(item) is None
    assert validate(payload()) is not None


def test_complete_selected_locales_have_independent_complete_assets():
    rows = json.loads(ASSET.read_text(encoding="utf-8"))
    assert len(rows) == 27
    assert set(bundled()) == {(number, locale) for number in range(1, 10) for locale in LOCALES}
    for number in range(1, 10):
        assert len({bundled()[number, locale].story.body for locale in LOCALES}) == 3


def test_magazine_remote_can_fail_without_loading_different_locale_or_affecting_recovery():
    async def scenario():
        seen = []
        read_value = [None]
        now = [100.0]
        item = validate(payload())

        async def reader(number, locale):
            seen.append((number, locale))
            if read_value[0] is None:
                raise RuntimeError("table not yet migrated")
            return read_value[0]

        catalog = GuideCatalog(reader, clock=lambda: now[0], fallback=lambda: {(8, "en"): item})
        assert await catalog.get(8, "en") == item
        assert await catalog.get(8, "ru") is None
        assert seen == [(8, "en")]
        now[0] += 31
        changed = payload()
        changed["story"]["name"] = "New edition fixture"
        read_value[0] = {"content": changed}
        assert (await catalog.get(8, "en")).story.name == "New edition fixture"
        assert "WHERE number = %s AND locale = %s" in QUERY
        assert "date" not in QUERY
    asyncio.run(scenario())


@pytest.mark.parametrize("locale", LOCALES)
def test_real_bot_magazine_story_scene_behavior_without_dob_and_cycle_with_pdf(locale):
    async def scenario():
        now = [100.0]
        session = RecordingSession()
        bot = Bot("12345678:" + "x" * 35, session=session)
        dispatcher = Dispatcher()
        visits = Visits(clock=lambda: now[0])
        calls = []

        async def read(number, language):
            calls.append((number, language))
            return {"content": payload()}

        dispatcher.include_router(build_router(
            frozenset({20}), visits, portal_url=PORTAL,
            guide_catalog=GuideCatalog(read, fallback=dict),
            portal_bridge=PortalBridge("https://portal.example", "a" * 40),
        ))
        seq = 0

        async def incoming(text=None, *, cb=None, user=20, markup=None, group=False):
            nonlocal seq
            seq += 1
            actor = {"id": user, "first_name": "Fixture", "is_bot": False, "language_code": locale}
            message = {"message_id": 11, "date": 1700000000, "from": actor,
                       "chat": {"id": -921 if group else user, "type": "group" if group else "private"},
                       "text": text or "fixture"}
            if markup:
                message["reply_markup"] = markup.model_dump(exclude_none=True)
            data = {"message": message} if cb is None else {
                "callback_query": {"id": str(seq), "from": actor, "chat_instance": "fixture",
                                   "data": cb, "message": message}}
            await dispatcher.feed_update(bot, Update.model_validate({"update_id": seq, **data}, context={"bot": bot}))
            return session.calls[-1]

        def keys(result):
            return [button for line in result.reply_markup.inline_keyboard for button in line]

        local = COPY[locale]
        try:
            await incoming("/start")
            await incoming(LANGUAGES[locale])
            result = await incoming(MAIN_CHOICES[locale][0][1])
            state = visits.get(20)
            assert state.profile is None and not calls
            assert local.situation in result.text
            prefix = f"mag:{state.nonce}:"
            result = await incoming(cb=prefix+"block0")
            assert local.past in result.text
            result = await incoming(cb=prefix+"act2")
            assert local.outcomes[2] in result.text
            assert local.plans[0][0] in result.text and local.plans[0][1] in result.text
            assert PORTAL in [key.url for key in keys(result)]
            result = await incoming(cb=prefix+"back")
            assert isinstance(result.reply_markup, ReplyKeyboardMarkup)
            result = await incoming(MAIN_CHOICES[locale][0][1])
            assert local.outcomes[2] in result.text  # resume without any DOB or remote query

            await incoming(cb="menu:create")
            result = await incoming("17.02.2001")
            state = visits.get(20)
            prefix = f"mag:{state.nonce}:"
            download = f"num:{state.nonce}:download"
            assert keys(result)[0].callback_data == download
            assert state.profile.archetype == 8 and not calls
            pdf = await incoming(cb=download)
            assert isinstance(pdf, SendDocument)
            pages = PdfReader(BytesIO(pdf.document.data)).pages
            recap = next(page for page in pages if STEP_WORDS[locale].title in page.extract_text())
            assert local.outcomes[2] in recap.extract_text()
            assert local.plans[0][1] in recap.extract_text()
            assert "17.02.2001" not in recap.extract_text()
            assert any(link.get_object().get("/A", {}).get("/URI") == SOURCE_URL
                       for link in recap["/Annots"])
            assert any(link.get_object().get("/A", {}).get("/URI") == PORTAL
                       for page in pages for link in page.get("/Annots", ()))

            result = await incoming(cb=prefix+"story")
            assert all(word in result.text for word in ("Fixture biography", "01.01.1900", local.story_disclaimer))
            assert [button.url for button in keys(result) if button.url] == [BIO]
            assert calls == [(8, locale)]
            result = await incoming(cb=prefix+"scene")
            assert len([button for button in keys(result) if (button.callback_data or "").startswith(prefix+"pick")]) == 3
            result = await incoming(cb=prefix+"pick1")
            assert "Result B / cost B." in result.text and local.evidence in result.text
            assert (state.journal.blocker, state.journal.act) == (0, 2)  # fictional choice cannot change the plan
            assert any(button.callback_data == prefix+"behavior" for button in keys(result))
            assert calls == [(8, locale)]
            result = await incoming(cb=prefix+"year")
            assert local.year in result.text and state.journal.year[0] == personal_year(state.profile.birth)[0]
            assert any(button.callback_data == prefix+"calendar" for button in keys(result))
            assert "https://portal.example/cabinet/cycles" in [button.url for button in keys(result)]
            graphic = await incoming(cb=prefix+"wheel")
            assert isinstance(graphic, SendPhoto)
            assert Image.open(BytesIO(graphic.photo.data)).size == (720, 720)
            assert "2001" not in graphic.caption and "17.02" not in graphic.caption
            result = await incoming(cb=prefix+"calendar")
            assert "UTC" in result.text and "2001" not in result.text
            assert CALENDAR_METHOD_SOURCE in [button.url for button in keys(result)]
            assert "https://portal.example/cabinet/cycles" in [button.url for button in keys(result)]
            result = await incoming(cb=prefix+"back")
            assert keys(result)[0].callback_data == download
            assert isinstance(await incoming(cb=download), SendDocument)

            await incoming(cb=prefix+"behavior")
            await incoming(cb=prefix+"redo")
            plain = await incoming(cb=download)
            plain_pages = PdfReader(BytesIO(plain.document.data)).pages
            if locale == "ru":
                # The optional final portal link page remains, but answers
                # and the first-step recap have been removed.
                assert len(plain_pages) == len(pages)
                assert not any(local.outcomes[2] in page.extract_text() for page in plain_pages)
            else:
                assert len(plain_pages) == len(pages) - 1

            # Other users/groups cannot act on a private portrait, and erased
            # visits and old callbacks cannot recover a date or previous choices.
            previous_markup = result.reply_markup
            before = len(calls)
            await incoming(cb=prefix+"story", user=21)
            await incoming(cb=prefix+"story", group=True)
            assert len(calls) == before
            await incoming("/forget")
            assert visits.get(20) is None
            result = await incoming(cb=prefix+"story", markup=previous_markup)
            assert "17.02.2001" not in result.text and "Fixture biography" not in result.text
        finally:
            await bot.session.close()
    asyncio.run(scenario())
