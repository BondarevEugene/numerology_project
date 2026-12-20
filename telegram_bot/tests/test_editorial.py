import asyncio
from datetime import date
from io import BytesIO

import pytest
from aiogram import Bot, Dispatcher
from aiogram.methods import SendDocument
from aiogram.types import Update
from pypdf import PdfReader
from test_telegram_flow import RecordingSession

from numerology_bot import editorial
from numerology_bot.engine import calculate
from numerology_bot.pdf_report import render_pdf
from numerology_bot.report import report_content
from numerology_bot.telegram import Visits, build_router

PORTAL = "https://portal.example/"
FICTIONAL_DATE = date(1992, 9, 14)
MARKERS = {"ru": "Заметка о подходе", "uk": "Нотатка про підхід", "en": "Reflection on an approach"}


def row(number, locale):
    return {"number": number, "locale": locale, "title": MARKERS[locale],
            "describing": (MARKERS[locale] + ". ") * 10,
            "action_power": MARKERS[locale] + " 1.",
            "shadow_side": MARKERS[locale] + " 2.",
            "growth_point": MARKERS[locale] + " 3."}


def test_dsn_readonly_verified_and_only_two_bound_parameters(monkeypatch):
    calls = []

    class Connection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, *args):
            calls.append(args)
            return self

        async def fetchone(self):
            return row(4, "ru")

    async def connect(**kw):
        assert kw["sslmode"] == "verify-full"
        assert kw["sslrootcert"] == "system"
        assert kw["channel_binding"] == "require"
        return Connection()

    monkeypatch.setattr(editorial.AsyncConnection, "connect", connect)
    monkeypatch.setenv("NUMEROLOGY_EDITORIAL_DATABASE_URL",
                      "postgresql://reader:fixture@neon.example/editorial?sslmode=require&channel_binding=require")
    catalog = editorial.EditorialCatalog.from_env()
    assert asyncio.run(catalog.get(4, "ru")).title == MARKERS["ru"]
    assert calls == [("SET TRANSACTION READ ONLY",), ("SET LOCAL statement_timeout = '1000ms'",),
                     (editorial.QUERY, (4, "ru"))]
    assert "public.numerologics_editorial_v1" in editorial.QUERY


def test_if_database_missing_timeout_invalid_and_cache_no_mixed_languages(monkeypatch, caplog):
    async def case():
        now = [1000.0]
        clock = lambda: now[0]
        calls = []
        mode = ["valid"]

        async def read(number, lang):
            calls.append((number, lang))
            if mode[0] == "timeout":
                await asyncio.sleep(60)
            if mode[0] == "error":
                raise ValueError("sensitive-dsn-marker")
            if mode[0] == "missing":
                return None
            if mode[0] == "wrong_language":
                return row(number, "ru")
            if mode[0] == "invalid":
                return dict(row(number, lang), title="x" * 45)
            return row(number, lang)

        catalog = editorial.EditorialCatalog(read, clock=clock, timeout=.005)
        assert await catalog.get(True, "ru") is None
        assert await catalog.get(1, "ua") is None
        assert calls == []
        archived = await catalog.get(2, "en")
        assert archived == await catalog.get(2, "en")
        assert calls == [(2, "en")]
        now[0] += editorial.CACHE_TTL + 1
        for problem in ("missing", "wrong_language", "invalid", "timeout", "error"):
            mode[0] = problem
            assert await catalog.get(2, "en") is None
            n = len(calls)
            assert await catalog.get(2, "en") is None and len(calls) == n
            if problem in ("timeout", "error"):
                assert await catalog.get(9, "uk") is None and len(calls) == n
            now[0] += editorial.RETRY_TTL + 1
        mode[0] = "valid"
        assert await catalog.get(2, "en") == archived

        monkeypatch.delenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", raising=False)
        assert await editorial.EditorialCatalog.from_env().get(2, "en") is None

    asyncio.run(case())
    assert "sensitive-dsn-marker" not in caplog.text


@pytest.mark.parametrize("locale", editorial.LOCALES)
def test_live_telegram_portrait_and_pdf_use_same_snapshot_even_after_catalog_expiry(locale):
    async def case():
        calls = []
        now = [1000.0]
        profile = calculate(FICTIONAL_DATE)

        async def read(number, lang):
            calls.append((number, lang))
            if len(calls) == 1:
                return row(number, lang)
            return None

        catalog = editorial.EditorialCatalog(read, clock=lambda: now[0])
        visits = Visits()
        session = RecordingSession()
        bot = Bot("12345678:" + "x" * 35, session=session)
        dispatcher = Dispatcher()
        dispatcher.include_router(build_router(frozenset({20}), visits, portal_url=PORTAL,
                                              editorial_catalog=catalog))
        user = {"id": 20, "is_bot": False, "first_name": "Fixture"}
        message = {"message_id": 4, "date": 1700000000, "chat": {"type": "private", "id": 20}, "from": user}

        async def feed(update):
            await dispatcher.feed_update(bot, Update.model_validate(update, context={"bot": bot}))

        try:
            visits.put(20, locale)
            await feed({"update_id": 1, "message": dict(message, text=FICTIONAL_DATE.strftime("%d.%m.%Y"))})
            assert MARKERS[locale] in session.calls[-1].text
            visit = visits.get(20)
            now[0] += editorial.CACHE_TTL + 1
            await feed({"update_id": 2, "callback_query": {
                "id": "fixture", "from": user, "chat_instance": "fake",
                "data": f"num:{visit.nonce}:download", "message": dict(message, text="fixture"),
            }})
            assert calls == [(profile.archetype, locale)]
            result = session.calls[-1]
            assert isinstance(result, SendDocument)
            pdf = PdfReader(BytesIO(result.document.data))
            assert len(pdf.pages) == 5
            assert (MARKERS[locale] + ".") in pdf.pages[1].extract_text()
            [link] = pdf.pages[-1]["/Annots"]
            assert link.get_object()["/A"]["/URI"] == PORTAL

            await feed({"update_id": 3, "message": dict(message, text=FICTIONAL_DATE.strftime("%d.%m.%Y"))})
            assert MARKERS[locale] not in session.calls[-1].text
            assert report_content(profile, locale)["title"] in session.calls[-1].text
            fresh = visits.get(20)
            await feed({"update_id": 4, "callback_query": {
                "id": "fallback", "from": user, "chat_instance": "fake",
                "data": f"num:{fresh.nonce}:download", "message": dict(message, text="fixture"),
            }})
            assert len(PdfReader(BytesIO(session.calls[-1].document.data)).pages) == 4
        finally:
            await bot.session.close()

    asyncio.run(case())


def test_mismatched_snapshot_cannot_mix_one_language_into_another():
    profile = calculate(FICTIONAL_DATE)
    sample = editorial.validate(row(profile.archetype, "ru"), profile.archetype, "ru")
    assert sample is not None
    pdf = PdfReader(BytesIO(render_pdf(profile, "uk", editorial=sample)))
    assert len(pdf.pages) == 4
    assert MARKERS["ru"] not in pdf.pages[0].extract_text()



@pytest.mark.parametrize("lang", editorial.LOCALES)
def test_pdf_symbolic_cycle_equation_labels_and_phase_prompt(lang):
    from numerology_bot import cycle

    profile = calculate(FICTIONAL_DATE)
    assert cycle.personal_year(FICTIONAL_DATE, 2026) == (2026, (2049, 15, 6))
    pdf = PdfReader(BytesIO(render_pdf(profile, lang, report_year=2026)))
    content = " ".join(pdf.pages[-2].extract_text().split())
    copy = cycle.COPY[lang]
    assert "14 + 9 + 2026 = 2049 → 15 → 6" in content
    assert copy[4] in content and copy[6][5] in content
    assert all(phase in content for phase in copy[5])
