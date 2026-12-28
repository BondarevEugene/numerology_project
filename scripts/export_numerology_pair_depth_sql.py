"""Add an immutable pair expansion; no change to the 45 base entries."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "telegram_bot"))
from numerology_bot.pair_depth import TABLE, canonical, seed_depth


def statements():
    yield f"""CREATE TABLE IF NOT EXISTS public.{TABLE} (
    pair_key TEXT NOT NULL, locale TEXT NOT NULL CHECK(locale='ru'),
    revision SMALLINT NOT NULL CHECK(revision=1), content JSONB NOT NULL,
    PRIMARY KEY(pair_key,locale,revision))"""
    for key, row in seed_depth().items():
        payload = canonical(row)
        if "$payload$" in payload or "$migration$" in payload:
            raise ValueError("unsafe delimiter")
        yield f"""DO $migration$ DECLARE payload JSONB := $payload${payload}$payload$::JSONB;
BEGIN
INSERT INTO public.{TABLE} VALUES ('{key}','ru',1,payload) ON CONFLICT DO NOTHING;
IF NOT EXISTS (SELECT 1 FROM public.{TABLE} WHERE pair_key='{key}' AND locale='ru' AND revision=1 AND content=payload)
THEN RAISE EXCEPTION 'Pair portrait expansion differs: {key}'; END IF;
END $migration$"""
    yield f"GRANT SELECT ON public.{TABLE} TO numerologics_reader"
    yield f"""DO $$ BEGIN IF (SELECT count(*) FROM public.{TABLE} WHERE locale='ru' AND revision=1)<>45
        THEN RAISE EXCEPTION 'Pair expansion incomplete'; END IF; END $$"""


if __name__ == "__main__":
    print("BEGIN;")
    for sql in statements():
        print(sql + ";")
    print("COMMIT;")
