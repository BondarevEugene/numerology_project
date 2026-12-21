"""Optional, consent-gated ordering of reviewed practices via the Responses API.

There is no free-form task generation, user identifier, profile, or measurement
in the request. The calling week module checks all returned IDs again.
"""

from json import JSONDecodeError, dumps, loads
import re
from threading import BoundedSemaphore
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener, ProxyHandler

ENDPOINT = "https://api.openai.com/v1/responses"
LANGUAGES = {"ru", "uk", "en"}
VECTORS = ("mind", "body", "soul")
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}")
MAX_RESPONSE = 32768
GATE = BoundedSemaphore(1)


class _RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _payload(context, model):
    if set(context) != {"language", "priority", "minutes", "catalog"}:
        raise ValueError("Unexpected selector context")
    language, priority, minutes = (context[key] for key in ("language", "priority", "minutes"))
    if (language not in LANGUAGES or priority not in (*VECTORS, "balanced")
            or type(minutes) is not int or minutes not in (5, 10, 15)):
        raise ValueError("Invalid selector choices")
    catalog = context["catalog"]
    if not isinstance(catalog, (list, tuple)) or not 7 <= len(catalog) <= 72:
        raise ValueError("Invalid selector catalogue")
    allowed = {}
    candidates = []
    for row in catalog:
        if set(row) != {"id", "vector", "text", "minutes"}:
            raise ValueError("Unexpected practice fields")
        key, vector, text, duration = (row[k] for k in ("id", "vector", "text", "minutes"))
        if (not isinstance(key, str) or not ID.fullmatch(key) or vector not in VECTORS
                or not isinstance(text, str) or not 1 <= len(text) <= 250
                or type(duration) is not int or not 1 <= duration <= minutes):
            raise ValueError("Invalid reviewed practice")
        allowed.setdefault(vector, []).append(key)
        candidates.append({"id": key, "vector": vector, "minutes": duration, "text": text})
    if any(len(set(ids)) != len(ids) or len(ids) < 7 for ids in allowed.values()):
        raise ValueError("Insufficient distinct practices")
    day = {
        "type": "object",
        "properties": {v: {"type": "string", "enum": ids} for v, ids in allowed.items()},
        "required": list(allowed), "additionalProperties": False,
    }
    payload = {
        "model": model,
        "instructions": (
            "Arrange approved activity IDs into seven varied days, one for each enabled "
            "vector per day. Put approachable activities first and respect the selected focus. "
            "Use only the supplied IDs in their original vector. Do not repeat IDs within a "
            "vector over the week. Return only the structured plan. Do not write new activities."
        ),
        "input": dumps({"language": language, "priority": priority, "minutes": minutes,
                        "catalog": candidates}, ensure_ascii=False, separators=(",", ":")),
        "text": {"format": {
            "type": "json_schema", "name": "reviewed_week", "strict": True,
            "schema": {"type": "object", "properties": {"days": {"type": "array", "items": day}},
                       "required": ["days"], "additionalProperties": False},
        }},
        "store": False,
        "max_output_tokens": 1100,
    }
    return payload, allowed


def _parse(result, allowed):
    if not isinstance(result, dict) or result.get("status") != "completed":
        return None
    pieces = [
        part.get("text", "")
        for item in result.get("output", [])
        if isinstance(item, dict) and item.get("type") == "message"
        for part in item.get("content", [])
        if isinstance(part, dict) and part.get("type") == "output_text"
    ]
    value = loads("".join(pieces))
    if not isinstance(value, dict) or set(value) != {"days"}:
        return None
    days = value["days"]
    if not isinstance(days, list) or len(days) != 7:
        return None
    used = {v: set() for v in allowed}
    for row in days:
        if not isinstance(row, dict) or set(row) != set(allowed):
            return None
        for v, key in row.items():
            if not isinstance(key, str) or key not in allowed[v] or key in used[v]:
                return None
            used[v].add(key)
    return days


def selector_from_environment(environ):
    """No default model or API key. Operations must opt in via dedicated variables."""
    if environ.get("GENOS_WEEK_AI_ENABLED") != "1":
        return None
    model = environ.get("GENOS_WEEK_AI_MODEL", "")
    key = environ.get("GENOS_WEEK_AI_API_KEY", "")
    if not MODEL.fullmatch(model) or not 8 <= len(key) <= 512 or not key.isascii() or any(c.isspace() for c in key):
        return None

    def arrange(context):
        if not GATE.acquire(blocking=False):
            return None
        try:
            payload, allowed = _payload(context, model)
            request = Request(ENDPOINT, data=dumps(payload).encode("utf-8"),
                              headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
                              method="POST")
            # Never forward authorization to a redirect target or ambient proxy.
            with build_opener(ProxyHandler({}), _RejectRedirect()).open(request, timeout=5) as response:
                body = response.read(MAX_RESPONSE + 1)
            if len(body) > MAX_RESPONSE:
                return None
            return _parse(loads(body), allowed)
        except (HTTPError, URLError, OSError, JSONDecodeError, UnicodeError, ValueError, TypeError):
            # Do not log the request, response, or credential.
            return None
        finally:
            GATE.release()

    return arrange
