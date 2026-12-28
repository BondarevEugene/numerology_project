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
        assert kw["sslrootcert"] == editorial._root_cert()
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
        def clock():
            return now[0]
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
        birth = date(2001, 2, 17)
        profile = calculate(birth)
        assert profile.archetype == 8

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
            await feed({"update_id": 1, "message": dict(message, text=birth.strftime("%d.%m.%Y"))})
            assert MARKERS[locale] in session.calls[-1].text
            visit = visits.get(20)
            now[0] += editorial.CACHE_TTL + 1
            await feed({"update_id": 2, "callback_query": {
                "id": "fixture", "from": user, "chat_instance": "fake",
                "data": f"num:{visit.nonce}:download", "message": dict(message, text="fixture"),
            }})
            assert calls == [(8, locale)]
            result = session.calls[-1]
            assert isinstance(result, SendDocument)
            pdf = PdfReader(BytesIO(result.document.data))
            if locale == "ru":
                assert len(pdf.pages) >= 17
                assert "17 → 1 + 7 = 8" in pdf.pages[0].extract_text()
                # The complete publication is independent of the older
                # short-editorial row and has a stable offline fallback.
                assert not any(MARKERS["ru"] in page.extract_text() for page in pdf.pages)
            else:
                assert len(pdf.pages) == 5
                assert "17 → 1 + 7 = 8" in pdf.pages[0].extract_text()
                assert (MARKERS[locale] + ".") in pdf.pages[1].extract_text()
            assert any(link.get_object().get("/A", {}).get("/URI") == PORTAL
                       for page in pdf.pages for link in page.get("/Annots", ()))

            await feed({"update_id": 3, "message": dict(message, text=birth.strftime("%d.%m.%Y"))})
            assert MARKERS[locale] not in session.calls[-1].text
            assert report_content(profile, locale)["title"] in session.calls[-1].text
            fresh = visits.get(20)
            await feed({"update_id": 4, "callback_query": {
                "id": "fallback", "from": user, "chat_instance": "fake",
                "data": f"num:{fresh.nonce}:download", "message": dict(message, text="fixture"),
            }})
            fresh_pdf = PdfReader(BytesIO(session.calls[-1].document.data))
            if locale == "ru":
                assert [p.extract_text() for p in fresh_pdf.pages] == [p.extract_text() for p in pdf.pages]
            else:
                assert len(fresh_pdf.pages) == 4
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


def test_cold_database_warms_one_row_without_blocking_chat_or_switching_existing_result(caplog):
    async def case():
        permit = asyncio.Event()
        reads = []

        async def cold_read(number, lang):
            reads.append((number, lang))
            await permit.wait()
            return row(number, lang)

        catalog = editorial.EditorialCatalog(cold_read, timeout=1, interactive_timeout=.005)
        assert await catalog.get(2, "en") is None  # current portrait can use bundled snapshot
        assert await catalog.get(3, "uk") is None
        assert reads == [(2, "en")]
        permit.set()
        warmed = await catalog.get(2, "en")
        assert warmed.title == MARKERS["en"]
        assert await catalog.get(2, "en") == warmed
        assert reads == [(2, "en")]
        await catalog.close()

    with caplog.at_level("INFO", logger="numerology.editorial"):
        asyncio.run(case())
    assert "source=database" in caplog.text


def test_shutdown_cancels_the_single_pending_lookup():
    async def case():
        stopped = asyncio.Event()

        async def read(*key):
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        catalog = editorial.EditorialCatalog(read, timeout=20, interactive_timeout=.005)
        assert await catalog.get(1, "ru") is None
        await catalog.close()
        assert stopped.is_set()

    asyncio.run(case())


@pytest.mark.parametrize(("error_class", "reason"), [
    ("InvalidPassword", "authentication"),
    ("InsufficientPrivilege", "permissions"),
    ("UndefinedTable", "table_missing"),
    ("UndefinedColumn", "column_missing"),
    ("QueryCanceled", "query_timeout"),
    ("ConnectionTimeout", "timeout"),
    ("OperationalError", "transport_or_handshake"),
])
def test_adapter_logs_allowlisted_cause_never_raw_error_or_credentials(monkeypatch, caplog, error_class, reason):
    from psycopg import errors

    async def connect(**kw):
        assert kw["connect_timeout"] == 5
        assert kw["sslmode"] == "verify-full" and kw["sslrootcert"] == editorial._root_cert()
        assert kw["channel_binding"] == "require"
        raise getattr(errors, error_class)("raw-sensitive-detail")

    monkeypatch.setattr(editorial.AsyncConnection, "connect", connect)
    monkeypatch.setenv("NUMEROLOGY_EDITORIAL_DATABASE_URL",
                      "postgresql://secret_user:secret_password@my-secret-host.example/some_db?sslmode=require")
    catalog = editorial.EditorialCatalog.from_env()
    assert asyncio.run(catalog.get(2, "en")) is None
    assert "stage=connect" in caplog.text and f"reason={reason}" in caplog.text
    assert all(part not in caplog.text for part in ("raw-sensitive-detail", "secret_user", "secret_password",
                                                    "my-secret-host", "some_db"))


def test_invalid_config_and_timeout_explain_fallback_without_leaks(monkeypatch, caplog):
    async def slow(*key):
        await asyncio.sleep(60)

    monkeypatch.setenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "not-postgres://secret@example.com")
    assert asyncio.run(editorial.EditorialCatalog.from_env().get(3, "ru")) is None
    catalog = editorial.EditorialCatalog(slow, timeout=.005)
    assert asyncio.run(catalog.get(3, "ru")) is None
    assert "stage=config reason=invalid_connection_config" in caplog.text
    assert "stage=lookup reason=timeout" in caplog.text
    assert "secret" not in caplog.text and "example.com" not in caplog.text


@pytest.mark.parametrize(("driver_text", "reason"), [
    ('FATAL: password authentication failed for user "private-role"', "password_authentication"),
    ('FATAL: role "private-role" does not exist', "role_unavailable"),
    ('FATAL: role "private-role" is not permitted to log in', "role_unavailable"),
    ('FATAL: database "private-db" does not exist', "database_missing"),
    ('server certificate for "private-cert" does not match host name "private-host"', "tls_hostname"),
    ('SSL error: certificate verify failed', "tls_trust"),
    ('root certificate file "/private-root" does not exist', "tls_trust"),
    ('channel binding required but not supported by server’s authentication request', "channel_binding"),
    ('could not translate host name "private-host" to address: Name or service not known', "dns"),
    ('Connection refused', "connection_refused"),
    ('FATAL: This IP address is not allowed to connect to this endpoint', "ip_not_allowed"),
    ('FATAL: endpoint is disabled', "endpoint_unavailable"),
    ('timeout expired', "timeout"),
    ('unrecognized reason, see private log', "transport_or_handshake"),
])
def test_unstructured_driver_error_uses_only_allowlisted_public_hint(monkeypatch, caplog, driver_text, reason):
    from psycopg import OperationalError

    async def connect(**kw):
        raise OperationalError('connection to server at "private-host", port 5432 failed: ' + driver_text)

    monkeypatch.setattr(editorial.AsyncConnection, "connect", connect)
    monkeypatch.setenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "postgresql://reader:synthetic@fixture.test/db")
    catalog = editorial.EditorialCatalog.from_env()
    assert asyncio.run(catalog.get(8, "ru")) is None
    assert f"stage=connect reason={reason}" in caplog.text
    assert "private" not in caplog.text and "fixture.test" not in caplog.text and driver_text not in caplog.text



def test_reader_uses_installed_distro_ca_bundle_with_system_store_only_when_absent(monkeypatch, tmp_path):
    bundle = tmp_path / "ca-certificates.crt"
    monkeypatch.setattr(editorial, "DISTRO_CA_BUNDLE", bundle)
    assert editorial._root_cert() == "system"
    bundle.write_text("fixture; cert parsing belongs to OpenSSL")
    assert editorial._root_cert() == str(bundle)


def test_free_pdf_can_upgrade_a_fallback_visit_from_warmed_row_without_refixing_revision():
    async def case():
        begin = asyncio.Event()
        done = asyncio.Event()
        calls = []

        async def read(number, lang):
            calls.append((number, lang))
            await begin.wait()
            done.set()
            return row(number, lang)

        catalog = editorial.EditorialCatalog(read, timeout=2, interactive_timeout=.005)
        visits = Visits()
        session = RecordingSession()
        bot = Bot("12345678:" + "x" * 35, session=session)
        dispatcher = Dispatcher()
        dispatcher.include_router(build_router(frozenset({20}), visits, portal_url=PORTAL,
                                              editorial_catalog=catalog))
        user = {"id": 20, "is_bot": False, "first_name": "Fixture", "language_code": "ru"}
        message = {"message_id": 4, "date": 1700000000, "chat": {"type": "private", "id": 20}, "from": user}

        async def download(visit, ident):
            await dispatcher.feed_update(bot, Update.model_validate({"update_id": ident, "callback_query": {
                "id": str(ident), "from": user, "chat_instance": "fixture",
                "data": f"num:{visit.nonce}:download", "message": dict(message, text="fixture"),
            }}, context={"bot": bot}))
            assert isinstance(session.calls[-1], SendDocument)
            return PdfReader(BytesIO(session.calls[-1].document.data))

        try:
            visits.put(20, "ru")
            await dispatcher.feed_update(bot, Update.model_validate({
                "update_id": 1, "message": dict(message, text="17.02.2001"),
            }, context={"bot": bot}))
            current = visits.get(20)
            assert current.editorial is None
            assert MARKERS["ru"] not in session.calls[-1].text
            premature = await download(current, 2)
            assert len(premature.pages) >= 17  # full report no longer waits for the short editorial
            assert current.editorial_retry_used
            begin.set()
            await asyncio.wait_for(done.wait(), 1)
            new_pdf = await download(current, 3)
            assert [p.extract_text() for p in new_pdf.pages] == [p.extract_text() for p in premature.pages]
            assert current.editorial.title == MARKERS["ru"]
            assert len((await download(current, 4)).pages) == len(premature.pages)
            assert calls == [(8, "ru")]  # no extra queries from early click or pinned snapshot
        finally:
            await catalog.close()
            await bot.session.close()
    asyncio.run(case())
