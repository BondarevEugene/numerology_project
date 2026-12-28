"""Generate the exact additive PostgreSQL migration from the approved JSON release."""
import json
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "telegram_bot/numerology_bot/social_knowledge_ru.json"
TABLE = "public.numerology_social_v1"


def statements():
    rows = json.loads(PATH.read_text(encoding="utf-8"))
    if sorted(row["number"] for row in rows) != list(range(1,10)):
        raise ValueError("nine rows required")
    yield f"""CREATE TABLE IF NOT EXISTS {TABLE} (
    number SMALLINT NOT NULL CHECK (number BETWEEN 1 AND 9),
    locale TEXT NOT NULL CHECK (locale='ru'),
    revision SMALLINT NOT NULL CHECK (revision=1),
    content JSONB NOT NULL,
    PRIMARY KEY (number, locale, revision)
)"""
    for row in rows:
        n = row["number"]
        payload = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if "$payload$" in payload or "$migration$" in payload:
            raise ValueError("unsafe delimiters")
        quoted = "$payload$" + payload + "$payload$"
        yield f"""DO $migration$ DECLARE payload JSONB := {quoted}::JSONB;
BEGIN
  INSERT INTO {TABLE} (number,locale,revision,content) VALUES ({n},'ru',1,payload)
  ON CONFLICT DO NOTHING;
  IF NOT EXISTS (SELECT 1 FROM {TABLE} WHERE number={n} AND locale='ru' AND revision=1 AND content=payload)
  THEN RAISE EXCEPTION 'Social portrait {n}: existing content differs'; END IF;
END $migration$"""
    yield f"GRANT SELECT ON {TABLE} TO numerologics_reader"
    yield f"""DO $$ BEGIN IF (SELECT count(*) FROM {TABLE} WHERE locale='ru' AND revision=1)<>9
        THEN RAISE EXCEPTION 'Social portrait publication incomplete'; END IF; END $$"""


if __name__ == "__main__":
    print("BEGIN;")
    for sql in statements():
        print(sql+";")
    print("COMMIT;")
