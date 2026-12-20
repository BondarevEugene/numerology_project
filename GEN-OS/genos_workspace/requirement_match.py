"""Build an offline, review-only vacancy requirement → skill candidate dictionary."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
from unicodedata import normalize

from .market import SINGLE_TOOL, Taxonomy, tokens

APP_ID = 0x47454E51
VERSION = 1
MAX_ROWS = 100_000
MAX_CANDIDATES = 10
KEY = re.compile(r"[a-zA-Z0-9_.:-]{1,120}")
END = {"required", "preferred", "unknown"}
NEGATION = re.compile(
    r"\b(?:not required|no [a-z ]{1,40} required|не требуется|не требуется знание|не потріб(?:но|ен|на|ні)|не вимагається)\b"
)
STOP = set("and or of with for the in to from use using ability knowledge skills skill "
           "досвід вміння навички знання роботи робота опыт умение навыки знание работы работа "
           "и или с в по для на та або з у до від".split())


def words(text):
    return tokens(normalize("NFKC", text).replace("’", "'"))


def contains(text, phrase):
    n = len(phrase)
    return bool(n) and any(text[i:i+n] == phrase for i in range(len(text)-n+1))


def narrow(text):
    return {w for w in text if len(w) >= 3 and w not in STOP}


@dataclass(frozen=True)
class Term:
    skill: str
    label: str
    phrase: str
    method: str
    scope: str
    role: str
    area: str = ""


@dataclass(frozen=True)
class Requirement:
    id: str
    vacancy_id: str
    source: str
    role: str
    area: str
    text: str
    priority: str


def aliases(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list) or len(data) > 5_000:
        raise ValueError("Invalid aliases catalogue")
    for row in data:
        if (not isinstance(row, dict) or set(row) != {"skill", "area", "phrases"}
                or not isinstance(row["skill"], str) or not 1 <= len(row["skill"]) <= 200
                or not isinstance(row["area"], str) or row["area"] and not KEY.fullmatch(row["area"])
                or not isinstance(row["phrases"], list) or not 1 <= len(row["phrases"]) <= 30
                or any(not isinstance(p, str) or not 2 <= len(p) <= 100 or not words(p) for p in row["phrases"])):
            raise ValueError("Invalid aliases row")
    return data


class Matcher:
    def __init__(self, taxonomy, alias_rows):
        self.taxonomy = taxonomy
        self.alias_rows = {}
        for item in alias_rows:
            self.alias_rows.setdefault(item["skill"], []).append(item)
        self._terms = lru_cache(maxsize=512)(self._role_terms)
        self.match = lru_cache(maxsize=8192)(self._match)

    def _role_terms(self, role):
        pool = {}
        for other, relation in sorted(self.taxonomy.links[role]):
            if relation == "exactMatch":
                for sid, labels in self.taxonomy.skills[other].items():
                    pool.setdefault(sid, (labels, other, "exact_occupation_crosswalk"))
        pool.update({sid: (labels, role, "direct_occupation")
                     for sid, labels in self.taxonomy.skills[role].items()})
        indexed = []
        for sid, ((en, uk, kind), source_role, scope) in pool.items():
            for label in {en, uk} - {""}:
                keys = words(label)
                if 2 <= len(keys) <= 12 or (kind == "tool" and len(keys) == 1 and keys[0] in SINGLE_TOOL):
                    indexed.append((keys, Term(sid, uk or en, label, "catalog_phrase", scope, source_role)))
            for alias in self.alias_rows.get(sid, ()):
                for phrase in alias["phrases"]:
                    indexed.append((words(phrase), Term(sid, uk or en, phrase, "editorial_alias",
                                                       scope, source_role, alias["area"])))
        return tuple(indexed)

    def _match(self, role, area, text):
        if role not in self.taxonomy.roles:
            return "unknown_role", ()
        normalized = " ".join(words(text))
        # Mixed negative clauses are held for review instead of counted as demand.
        if NEGATION.search(normalized):
            return "review_negation", ()
        pieces = tuple(words(p) for p in re.split(r"[\n!?;]+|(?<!\d)\.(?!\d|[A-Za-z])", text))
        phrase_words = set().union(*(narrow(p) for p in pieces))
        if not phrase_words:
            return "unmapped", ()
        candidates = {}
        for keys, term in self._terms(role):
            if term.area and area != term.area:
                continue
            if any(contains(p, keys) for p in pieces):
                evidence = (3 if term.area else 2, len(keys))
                match_kind = term.method
            elif term.method == "catalog_phrase":
                useful = narrow(keys)
                # Lexical retrieval, not semantic equivalence: both sides need
                # at least two distinctive words and a strong overlap.
                shared = len(phrase_words & useful)
                if shared < 2 or 3 * shared < 2 * len(useful) or not any(
                        len(narrow(p) & useful) == shared for p in pieces):
                    continue
                evidence = (1, shared)
                match_kind = "word_overlap"
            else:
                continue
            rank = (*evidence, term.scope == "direct_occupation")
            row = (rank, term, match_kind)
            old = candidates.get(term.skill)
            if old is None or (-rank[0], -rank[1], -rank[2], term.phrase) < (
                    -old[0][0], -old[0][1], -old[0][2], old[1].phrase):
                candidates[term.skill] = row
        ordered = sorted(candidates.values(), key=lambda r: (*(-i for i in r[0]), r[1].skill))[:MAX_CANDIDATES]
        return ("needs_review" if ordered else "unmapped"), tuple((t, how) for _, t, how in ordered)


def read_requirements(path):
    with Path(path).open("rb") as stream:
        for n in range(1, MAX_ROWS + 2):
            raw = stream.readline(8193)
            if not raw:
                return
            if n > MAX_ROWS or len(raw) > 8192:
                raise ValueError("Too many requirements or an oversized input row")
            try:
                data = json.loads(raw)
                if not isinstance(data, dict) or set(data) != set(Requirement.__annotations__):
                    raise ValueError
                r = Requirement(**data)
                if (any(not isinstance(v, str) for v in data.values()) or
                        any(not KEY.fullmatch(getattr(r, k)) for k in ("id", "vacancy_id", "source"))
                        or r.area and not KEY.fullmatch(r.area)
                        or len(r.role) > 100 or not 3 <= len(r.text.strip()) <= 500
                        or r.priority not in END):
                    raise ValueError
            except (ValueError, UnicodeError):
                raise ValueError(f"Invalid requirement on input row {n}") from None
            yield r


def build(path, matcher, rows):
    path = Path(path)
    if path.exists():
        raise ValueError("Choose a new output path; existing data will not be replaced")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        draft = Path(file.name)
    db = sqlite3.connect(draft)
    counts = Counter()
    try:
        with db:
            db.executescript(f"""
                PRAGMA application_id={APP_ID};
                PRAGMA user_version={VERSION};
                PRAGMA foreign_keys=ON;
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE requirement (
                    id TEXT PRIMARY KEY, vacancy_id TEXT NOT NULL, source TEXT NOT NULL, role TEXT NOT NULL,
                    area TEXT NOT NULL, original_text TEXT NOT NULL, priority TEXT NOT NULL, status TEXT NOT NULL
                );
                CREATE TABLE candidate (
                    requirement_id TEXT REFERENCES requirement(id), rank INTEGER NOT NULL, skill_id TEXT NOT NULL,
                    label TEXT NOT NULL, matched_phrase TEXT NOT NULL, matching_method TEXT NOT NULL,
                    skill_scope TEXT NOT NULL, reference_role TEXT NOT NULL, reference_source TEXT NOT NULL,
                    PRIMARY KEY(requirement_id, rank), UNIQUE(requirement_id, skill_id)
                );
                CREATE INDEX by_skill ON candidate(skill_id,requirement_id);
                CREATE INDEX by_context ON requirement(area,role,status);
                CREATE VIEW review_table AS SELECT r.*,
                    coalesce((SELECT group_concat(label || ' [' || skill_id || ']', ' | ')
                        FROM (SELECT label,skill_id FROM candidate
                              WHERE requirement_id=r.id ORDER BY rank)), '') AS candidates
                    FROM requirement AS r;
            """)
            db.execute("INSERT INTO meta VALUES (?,?)", ("reference_editions", json.dumps(matcher.taxonomy.editions)))
            for r in rows:
                status, options = matcher.match(r.role, r.area, r.text)
                db.execute("INSERT INTO requirement VALUES (?,?,?,?,?,?,?,?)",
                           (r.id, r.vacancy_id, r.source, r.role, r.area, r.text, r.priority, status))
                db.executemany("INSERT INTO candidate VALUES (?,?,?,?,?,?,?,?,?)",
                               ((r.id, rank, t.skill, t.label, t.phrase, how, t.scope, t.role, t.skill.split(":")[0])
                                for rank, (t, how) in enumerate(options, 1)))
                counts[status] += 1
                counts["candidates"] += len(options)
        db.close()
        # link() fails if another writer created the intended result in the meantime.
        os.link(draft, path)
    except sqlite3.IntegrityError:
        raise ValueError("Duplicate requirement key or invalid candidate relation") from None
    finally:
        db.close()
        draft.unlink(missing_ok=True)
    return dict(counts)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-db", required=True)
    parser.add_argument("--input", required=True, help="Authorized JSONL requirement fragments only")
    parser.add_argument("--output", required=True, help="New review-only SQLite file")
    parser.add_argument("--crosswalk", help="Optional approved occupation crosswalk CSV")
    parser.add_argument("--aliases", default=Path(__file__).with_name("requirement_aliases.json"))
    args = parser.parse_args()
    try:
        taxonomy = Taxonomy(args.catalog_db)
        if args.crosswalk:
            taxonomy.crosswalk(args.crosswalk)
        stats = build(args.output, Matcher(taxonomy, aliases(args.aliases)), read_requirements(args.input))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    main()
