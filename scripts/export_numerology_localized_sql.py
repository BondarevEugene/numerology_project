"""Generate an additive, offline SQL migration for reviewed translations.

This is an export-only command. It does not connect to a database and never
updates an existing editorial revision. Run the reviewed SQL separately on a
test branch first; old Russian source tables are unaffected.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "telegram_bot"))
from numerology_bot.localized_catalog import (
    DRAFT_ROOT,
    LOCALES,
    REVISION,
    ROOT,
    TABLE,
    _approved,
)
from numerology_bot.social_knowledge import canonical


def statements(root, locales, *, reference_root=ROOT):
    requested = tuple(dict.fromkeys(locales))
    if not requested or not set(requested) <= LOCALES:
        raise ValueError("unsupported or empty publication request")
    # Validate the whole request before emitting its first SQL statement.
    packages = [(locale, *_approved(root, locale, reference_root)) for locale in requested]
    yield f"""CREATE TABLE IF NOT EXISTS public.{TABLE}(
        locale TEXT NOT NULL CHECK(locale IN ('uk','en')),
        revision SMALLINT NOT NULL CHECK(revision=1),
        fingerprint TEXT NOT NULL CHECK(char_length(fingerprint)=64),
        content JSONB NOT NULL,
        PRIMARY KEY(locale,revision)
    )"""
    for locale, package, digest in packages:
        payload = canonical(package)
        if "$payload$" in payload or "$migration$" in payload:
            raise ValueError("unsafe SQL delimiter")
        yield f"""DO $migration$ DECLARE payload JSONB := $payload${payload}$payload$::JSONB;
BEGIN
    INSERT INTO public.{TABLE} VALUES ('{locale}',{REVISION},'{digest}',payload)
    ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM public.{TABLE} WHERE locale='{locale}' AND revision={REVISION}
        AND fingerprint='{digest}' AND content=payload)
    THEN RAISE EXCEPTION 'Localized publication differs: {locale}'; END IF;
END $migration$"""
    yield f"GRANT SELECT ON public.{TABLE} TO numerologics_reader"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("locales", nargs="+", choices=sorted(LOCALES))
    parser.add_argument("--root", type=Path, default=DRAFT_ROOT)
    args = parser.parse_args()
    migration = list(statements(args.root, args.locales))
    print("BEGIN;")
    for sql in migration:
        print(sql + ";")
    print("COMMIT;")
