"""Rebuild a separate vacancy evidence store from approved, bounded input feeds."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import closing
import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sqlite3
from statistics import median
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import jooble
from .reference import APP_ID as REFERENCE_ID, _open

MARKET_ID = 0x47454E4D
MAX_FEED_BYTES = 32 * 1024 * 1024
MIN_PAY_SAMPLE = 5
MARKET = re.compile(r"[A-Z]{2}(?:-[A-Z0-9]{1,6})?")
BOARD = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
CURRENCY = re.compile(r"[A-Z]{3}")
PERIODS = {"hour", "week", "month", "year"}
BASES = {"gross", "net", "unspecified"}
LEVER_PERIODS = {"per-hour-wage": "hour", "per-week-wage": "week",
                 "per-month-salary": "month", "per-year-salary": "year"}
CROSSWALK = "https://esco.ec.europa.eu/en/use-esco/other-crosswalks"
WORDS = re.compile(r"[^\W_]+(?:[+#]+|(?:\.[^\W_]+)+)?", re.UNICODE)
# Very short, common English and abbreviation-only hits are not evidence.
SINGLE_TOOL = frozenset({"python", "sql", "excel", "figma", "blender", "autocad", "photoshop",
                         "powerbi", "tableau", "javascript", "typescript", "kubernetes", "docker"})


def tokens(text):
    return tuple(part.casefold() for part in WORDS.findall(text))


def limited(value, field, limit, *, required=True):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f"Invalid {field}")
    return value.strip()


def public_url(value):
    text = limited(value, "URL", 1200)
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in text):
        raise ValueError("Unexpected vacancy URL")
    parts = urlsplit(text)
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or parts.port not in (None, 443) or not parts.path):
        raise ValueError("Expected HTTPS vacancy URL")
    return text


def url_key(value):
    parts = urlsplit(value)
    if parts.scheme == "https" and parts.netloc.casefold() == "ua.jooble.org":
        job = jooble.JOB_PATH.fullmatch(parts.path)
        if job:
            # jdp and desc can both refer to the same provider posting.
            return f"ua.jooble.org/jdp/{job['id']}?"
    # A query can contain a job ID. Strip only parameters known to be tracking.
    from urllib.parse import parse_qsl
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid"}]
    return f"{parts.hostname}{parts.path.rstrip('/')}?{urlencode(sorted(query))}"


@dataclass(frozen=True)
class Pay:
    minimum: float
    maximum: float
    currency: str
    period: str
    basis: str


def pay_range(raw):
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise ValueError("Invalid salary")
    currency, period, basis = raw.get("currency"), raw.get("period"), raw.get("basis", "unspecified")
    if (not isinstance(currency, str) or not CURRENCY.fullmatch(currency)
            or not isinstance(period, str) or period not in PERIODS
            or not isinstance(basis, str) or basis not in BASES):
        raise ValueError("Unsupported salary currency, interval or basis")
    try:
        lo, hi = (Decimal(str(raw[k])) for k in ("min", "max"))
    except (KeyError, InvalidOperation) as err:
        raise ValueError("Both disclosed salary bounds are required") from err
    if not lo.is_finite() or not hi.is_finite() or not 0 < lo <= hi <= 10**9:
        raise ValueError("Invalid salary range")
    return Pay(float(lo), float(hi), currency, period, basis)


@dataclass(frozen=True)
class Vacancy:
    key: str
    url: str
    title: str
    company: str
    place: str
    requirements: str
    pay: Pay | None
    occupation: str = ""
    salary_disclosed: bool = False
    employment: str = ""
    source_updated: str = ""


def listing(row):
    if not isinstance(row, dict):
        raise ValueError("Expected a vacancy object")
    return Vacancy(limited(row.get("id"), "vacancy ID", 150), public_url(row.get("url")),
                   limited(row.get("title"), "title", 220),
                   limited(row.get("company", ""), "company", 160, required=False),
                   limited(row.get("location", ""), "location", 220, required=False),
                   limited(row.get("requirements", ""), "requirements", 60_000, required=False),
                   pay_range(row.get("salary")),
                   limited(row.get("occupation", ""), "reviewed occupation", 80, required=False),
                   row.get("salary_disclosed") is True,
                   limited(row.get("employment", ""), "employment", 100, required=False),
                   limited(row.get("source_updated", ""), "source update date", 10, required=False))


def read_feed(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_FEED_BYTES + 1)
    if len(raw) > MAX_FEED_BYTES:
        raise ValueError("Feed exceeds the supported size")
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) > 10_000:
        raise ValueError("Expected a JSON array of at most 10,000 vacancies")
    return rows


def lever_listing(row, company):
    if not isinstance(row, dict):
        raise ValueError("Expected a Lever vacancy object")
    url = public_url(row.get("hostedUrl"))
    if urlsplit(url).hostname not in {"jobs.lever.co", "jobs.eu.lever.co"}:
        raise ValueError("Not a Lever-hosted vacancy")
    salary = row.get("salaryRange") or {}
    advertised = None
    try:
        period = LEVER_PERIODS.get(salary.get("interval"))
        if period:
            advertised = pay_range({"min": salary.get("min"), "max": salary.get("max"),
                                    "currency": salary.get("currency"), "period": period})
    except ValueError:
        pass  # Unknown/incomplete published compensation does not become a salary estimate.
    category = row.get("categories") or {}
    text = row.get("descriptionPlain") or ""
    return Vacancy(limited(row.get("id"), "vacancy ID", 150), url,
                   limited(row.get("text"), "title", 220), company,
                   limited(category.get("location") or "", "location", 220, required=False),
                   limited(text[:60_000], "description", 60_000, required=False), advertised)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def lever_fetch(board, region, *, pages=8):
    if not BOARD.fullmatch(board) or region not in {"global", "eu"} or not 1 <= pages <= 20:
        raise ValueError("Invalid Lever board, region or page limit")
    base = "https://api.eu.lever.co" if region == "eu" else "https://api.lever.co"
    opener = build_opener(_NoRedirect)
    seen = set()
    result = []
    for offset in range(0, pages * 50, 50):
        request = Request(f"{base}/v0/postings/{board}?mode=json&limit=50&skip={offset}",
                          headers={"Accept": "application/json", "User-Agent": "GEN-OS-Vacancy-Import/1.0"})
        with opener.open(request, timeout=18) as response:
            raw = response.read(MAX_FEED_BYTES + 1)
        if len(raw) > MAX_FEED_BYTES:
            raise ValueError("Lever page exceeds the supported size")
        rows = json.loads(raw)
        if not isinstance(rows, list) or len(rows) > 50:
            raise ValueError("Unexpected page size from Lever")
        if any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows):
            raise ValueError("A Lever record lacks an ID")
        ids = {row["id"] for row in rows}
        if len(ids) != len(rows) or seen & ids:
            raise ValueError("Lever returned duplicate pages")
        seen.update(ids)
        result.extend(rows)
        if len(rows) < 50:
            break
    return result


class Taxonomy:
    def __init__(self, path):
        self.roles = {}
        self.titles = defaultdict(set)
        self.skills = defaultdict(dict)
        self.links = defaultdict(set)
        self.editions = {}
        with closing(_open(path)) as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != REFERENCE_ID:
                raise ValueError("Expected the GEN-OS reference database")
            self.editions.update(db.execute("SELECT source,version FROM edition"))
            for uri, en, uk, en_about, uk_about in db.execute(
                "SELECT uri,label_en,label_uk,description_en,description_uk FROM esco_concept WHERE kind='occupation'"
            ):
                key = "esco:" + uri.rsplit("/", 1)[1]
                self.add_role(key, en, uk, en_about, uk_about)
            for code, title, about in db.execute("SELECT id,title,description FROM onet_profession"):
                self.add_role("onet:" + code, title, "", about, "")
            for code, payload in db.execute("SELECT role,payload FROM onet_record WHERE dataset='Job Titles'"):
                role = "onet:" + code
                if role in self.roles:
                    _, full, short, _ = json.loads(payload)
                    for label in (full, short):
                        if label and label != "n/a":
                            self.titles[tokens(label)].add(role)
            for uri, cid, en, uk, importance in db.execute(
                """SELECT r.occupation_uri,c.id,c.label_en,c.label_uk,r.importance FROM esco_relation r
                   JOIN esco_concept c ON c.uri=r.skill_uri WHERE c.kind='skill'
                   ORDER BY CASE r.importance WHEN 'essential' THEN 1 ELSE 0 END"""
            ):
                self.skills["esco:" + uri.rsplit("/", 1)[1]]["esco:skill:" + cid] = (en, uk, importance)
            for role, sid, label, kind in db.execute("SELECT role,id,label,kind FROM onet_skill"):
                self.skills["onet:" + role][sid] = (label, "", kind)

    def add_role(self, key, en, uk, about, about_uk):
        self.roles[key] = {"id": key, "name_en": en, "name_uk": uk, "about_en": about, "about_uk": about_uk}
        for label in (en, *uk.split("/"), uk):
            if label:
                self.titles[tokens(label)].add(key)

    def crosswalk(self, path):
        """Load explicitly named columns, preserving mapping relation and direction."""
        with Path(path).open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream)
            official = ("O*NET Id", "ESCO or ISCO URI", "Type of Match")
            normalized = ("onet", "esco", "relation")
            for _ in range(30):
                header = next(rows, [])
                if set(official) <= set(header):
                    columns = official
                    break
                if set(normalized) <= set(header):
                    columns = normalized
                    break
            else:
                raise ValueError("Expected the official EC CSV or onet,esco,relation")
            reader = (dict(zip(header, values, strict=True)) for values in rows if len(values) == len(header))
            onet_col, esco_col, relation_col = columns
            kept = ignored = 0
            for row in reader:
                onet = "onet:" + (row[onet_col] or "").strip()
                esco = "esco:" + (row[esco_col] or "").strip().rsplit("/", 1)[-1]
                relation = (row[relation_col] or "").strip().rsplit("/", 1)[-1]
                if onet not in self.roles or esco not in self.roles or relation not in {
                    "exactMatch", "closeMatch", "broadMatch", "narrowMatch", "relatedMatch",
                }:
                    ignored += 1
                    continue
                self.links[onet].add((esco, relation))
                self.links[esco].add((onet, relation))
                kept += 1
            return {"accepted_rows": kept, "unresolved_rows": ignored}

    def occupation(self, item):
        if item.occupation:
            if item.occupation not in self.roles:
                raise ValueError("Reviewed occupation is absent in this taxonomy release")
            return item.occupation, "reviewed", []
        candidates = sorted(self.titles.get(tokens(item.title), ()))
        esco = [role for role in candidates if role.startswith("esco:")]
        onet = [role for role in candidates if role.startswith("onet:")]
        if len(candidates) == 1:
            return candidates[0], "suggested", candidates
        if len(esco) == 1 and onet and all((esco[0], "exactMatch") in self.links[role] for role in onet):
            return esco[0], "suggested", candidates
        return "", "ambiguous" if candidates else "unmapped", candidates

    def profile(self, role):
        if role not in self.roles:
            raise ValueError("Occupation not found")
        return {
            **self.roles[role],
            "related": [{"role": self.roles[code], "row_relation": relation,
                         "row_direction": "onet-to-esco", "source": CROSSWALK}
                        for code, relation in sorted(self.links[role])],
            "reference_skills": [{"id": sid, "name_en": en, "name_uk": uk, "kind": kind}
                                 for sid, (en, uk, kind) in sorted(self.skills[role].items())],
        }

    def observed(self, role, text):
        lexicon = defaultdict(set)
        related_skills = {**self.skills[role]}
        for neighbor, relation in self.links[role]:
            if relation == "exactMatch":
                related_skills.update(self.skills[neighbor])
        for sid, (en, uk, kind) in related_skills.items():
            for label in (en, uk):
                key = tokens(label)
                if 2 <= len(key) <= 6 or (len(key) == 1 and kind == "tool" and key[0] in SINGLE_TOOL):
                    lexicon[key].add(sid)
        found = set()
        sizes = {len(phrase) for phrase in lexicon}
        # Never join across line breaks or sentence boundaries.
        for block in re.split(r"[\n.!?;]+\s*", text):
            words = tokens(block)
            for i in range(len(words)):
                for size in sizes:
                    values = lexicon.get(words[i:i+size], ())
                    if len(values) == 1:
                        found.update(values)
        return sorted(found)


def jooble_rows(jobs):
    for row in jobs:
        try:
            data = jooble.normalized(row)
            yield listing(data) if data is not None else "unverified_location"
        except jooble.UnsupportedLink:
            yield "unsupported_jooble_link"
        except ValueError:
            yield "invalid_jooble_record"


def batches(manifest_path):
    manifest = Path(manifest_path)
    config = read_feed(manifest)
    if not config or len(config) > 50:
        raise ValueError("Expected one to fifty configured feeds")
    used = set()
    jooble_pages = 0
    for row in config:
        if not isinstance(row, dict):
            raise ValueError("Invalid source configuration")
        source = limited(row.get("source"), "source", 80)
        if not BOARD.fullmatch(source) or source in used:
            raise ValueError("Expected unique source codes")
        used.add(source)
        market = limited(row.get("market"), "market", 10)
        if not MARKET.fullmatch(market):
            raise ValueError("Market must be a country or subdivision code")
        observed = date.fromisoformat(limited(row.get("observed"), "observed date", 10))
        if observed > date.today():
            raise ValueError("Observation is in the future")
        fmt = row.get("format", "normalized")
        if fmt not in {"normalized", "lever", "jooble-ua"}:
            raise ValueError("Unknown source format")
        if fmt == "lever" and market != "ZZ":
            raise ValueError("Use market ZZ for Lever; source locations are unverified")
        if fmt == "jooble-ua":
            if market != "UA":
                raise ValueError("The Jooble Ukraine importer only accepts market UA")
            if "file" in row:
                if "keywords" in row or row.get("allow_live_import"):
                    raise ValueError("Choose either a Jooble export or a live import")
                path = manifest.parent / limited(row.get("file"), "feed file", 300)
                jobs = jooble.exported(path)
            else:
                if row.get("allow_live_import") is not True:
                    raise ValueError("Confirm that your Jooble terms permit storing and aggregating the data")
                pages = row.get("pages", 1)
                if type(pages) is not int or not 1 <= pages <= 3 or jooble_pages + pages > 9:
                    raise ValueError("Jooble pilot allows up to 3 pages per feed and 9 total per build")
                jooble_pages += pages
                jobs = jooble.approved_jobs(row.get("keywords"), row.get("location"), pages)
            yield source, market, observed.isoformat(), jooble_rows(jobs), fmt
            continue
        if fmt == "lever" and "board" in row:
            jobs = lever_fetch(row["board"], row.get("region", "global"), pages=row.get("pages", 8))
        else:
            jobs = read_feed(manifest.parent / limited(row.get("file"), "feed file", 300))
        company = limited(row.get("company", ""), "company", 160, required=False)
        yield source, market, observed.isoformat(), (
            (lever_listing(job, company) if fmt == "lever" else listing(job)) for job in jobs
        ), fmt


def build(path, taxonomy, feeds, walk=None):
    """A validated replacement snapshot. Never mutate the reference or a progress database."""
    path = Path(path)
    if path.exists():
        with closing(_open(path)) as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != MARKET_ID:
                raise ValueError("Output is not a GEN-OS market snapshot")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".market-", delete=False) as f:
        scratch = Path(f.name)
    counts = Counter()
    try:
        with closing(sqlite3.connect(scratch)) as db, db:
            db.executescript(f"""
                PRAGMA application_id={MARKET_ID};
                PRAGMA user_version=2;
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE vacancy (
                    source TEXT NOT NULL, ad_id TEXT NOT NULL, market TEXT NOT NULL, observed TEXT NOT NULL,
                    url TEXT NOT NULL, url_key TEXT NOT NULL, title TEXT NOT NULL, company TEXT NOT NULL, place TEXT NOT NULL,
                    role TEXT NOT NULL, decision TEXT NOT NULL, proposals TEXT NOT NULL, skills TEXT NOT NULL,
                    salary_min REAL, salary_max REAL, currency TEXT, period TEXT, basis TEXT,
                    salary_disclosed INTEGER NOT NULL, employment TEXT NOT NULL, source_updated TEXT NOT NULL,
                    PRIMARY KEY(source,ad_id), UNIQUE(market,url_key)
                );
                CREATE INDEX by_role ON vacancy(market,role,decision,observed);
                CREATE TABLE occupation (id TEXT PRIMARY KEY, profile TEXT NOT NULL);
            """)
            db.executemany("INSERT INTO meta VALUES (?,?)", (
                ("editions", json.dumps(taxonomy.editions)), ("crosswalk", json.dumps(walk)),
            ))
            db.executemany("INSERT INTO occupation VALUES (?,?)", (
                (role, json.dumps(taxonomy.profile(role), ensure_ascii=False)) for role in taxonomy.roles
            ))
            for source, market, observed, vacancies, fmt in feeds:
                for item in vacancies:
                    if fmt == "jooble-ua" and isinstance(item, str):
                        counts[item] += 1
                        continue
                    pay = item.pay
                    # Lever's location is free-text (possibly several countries). An operator-supplied
                    # board-wide market must not manufacture geography or comparable salary cohorts.
                    market_key = "ZZ" if fmt == "lever" else market
                    evidence = item.requirements
                    role, decision, candidates = taxonomy.occupation(item)
                    mentioned = taxonomy.observed(role, evidence) if role else []
                    cur = db.execute(
                        "INSERT INTO vacancy VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT DO NOTHING",
                        (source, item.key, market_key, observed, item.url, url_key(item.url), item.title,
                         item.company, item.place, role, decision, json.dumps(candidates),
                         json.dumps(mentioned), pay.minimum if pay else None, pay.maximum if pay else None,
                         pay.currency if pay else None, pay.period if pay else None, pay.basis if pay else None,
                         int(bool(pay) or item.salary_disclosed), item.employment, item.source_updated)
                    )
                    counts[decision if cur.rowcount else "duplicate"] += 1
            db.execute("INSERT INTO meta VALUES (?,?)", ("counts", json.dumps(counts)))
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)
    return dict(counts)


class MarketSnapshot:
    def __init__(self, path):
        self.path = Path(path)
        with closing(_open(path)) as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != MARKET_ID:
                raise ValueError("Expected a GEN-OS market snapshot")

    def overview(self, scope, since, until, *, limit=80):
        with closing(_open(self.path)) as db:
            rows = db.execute(
                """SELECT o.profile, count(*) n FROM vacancy v JOIN occupation o ON o.id=v.role
                   WHERE v.market=? AND v.observed BETWEEN ? AND ?
                   GROUP BY o.id ORDER BY n DESC,o.id LIMIT ?""", (scope, since, until, limit)
            )
            roles = []
            for raw, count in rows:
                profile = json.loads(raw)
                roles.append({k: profile[k] for k in ("id", "name_en", "name_uk")} | {"count": count})
            decisions = dict(db.execute("SELECT decision,count(*) FROM vacancy WHERE market=? AND "
                                        "observed BETWEEN ? AND ? GROUP BY decision", (scope,since,until)))
            scopes = [row[0] for row in db.execute("SELECT DISTINCT market FROM vacancy ORDER BY market")]
            return {"roles": roles, "decisions": decisions, "markets": scopes}

    def detail(self, role, scope, since, until):
        with closing(_open(self.path)) as db:
            found = db.execute("SELECT profile FROM occupation WHERE id=?", (role,)).fetchone()
            if not found:
                raise ValueError("Unknown occupation")
            profile = json.loads(found[0])
            db.row_factory = sqlite3.Row
            rows = list(db.execute("SELECT * FROM vacancy WHERE role=? AND market=? AND observed BETWEEN ? AND ? "
                                   "ORDER BY observed DESC,source,ad_id", (role,scope,since,until)))
            meta = {k: json.loads(v) for k, v in db.execute("SELECT key,value FROM meta")}
            has_coverage = db.execute("PRAGMA user_version").fetchone()[0] >= 2
        words = Counter()
        groups = defaultdict(list)
        disclosed = comparable = 0
        for row in rows:
            words.update(json.loads(row["skills"]))
            if has_coverage and scope != "ZZ":
                disclosed += row["salary_disclosed"]
            if row["currency"] and scope != "ZZ":
                comparable += 1
                groups[(row["currency"], row["period"], row["basis"], row["decision"])].append((row["salary_min"], row["salary_max"]))
        labels = {item["id"]: item for item in profile["reference_skills"]}
        for related in profile["related"]:
            if related["row_relation"] == "exactMatch":
                with closing(_open(self.path)) as db:
                    data = db.execute("SELECT profile FROM occupation WHERE id=?", (related["role"]["id"],)).fetchone()
                    if data:
                        labels.update({x["id"]: x for x in json.loads(data[0])["reference_skills"]})
        profile.update({
            "market": scope, "since": since, "until": until, "vacancies": len(rows),
            "reviewed": sum(row["decision"] == "reviewed" for row in rows),
            "suggested": sum(row["decision"] == "suggested" for row in rows),
            "editions": meta["editions"],
            "observed_skills": [{**labels[key], "mentions": n} for key,n in words.most_common() if key in labels],
            "pay_coverage": {"disclosed": disclosed, "comparable": comparable} if has_coverage and scope != "ZZ" else None,
            "salary": [{"currency": k[0], "period": k[1], "basis": k[2], "match": k[3], "n": len(ranges),
                        "median_min": median(lo for lo,_ in ranges) if len(ranges) >= MIN_PAY_SAMPLE else None,
                        "median_max": median(hi for _,hi in ranges) if len(ranges) >= MIN_PAY_SAMPLE else None}
                       for k,ranges in sorted(groups.items())],
            "examples": [{k: row[k] for k in (
                "source", "observed", "url", "title", "company", "place", "decision", "employment", "source_updated"
            ) if k in row.keys()}
                         for row in rows[:20]],
        })
        return profile

    def compare(self, current, target, scope, since, until):
        if current == target:
            raise ValueError("Choose two different occupations")
        before = self.detail(current, scope, since, until)
        after = self.detail(target, scope, since, until)
        initial = {row["id"] for row in before["reference_skills"]}
        mentioned = {row["id"]: row["mentions"] for row in after["observed_skills"]}
        rows = [
            {**row, "mentions": mentioned.get(row["id"], 0)}
            for row in after["reference_skills"]
        ]
        rows.sort(key=lambda row: (-row["mentions"], row["name_en"].casefold()))
        return {
            "current_role": before["id"], "target_role": after["id"], "market": scope,
            "since": since, "until": until, "target_vacancies_in_sample": after["vacancies"],
            "shared_reference_skills": [row for row in rows if row["id"] in initial],
            "target_only_reference_skills": [row for row in rows if row["id"] not in initial],
            "note": "Equal taxonomy IDs only. A role profile is not evidence of personal proficiency. "
                    "Cross-taxonomy skills may use different IDs and are not treated as equivalent.",
        }

    def review(self, *, limit=200):
        with closing(_open(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) | {"proposals": json.loads(row["proposals"])} for row in db.execute(
                """SELECT source,ad_id,title,market,observed,decision,url,proposals FROM vacancy
                   WHERE decision!='reviewed' ORDER BY decision,source,ad_id LIMIT ?""", (limit,)
            )]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "list", "detail", "compare", "review"))
    parser.add_argument("--market-db", type=Path, required=True)
    parser.add_argument("--catalog-db", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--crosswalk", type=Path)
    parser.add_argument("--scope", default="UA")
    parser.add_argument("--since", default="2000-01-01")
    parser.add_argument("--until", default=date.today().isoformat())
    parser.add_argument("--occupation")
    parser.add_argument("--from-occupation")
    args = parser.parse_args()
    try:
        since, until = date.fromisoformat(args.since), date.fromisoformat(args.until)
        if since > until or not MARKET.fullmatch(args.scope):
            raise ValueError("Invalid market or period")
        if args.action == "build":
            if not args.catalog_db or not args.manifest:
                raise ValueError("Build requires --catalog-db and --manifest")
            tax = Taxonomy(args.catalog_db)
            walk = tax.crosswalk(args.crosswalk) if args.crosswalk else None
            result = {"crosswalk": walk, "vacancies": build(args.market_db, tax, batches(args.manifest), walk)}
        else:
            snapshot = MarketSnapshot(args.market_db)
            if args.action == "list":
                result = snapshot.overview(args.scope, since.isoformat(), until.isoformat())
            elif args.action == "review":
                result = snapshot.review()
            elif args.action == "compare":
                result = snapshot.compare(args.from_occupation, args.occupation, args.scope,
                                          since.isoformat(), until.isoformat())
            else:
                result = snapshot.detail(args.occupation, args.scope, since.isoformat(), until.isoformat())
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
