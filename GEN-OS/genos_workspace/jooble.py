"""Jooble Ukraine: offline importer and an opt-in, non-persisting API check."""

from argparse import ArgumentParser
from datetime import datetime
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://ua.jooble.org/api/"
KEY_ENV = "GENOS_JOOBLE_UA_KEY"
JOB_PATH = re.compile(r"/(?:jdp|desc)/(?P<id>-?[0-9]{1,40})/?")
MAX_BYTES = 4 * 1024 * 1024
MAX_JOBS = 10_000

# Exact aliases only. Remote without a verified locality, foreign and
# multi-region labels are left out rather than attributed to a city/country.
LOCATIONS = frozenset("""
київ киев kyiv kiev львів львов lviv одеса одесса odesa odessa
дніпро днепр dnipro харків харьков kharkiv полтава poltava
вінниця винница vinnytsia черкаси черкассы cherkasy
запоріжжя запорожье zaporizhzhia україна украина ukraine
""".split())
NUMBER = r"(?:[0-9]{1,3}(?: [0-9]{3}){1,2}|[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,9})"
PERIOD = {
    "/год": "hour", "/год.": "hour", "за годину": "hour", "per hour": "hour", "/hour": "hour",
    "за тиждень": "week", "per week": "week", "/week": "week",
    "/міс": "month", "/міс.": "month", "на місяць": "month", "в месяц": "month", "per month": "month",
    "/month": "month", "за рік": "year", "per year": "year", "/year": "year",
}
CURRENCIES = {"грн": "UAH", "uah": "UAH", "usd": "USD", "eur": "EUR", "pln": "PLN"}
BASES = {"брутто": "gross", "gross": "gross", "нетто": "net", "net": "net",
         "до податків": "gross", "після податків": "net"}
AMOUNT = re.compile(
    rf"(?P<bound>від |от |до |from |up to )?(?P<lo>{NUMBER})"
    rf"(?:\s*[-–—]\s*(?P<hi>{NUMBER}))?\s*(?P<curr>грн|uah|usd|eur|pln)"
    r"(?P<tail>.*)"
)


def _space(text):
    return " ".join(text.casefold().split())


def _ukraine(place):
    if not isinstance(place, str):
        return False
    value = _space(place)
    if value in LOCATIONS:
        return True
    city, sep, country = value.partition(",")
    return bool(sep) and city.strip() in LOCATIONS and country.strip() in {"україна", "украина", "ukraine"}


def _integer(text):
    return int(re.sub(r"[ ,]", "", text))


def salary(raw):
    """Return whether a stated amount exists and, separately, comparable pay."""
    if not isinstance(raw, str) or len(raw) > 180:
        return False, None
    value = _space(raw)
    disclosed = bool(re.search(r"\d\s*(?:грн|uah|usd|eur|pln)(?![a-zа-яіїєґ])", value))
    m = AMOUNT.fullmatch(value)
    if not m or m["bound"]:
        return disclosed, None
    tail = m["tail"].strip()
    for phrase in sorted(PERIOD, key=len, reverse=True):
        if tail == phrase or tail.startswith(phrase + " "):
            rest = tail[len(phrase):].strip()
            if rest and rest not in BASES:
                return disclosed, None
            lo, hi = _integer(m["lo"]), _integer(m["hi"] or m["lo"])
            if 0 < lo <= hi <= 10**9:
                return True, {"min": lo, "max": hi, "currency": CURRENCIES[m["curr"]],
                              "period": PERIOD[phrase], "basis": BASES.get(rest, "unspecified")}
    return disclosed, None


def _jobs(payload):
    if not isinstance(payload, dict) or not isinstance(rows := payload.get("jobs"), list) or len(rows) > MAX_JOBS:
        raise ValueError("Expected a Jooble response with a jobs array")
    return rows


def exported(path):
    with Path(path).open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("Jooble export exceeds 4 MiB")
    return _jobs(json.loads(content))


class UnsupportedLink(ValueError):
    """A Jooble result did not provide a recognized direct vacancy URL."""


def vacancy_path(link):
    # urlsplit tolerates several controls, so refuse them before parsing.
    if not isinstance(link, str) or len(link) > 4096 or any(
        ch.isspace() or ord(ch) < 32 or ord(ch) == 127 or ch == chr(92) for ch in link
    ):
        raise UnsupportedLink("Invalid Jooble vacancy link")
    try:
        parts = urlsplit(link)
    except ValueError:
        raise UnsupportedLink("Invalid Jooble vacancy link") from None
    if parts.scheme != "https" or parts.netloc.casefold() != "ua.jooble.org" or not JOB_PATH.fullmatch(parts.path):
        raise UnsupportedLink("Expected a direct Ukrainian Jooble vacancy link")
    return parts.path.rstrip("/")


def normalized(row):
    if not isinstance(row, dict):
        raise ValueError("Invalid Jooble job")
    place = row.get("location")
    if not _ukraine(place):
        return None
    key = row.get("id")
    if isinstance(key, bool) or not isinstance(key, (str, int)) or not re.fullmatch(r"-?[0-9]{1,32}", str(key)):
        raise ValueError("Invalid Jooble vacancy ID")
    # Keep the actual direct route returned by Jooble; discard referral parameters.
    link = "https://ua.jooble.org" + vacancy_path(row.get("link"))
    disclosed, pay = salary(row.get("salary"))
    updated = row.get("updated")
    if isinstance(updated, str):
        try:
            updated = datetime.fromisoformat(updated).date().isoformat()
        except ValueError:
            updated = ""
    else:
        updated = ""
    return {"id": str(key), "url": link, "title": row.get("title"), "company": row.get("company") or "",
            "location": place, "requirements": row.get("snippet") or "", "salary": pay,
            "salary_disclosed": disclosed, "employment": row.get("type") or "", "source_updated": updated}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _page(key, keyword, location, page, limit, *, opener=None):
    """Request a bounded page without exposing credentials in errors."""
    if not key:
        raise ValueError(f"Missing {KEY_ENV}: configure a Ukrainian regional key")
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,180}", key):
        raise ValueError(f"Invalid {KEY_ENV} format")
    if not keyword.strip() or len(keyword) > 140 or not _ukraine(location):
        raise ValueError("Use a single keyword or title and a supported Ukrainian locality")
    request = Request(BASE + key, method="POST", headers={"Content-Type": "application/json",
                      "User-Agent": "GEN-OS/Ukraine-market-pilot"},
                      data=json.dumps({"keywords": keyword, "location": location, "page": str(page),
                                       "ResultOnPage": str(limit)}, ensure_ascii=False).encode())
    try:
        with (opener or build_opener(NoRedirect())).open(request, timeout=10) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as err:
        reason = {401: "authorization denied", 403: "check the Ukrainian key and API access",
                  404: "regional endpoint not found", 429: "daily quota reached"}.get(err.code, "provider response")
        raise ValueError(f"Jooble HTTP {err.code}: {reason}") from None
    except (URLError, OSError):
        raise ValueError("Jooble connection failed: check network/TLS") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("Jooble response exceeds 4 MiB")
    try:
        rows = _jobs(json.loads(raw))
    except (ValueError, UnicodeError):
        raise ValueError("Jooble returned an unexpected response format") from None
    return rows


def probe(key, keyword, location, *, opener=None):
    """One read-only query; nothing from the response is stored."""
    rows = _page(key, keyword, location, 1, 10, opener=opener)
    return {"status": "ok", "jobs_on_first_page": len(rows)}


def approved_jobs(keyword, location, pages, *, opener=None):
    """Small manual live import, enabled only for permitted source use."""
    if type(pages) is not int or not 1 <= pages <= 3:
        raise ValueError("Jooble pilot allows one to three pages per import")
    if not isinstance(keyword, str) or not isinstance(location, str):
        raise ValueError("Jooble requires keywords and a Ukrainian location")
    key = os.getenv(KEY_ENV, "")
    for page in range(1, pages + 1):
        rows = _page(key, keyword, location, page, 20, opener=opener)
        if not rows:
            break
        yield from rows


def main():
    parser = ArgumentParser(description="Check the Ukrainian Jooble API without storing its response")
    parser.add_argument("--keywords", default="адміністратор")
    parser.add_argument("--location", default="Київ")
    args = parser.parse_args()
    try:
        answer = probe(os.getenv(KEY_ENV, ""), args.keywords, args.location)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(answer))


if __name__ == "__main__":
    main()
