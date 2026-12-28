"""Immutable editorial chapters and reproducible demographic context.

A separate table preserves the existing author catalog and parity hashes.
The same Russian release is available offline in a validated SQLite snapshot.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sqlite3
import time
from contextlib import closing
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from numerology_bot.editorial import readonly_reader

TABLE = "numerology_social_v1"
PATH = Path(__file__).with_name("social_knowledge_ru.json")
LOG = logging.getLogger(__name__)
FIELDS = ("social", "plus", "minus", "family_find", "family_build")
LISTS = {"careers": 4, "practices": 3, "hobbies": 3}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def safe_url(value):
    u = urlsplit(value)
    return u.scheme == "https" and bool(u.netloc) and not u.username and not u.password and len(value) <= 300


def _text(value, limit=1000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise ValueError("invalid social text")


def validate_rows(rows):
    if not isinstance(rows,dict) or set(rows)!=set(range(1,10)):
        raise ValueError("nine social portraits required")
    for n,row in rows.items():
        if row.get("number")!=n or set(row)!=set(FIELDS)|set(LISTS)|{"number","bios","population","social_stat","sources"}:
            raise ValueError("social schema")
        for k in FIELDS:
            _text(row[k],750)
        for k,count in LISTS.items():
            if not isinstance(row[k],list) or len(row[k])!=count:
                raise ValueError("social list")
            for item in row[k]:
                _text(item,350)
        if len(row["bios"])!=2:
            raise ValueError("two distinct biographies")
        names=set()
        for b in row["bios"]:
            if set(b)!={"name","birth","fact","analogy","url","source_label"}:
                raise ValueError("biography schema")
            moment=date.fromisoformat(b["birth"])
            if (moment.day-1)%9+1!=n or b["name"] in names:
                raise ValueError("birth-day formula")
            names.add(b["name"])
            for k in ("name","source_label","fact","analogy"):
                _text(b[k],450)
            if not safe_url(b["url"]):
                raise ValueError("biography source")
        meta=row["population"]
        counts=meta["counts"]
        if (len(counts)!=9 or any(type(c) is not int or c<0 for c in counts)
                or sum(counts)!=meta["total"] or meta["days"]!=3652 or not safe_url(meta["source"])):
            raise ValueError("population counts")
        if meta!=rows[1]["population"]:
            raise ValueError("inconsistent sample")
        if not safe_url(row["social_stat"]["url"]):
            raise ValueError("stat source")
        for source in row["sources"]:
            if not safe_url(source["url"]):
                raise ValueError("source")
    return rows


@lru_cache(maxsize=1)
def seed_social():
    rows=json.loads(PATH.read_text(encoding="utf-8"))
    return validate_rows({r["number"]:r for r in rows})


def _exact(rows):
    validate_rows(rows)
    if any(fingerprint(row)!=fingerprint(seed_social()[n]) for n,row in rows.items()):
        raise ValueError("social publication differs from approved snapshot")
    return rows


def open_social(path):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path,timeout=5)) as db,db:
        db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE}(
          number INTEGER PRIMARY KEY CHECK(number BETWEEN 1 AND 9),
          locale TEXT NOT NULL CHECK(locale='ru'), revision INTEGER NOT NULL CHECK(revision=1),
          content TEXT NOT NULL CHECK(json_valid(content)))""")
        db.executemany(f"INSERT OR IGNORE INTO {TABLE}(number,locale,revision,content) VALUES(?,'ru',1,?)",
                       [(n,canonical(row)) for n,row in seed_social().items()])
        rows={n:json.loads(content) for n,content in db.execute(
            f"SELECT number,content FROM {TABLE} WHERE locale='ru' AND revision=1")}
    return _exact(rows)


class SocialCatalog:
    QUERY="""SELECT jsonb_object_agg(number,content) AS records FROM public.numerology_social_v1
             WHERE number >= %s AND locale=%s AND revision=1"""

    def __init__(self,path,reader=None):
        self.path=path
        self.reader=reader
        self.cached=None
        self.expires=0.0

    @classmethod
    def from_env(cls,path):
        reader=None
        dsn=os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL","")
        if dsn and os.getenv("NUMEROLOGY_PERSONALITY_V2_ENABLED")=="1":
            try:
                reader=readonly_reader(dsn,query=cls.QUERY)
            except Exception:  # noqa: BLE001 - never log connection details
                LOG.warning("Social portrait read-only configuration unavailable")
        return cls(path,reader)

    async def get(self,number):
        if type(number) is not int or not 1<=number<=9:
            raise ValueError("number")
        if self.cached is not None and time.monotonic()<self.expires:
            rows,source=self.cached
            return rows[number],source
        if self.reader is not None:
            try:
                async with asyncio.timeout(2.5):
                    data=await self.reader(1,"ru")
                    rows=_exact({int(n):r for n,r in data["records"].items()})
                self.cached,self.expires=(rows,"neon"),time.monotonic()+300
                return rows[number],"neon"
            except Exception:  # noqa: BLE001 - never log DSN or row data
                LOG.warning("Social portrait Neon unavailable or out of parity")
        try:
            rows=await asyncio.to_thread(open_social,self.path)
            source="sqlite"
        except (OSError,sqlite3.Error,ValueError):
            rows=seed_social()
            source="bundled"
            LOG.warning("Social portrait SQLite unavailable; using approved embedded release")
        self.cached,self.expires=(rows,source),time.monotonic()+60
        return rows[number],source
