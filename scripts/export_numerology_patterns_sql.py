"""Additive, byte-equivalent editorial migration; old tables untouched."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "telegram_bot"))
from numerology_bot.portrait_patterns import TABLE, canonical, records, seed_patterns


def statements():
    yield f"""CREATE TABLE IF NOT EXISTS public.{TABLE}(
        kind TEXT NOT NULL CHECK(kind IN ('days','lines','roles','pairs')),
        item_key TEXT NOT NULL, locale TEXT NOT NULL CHECK(locale='ru'),
        revision SMALLINT NOT NULL CHECK(revision=1), content JSONB NOT NULL,
        PRIMARY KEY(kind,item_key,locale,revision)
    )"""
    for kind, key, row in records(seed_patterns()):
        content = canonical(row)
        if "$payload$" in content or "$migration$" in content:
            raise ValueError("unsafe SQL delimiter")
        yield f"""DO $migration$ DECLARE payload JSONB := $payload${content}$payload$::JSONB;
BEGIN
    INSERT INTO public.{TABLE} VALUES ('{kind}','{key}','ru',1,payload) ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM public.{TABLE} WHERE kind='{kind}' AND item_key='{key}' AND locale='ru' AND revision=1 AND content=payload)
    THEN RAISE EXCEPTION 'Patterns publication differs: {kind}/{key}'; END IF;
END $migration$"""
    yield f"GRANT SELECT ON public.{TABLE} TO numerologics_reader"
    yield f"""DO $$ BEGIN IF (SELECT count(*) FROM public.{TABLE} WHERE locale='ru' AND revision=1)<>93
        THEN RAISE EXCEPTION 'Patterns publication incomplete'; END IF; END $$"""


if __name__ == "__main__":
    print("BEGIN;")
    for sql in statements():
        print(sql + ";")
    print("COMMIT;")
