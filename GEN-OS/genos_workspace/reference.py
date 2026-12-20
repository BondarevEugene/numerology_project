"""Build a replaceable, versioned SQLite catalogue, separate from personal progress."""

import gzip
import json
from itertools import chain
import re
import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from functools import cached_property
from hashlib import file_digest
from pathlib import Path, PurePosixPath
from xml.etree.ElementTree import iterparse
from zipfile import ZipFile

from .catalog import ARCHIVE, _rows, load_catalog

ESCO_ARCHIVE = ARCHIVE.parents[1] / "esco/esco_v1_2_1.zip"
DIGCOMP_ARCHIVE = ARCHIVE.parents[1] / "digcomp/digcomp_3_0_2025_11_24.jsonld.gz"
DIGCOMP_URL = "https://data.jrc.ec.europa.eu/collection/id-00414"
DIGCOMP_EDITION = "3.0 / 2025-11-24"
DEFAULT_DB = Path.home() / ".local/share/genos/reference.sqlite3"
ONET_VERSION, ESCO_VERSION = "30.3", "1.2.1"
ONET_URL = "https://www.onetcenter.org/database.html"
ESCO_URL = "https://esco.ec.europa.eu/en/use-esco/download"
APP_ID, SCHEMA = 0x47454E52, 3
ROLE = "O*NET-SOC Code"
ESCO_NS = "{http://data.europa.eu/esco/model#}"
SKOS = "{http://www.w3.org/2004/02/skos/core#}"
# Keep original dimensions and flags. These tables are evidence, not generated curricula.
TABLES = {
    "Occupation Data": (ROLE, "Title"),
    "Job Titles": (ROLE, "Job Title"),
    "Essential Skills": (ROLE, "Element ID", "Scale ID"),
    "Transferable Skills": (ROLE, "Element ID", "Scale ID"),
    "Software Skills": (ROLE, "Workplace Example"),
    "Task Statements": (ROLE, "Task ID", "Task", "Task Type"),
    "Task Ratings": (ROLE, "Task ID", "Scale ID"),
    "Task Categories": ("Scale ID", "Category"),
    "Emerging Tasks": (ROLE, "Task"),
    "Tasks to DWAs": (ROLE, "Task ID", "DWA Element ID"),
    "GWAs to IWAs": ("GWA Element ID", "IWA Element ID"),
    "GWAs to IWAs to DWAs": ("GWA Element ID", "IWA Element ID", "DWA Element ID"),
    "Work Activities": (ROLE, "Element ID", "Scale ID"),
    "Work Context": (ROLE, "Element ID", "Scale ID"),
    "Work Context Categories": ("Element ID", "Scale ID", "Category"),
    "Knowledge": (ROLE, "Element ID", "Scale ID"),
    "Abilities": (ROLE, "Element ID", "Scale ID"),
    "Education": (ROLE, "Element ID", "Scale ID", "Category"),
    "Education Categories": ("Element ID", "Scale ID", "Category"),
    "Training and Experience": (ROLE, "Element ID", "Scale ID", "Category"),
    "Training and Experience Categories": ("Element ID", "Scale ID", "Category"),
    "Job Zones": (ROLE, "Job Zone"),
    "Job Zone Reference": ("Job Zone", "Name"),
    "Related Occupations": (ROLE, "Related O*NET-SOC Code"),
    "Essential Skills to Work Activities": ("Essential Skills Element ID", "Work Activities Element ID"),
    "Transferable Skills to Work Activities": ("Transferable Skills Element ID", "Work Activities Element ID"),
    "Content Model Reference": ("Element ID", "Description"),
    "Scales Reference": ("Scale ID", "Scale Name"),
    "Level Scale Anchors": ("Element ID", "Scale ID", "Anchor Value"),
}


def _esco_uri(value, kind):
    return re.fullmatch(r"https?://data\.europa\.eu/esco/" + kind + r"/([0-9a-f-]{36})", value or "")


def _localized(node, field):
    values = {}
    for item in node.findall(SKOS + field):
        locale = item.get("language")
        # Some English labels are duplicated with alternate status; keep the
        # first preferred form, while curated display uses the source language.
        if locale in {"en", "uk"} and item.text and item.text.strip():
            values.setdefault(locale, item.text.strip())
    return values


def _import_esco(db, path):
    with ZipFile(path) as archive:
        entries = [e for e in archive.infolist() if not e.is_dir()
                   and PurePosixPath(e.filename).name == f"esco-v{ESCO_VERSION}.xml"]
        if len(entries) != 1 or entries[0].file_size > 800 * 1024 * 1024:
            raise ValueError("Expected one supported ESCO XML export")
        entry = entries[0]
        with archive.open(entry) as raw:
            # Accept only the bundled version's conventional UTF-8 prolog and
            # root opening, with no DTD or pre-root processing instructions.
            if not re.match(rb'(?:<\?xml[^<>]*\?>)?\s*<esco\s', raw.read(4096)):
                raise ValueError("Unexpected ESCO XML prolog")
        with archive.open(entry) as raw:
            stack = []
            for event, node in iterparse(raw, events=("start", "end")):
                if event == "start":
                    stack.append(node)
                    continue
                if len(stack) == 3:
                    if stack[-2].tag == ESCO_NS + "conceptReferences":
                        kind = node.tag.removeprefix(ESCO_NS)
                        uri = node.get("uri")
                        match = _esco_uri(uri, kind) if kind in {"occupation", "skill"} else None
                        if match and node.findtext(ESCO_NS + "status") == "released":
                            labels = _localized(node, "prefLabel")
                            if labels.get("en"):
                                notes = _localized(node, "description")
                                db.execute("INSERT INTO esco_concept VALUES (?,?,?,?,?,?,?,?)", (
                                    uri, kind, match[1], labels["en"], labels.get("uk", ""), notes.get("en", ""),
                                    notes.get("uk", ""), node.findtext(SKOS + "notation", default=""),
                                ))
                                if kind == "occupation":
                                    for relation in ("essential", "optional"):
                                        tag = ESCO_NS + "related" + relation.title() + "Skill"
                                        db.executemany("INSERT OR IGNORE INTO esco_relation VALUES (?,?,?)", (
                                            (uri, target, relation) for item in node.findall(tag)
                                            if (target := item.get("uriref")) and _esco_uri(target, "skill")
                                        ))
                    stack[-2].remove(node)
                stack.pop()
    # Some archived relations point to absent concepts; only expose resolved links.
    db.execute("DELETE FROM esco_relation WHERE skill_uri NOT IN (SELECT uri FROM esco_concept WHERE kind='skill')")
    if not db.execute("SELECT 1 FROM esco_relation LIMIT 1").fetchone():
        raise ValueError("No linked ESCO occupations and skills")


def _import_digcomp(db, path):
    with gzip.open(path, "rb") as source:
        raw = source.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("DigComp resource exceeds supported size")
    graph = json.loads(raw)["@graph"]
    kinds = {"CompetenceArea", "Competence", "ProficiencyLevel", "CompetenceStatement",
             "LearningOutcome", "Glossary"}
    if not isinstance(graph, list) or {record["@type"] for record in graph} != kinds:
        raise ValueError("Unexpected DigComp graph")
    db.executemany("INSERT INTO digcomp VALUES (?,?,?,?,?)", (
        (r["@id"], r["@type"], r.get("competence_id", ""), r.get("four_levels_proficiency_name", ""),
         json.dumps(r, ensure_ascii=False)) for r in graph
    ))
    errors = db.execute(
        "SELECT count(*) FROM digcomp d WHERE d.competence<>'' AND NOT EXISTS "
        "(SELECT 1 FROM digcomp c WHERE c.kind='Competence' AND c.id=d.competence)"
    ).fetchone()[0]
    if errors:
        raise ValueError("DigComp references an absent competency")


def _fingerprint(path):
    with Path(path).open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def _open(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def rebuild(path, onet=ARCHIVE, esco=None, digcomp=None):
    """Rebuild transactionally; a failed import leaves the previous snapshot intact."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    expected = {"onet": (_fingerprint(onet), ONET_VERSION, ONET_URL)}
    if esco is not None:
        expected["esco"] = (_fingerprint(esco), ESCO_VERSION, ESCO_URL)
    if digcomp is not None:
        expected["digcomp"] = (_fingerprint(digcomp), DIGCOMP_EDITION, DIGCOMP_URL)
    if path.exists():
        with closing(_open(path)) as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise ValueError("Refusing to replace a database not owned by the reference catalogue")
            if db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA:
                current = dict(db.execute("SELECT source, digest FROM edition"))
                if all(current.get(source) == item[0] for source, item in expected.items()):
                    return
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".reference-", delete=False) as handle:
        pending = Path(handle.name)
    try:
        with closing(sqlite3.connect(pending)) as db, db:
            db.executescript(f"""
                PRAGMA application_id={APP_ID};
                PRAGMA user_version={SCHEMA};
                CREATE TABLE edition (source TEXT PRIMARY KEY, digest TEXT, version TEXT, url TEXT);
                CREATE TABLE onet_columns (dataset TEXT PRIMARY KEY, columns_json TEXT);
                CREATE TABLE onet_record (
                    dataset TEXT, ordinal INTEGER, role TEXT, task_id TEXT, payload TEXT,
                    PRIMARY KEY (dataset, ordinal)
                );
                CREATE INDEX onet_lookup ON onet_record(dataset, role, task_id);
                CREATE TABLE onet_profession (id TEXT PRIMARY KEY, title TEXT, description TEXT);
                CREATE TABLE onet_skill (
                    role TEXT, id TEXT, label TEXT, kind TEXT, PRIMARY KEY(role,id),
                    FOREIGN KEY(role) REFERENCES onet_profession(id)
                );
                CREATE TABLE digcomp (
                    id TEXT PRIMARY KEY, kind TEXT, competence TEXT, level TEXT, payload TEXT
                );
                CREATE INDEX digcomp_lookup ON digcomp(kind,competence);
                CREATE TABLE esco_concept (
                    uri TEXT PRIMARY KEY, kind TEXT, id TEXT, label_en TEXT, label_uk TEXT,
                    description_en TEXT, description_uk TEXT, notation TEXT, UNIQUE(kind,id)
                );
                CREATE TABLE esco_relation (
                    occupation_uri TEXT, skill_uri TEXT, importance TEXT,
                    PRIMARY KEY(occupation_uri, skill_uri, importance)
                );
            """)
            db.execute("PRAGMA foreign_keys=ON")
            catalog = load_catalog(onet)
            db.executemany("INSERT INTO onet_profession VALUES (?,?,?)", (
                (p.key, p.title, p.description) for p in catalog.values()
            ))
            db.executemany("INSERT INTO onet_skill VALUES (?,?,?,?)", (
                (p.key, s.key, s.name, s.kind) for p in catalog.values() for s in p.skills
            ))
            with ZipFile(onet) as archive:
                readme = [entry for entry in archive.infolist()
                          if PurePosixPath(entry.filename).name == "Read Me.txt"]
                if len(readme) != 1:
                    raise ValueError("Missing O*NET version")
                with archive.open(readme[0]) as meta:
                    if meta.readline(120).decode("utf-8-sig").strip() != f"O*NET {ONET_VERSION} Database":
                        raise ValueError("Unsupported O*NET release")
                for table, columns in TABLES.items():
                    namespace = f"{table}.txt"
                    rows = _rows(archive, namespace, columns, max_bytes=96 * 1024 * 1024)
                    first = next(rows, None)
                    if first is None or None in first:
                        raise ValueError(f"Missing or invalid rows in {table}")
                    keys = tuple(first)
                    db.execute("INSERT INTO onet_columns VALUES (?,?)", (table, json.dumps(keys)))
                    db.executemany("INSERT INTO onet_record VALUES (?,?,?,?,?)", (
                        (table, i, row.get(ROLE, ""), row.get("Task ID", ""),
                         json.dumps([row[key] for key in keys], ensure_ascii=False, separators=(",", ":")))
                        for i, row in enumerate(chain((first,), rows), 1)
                    ))
            if esco is not None:
                _import_esco(db, esco)
            if digcomp is not None:
                _import_digcomp(db, digcomp)
            db.executemany("INSERT INTO edition VALUES (?,?,?,?)", (
                (source, *info) for source, info in expected.items()
            ))
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


class Reference:
    def __init__(self, path):
        self.path = path

    def onet_catalog(self):
        from .catalog import Profession, Skill
        with closing(_open(self.path)) as db:
            links = {}
            for role, key, name, kind in db.execute(
                "SELECT role,id,label,kind FROM onet_skill ORDER BY role,kind,lower(label),id"
            ):
                links.setdefault(role, []).append(Skill(key, name, kind))
            return {key: Profession(key, title, desc, tuple(links.get(key, ())))
                    for key, title, desc in db.execute("SELECT * FROM onet_profession")}

    def tasks(self, role, task_id=None, *, offset=0, limit=12):
        sql = "SELECT payload FROM onet_record WHERE dataset='Task Statements' AND role=?"
        args = [role]
        if task_id is not None:
            sql += " AND task_id=?"
            args.append(task_id)
        with closing(_open(self.path)) as db:
            columns = json.loads(db.execute(
                "SELECT columns_json FROM onet_columns WHERE dataset='Task Statements'"
            ).fetchone()[0])
            return [dict(zip(columns, json.loads(payload), strict=True)) for payload, in db.execute(
                sql + " ORDER BY ordinal LIMIT ? OFFSET ?", (*args, limit, offset)
            )]

    @staticmethod
    def _records(db, dataset, role=None):
        columns_row = db.execute("SELECT columns_json FROM onet_columns WHERE dataset=?", (dataset,)).fetchone()
        if not columns_row:
            return
        columns = json.loads(columns_row[0])
        sql, args = "SELECT payload FROM onet_record WHERE dataset=?", (dataset,)
        if role is not None:
            sql += " AND role=?"
            args += (role,)
        for payload, in db.execute(sql, args):
            yield dict(zip(columns, json.loads(payload), strict=True))

    @cached_property
    def activity_index(self):
        """DWA → generalized activity, and source labels; no inference from wording."""
        with closing(_open(self.path)) as db:
            by_dwa = {r["DWA Element ID"]: r["GWA Element ID"]
                      for r in self._records(db, "GWAs to IWAs to DWAs")}
            used = set(by_dwa.values())
            names = {r["Element ID"]: r["Element Name"] for r in self._records(db, "Content Model Reference")
                     if r["Element ID"] in used}
        return by_dwa, names

    def task_activity_codes(self, role=None):
        by_dwa, _ = self.activity_index
        result = defaultdict(set)
        with closing(_open(self.path)) as db:
            for row in self._records(db, "Tasks to DWAs", role):
                if code := by_dwa.get(row["DWA Element ID"]):
                    result[row[ROLE], row["Task ID"]].add(code)
        return {k: tuple(sorted(v)) for k, v in result.items()}

    def activity_coverage(self):
        linked = self.task_activity_codes()
        with closing(_open(self.path)) as db:
            tasks = {(r[ROLE], r["Task ID"]) for r in self._records(db, "Task Statements")}
        return len(tasks), len(tasks & linked.keys()), len(self.activity_index[1])

    def esco_search(self, query, locale="uk"):
        search = query.strip().casefold()
        if not 2 <= len(search) <= 100:
            return ()
        with closing(_open(self.path)) as db:
            return tuple((key, en if locale == "en" else uk or en, en) for key, en, uk in db.execute(
                "SELECT id,label_en,label_uk FROM esco_concept WHERE kind='occupation' ORDER BY label_en"
            ) if search in en.casefold() or search in uk.casefold())[:40]

    def esco_profession(self, key, locale="uk"):
        from .catalog import Profession, Skill
        if not key.startswith("esco:"):
            return None
        with closing(_open(self.path)) as db:
            row = db.execute(
                "SELECT uri,label_en,label_uk,description_en,description_uk FROM esco_concept "
                "WHERE kind='occupation' AND id=?", (key[5:],)
            ).fetchone()
            if row is None:
                return None
            uri, en, uk, en_desc, uk_desc = row
            links = db.execute(
                "SELECT c.id,c.label_en,c.label_uk,max(r.importance='essential') "
                "FROM esco_relation r JOIN esco_concept c ON c.uri=r.skill_uri "
                "WHERE occupation_uri=? GROUP BY c.id,c.label_en,c.label_uk ORDER BY lower(c.label_en)",
                (uri,)
            )
            skills = tuple(Skill("esco:skill:" + cid, e if locale == "en" else u or e,
                                 "essential" if important else "optional")
                           for cid, e, u, important in links)
            return Profession(key, en if locale == "en" else uk or en,
                              en_desc if locale == "en" else uk_desc or en_desc, skills)

    def esco_neighbors(self, role, locale="uk", limit=24):
        """Shortlist by exact shared ESCO identifiers; no name or crosswalk inference."""
        with closing(_open(self.path)) as db:
            rows = db.execute("""
                SELECT c.id, sum(1 + (other.importance = 'essential')) AS overlap
                FROM esco_concept src
                JOIN esco_relation start ON start.occupation_uri = src.uri
                JOIN esco_relation other ON other.skill_uri = start.skill_uri
                JOIN esco_concept c ON c.uri = other.occupation_uri
                WHERE src.kind='occupation' AND src.id=? AND c.id != src.id
                GROUP BY c.id ORDER BY overlap DESC,c.id LIMIT ?
            """, (role.removeprefix("esco:"),limit)).fetchall()
        return tuple(self.esco_profession("esco:" + key, locale) for key, _ in rows)

    def onet_neighbors(self, role):
        """Preserve the published Related Occupations link as a separate signal."""
        with closing(_open(self.path)) as db:
            source = db.execute(
                "SELECT columns_json FROM onet_columns WHERE dataset='Related Occupations'"
            ).fetchone()
            if not source:
                return ()
            column = json.loads(source[0]).index("Related O*NET-SOC Code")
            return tuple(json.loads(payload)[column] for payload, in db.execute(
                "SELECT payload FROM onet_record WHERE dataset='Related Occupations' AND role=? ORDER BY ordinal",
                (role,),
            ))

    def has_source(self, source):
        with closing(_open(self.path)) as db:
            return bool(db.execute("SELECT 1 FROM edition WHERE source=?", (source,)).fetchone())

    def digital_skills(self, competence=""):
        with closing(_open(self.path)) as db:
            return [json.loads(raw) for raw, in db.execute(
                "SELECT payload FROM digcomp WHERE kind=? AND competence=? ORDER BY id",
                ("LearningOutcome" if competence else "Competence", competence)
            )]

    def counts(self):
        with closing(_open(self.path)) as db:
            result = dict(db.execute("SELECT dataset,count(*) FROM onet_record GROUP BY dataset"))
            result.update(db.execute("SELECT 'ESCO '||kind,count(*) FROM esco_concept GROUP BY kind"))
            result.update(db.execute("SELECT 'DigComp '||kind,count(*) FROM digcomp GROUP BY kind"))
            result["ESCO links"], = db.execute("SELECT count(*) FROM esco_relation").fetchone()
            return result
