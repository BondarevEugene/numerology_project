"""Print an additive Neon seed script. Run as the database owner; no credentials."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "telegram_bot"))
from numerology_bot.knowledge_store import seed_rows

print("""BEGIN;
CREATE TABLE IF NOT EXISTS public.numerology_knowledge_v1 (
    number integer NOT NULL CHECK (number BETWEEN 1 AND 9),
    locale text NOT NULL CHECK (locale = 'ru'),
    revision integer NOT NULL CHECK (revision = 1),
    content jsonb NOT NULL CHECK (jsonb_typeof(content) = 'object'),
    PRIMARY KEY(number, locale, revision)
);
""")
for number, row in seed_rows().items():
    value = json.dumps(row, ensure_ascii=False).replace("'", "''")
    print("INSERT INTO public.numerology_knowledge_v1(number,locale,revision,content) "
          f"VALUES ({number},'ru',1,'{value}'::jsonb) ON CONFLICT DO NOTHING;")
print("""-- Grant SELECT separately to the existing dedicated portal editorial reader.
COMMIT;
SELECT count(*) AS knowledge_rows FROM public.numerology_knowledge_v1 WHERE locale='ru' AND revision=1;
""")
