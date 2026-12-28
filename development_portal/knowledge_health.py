"""Owner-only diagnostics: no credentials, client rows, private texts or writes to Neon."""
import asyncio
import json
import os
import sqlite3
import logging
from contextlib import closing
from pathlib import Path
from datetime import UTC, datetime

from flask import abort, render_template, request
from numerology_bot.knowledge_store import _valid_rows, TABLE
from numerology_bot.editorial import _ReadFailure

import backup_guard
import commerce
import email_delivery
from numerology_admin import admin_role

LOG=logging.getLogger(__name__)


def local_rows(path):
    """Read the actual persisted fallback, without creating or editing it."""
    path=Path(path).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=5)) as conn:
        rows={int(number):json.loads(content) for number,content in conn.execute(
            f"SELECT number,content FROM {TABLE} WHERE locale='ru' AND revision=1")}
    return _valid_rows(rows)


def compare_rows(local,remote):
    blocks=("base","depth","practice","cases","matrix")
    def canonical(value):
        return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"))
    result=[]
    for number in range(1,10):
        left,right=local.get(number),remote.get(number)
        if left is None or right is None:
            result.append({"number":number,"state":"missing","differences":[]})
            continue
        changes=[key for key in blocks if canonical(left.get(key))!=canonical(right.get(key))]
        other_left={k:v for k,v in left.items() if k not in blocks}
        other_right={k:v for k,v in right.items() if k not in blocks}
        if canonical(other_left)!=canonical(other_right):
            changes.append("other")
        result.append({"number":number,"state":"different" if changes else "same","differences":changes})
    return result


async def probe(catalog):
    result={"state":"not_configured","count":0,"stage":"config","reason":"reader_unavailable",
            "local_count":0,"matches":0,"comparison":[]}
    try:
        local=local_rows(catalog.path)
        result["local_count"]=len(local)
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError):
        local={}
    if catalog.reader is None:
        return result
    try:
        data=await asyncio.wait_for(catalog.reader(1,"ru"),timeout=8)
        records=data.get("records") if isinstance(data,dict) else None
        count=len(records) if isinstance(records,dict) else 0
        remote={}
        if isinstance(records,dict):
            try:
                remote={int(key):value for key,value in records.items() if isinstance(value,dict)}
            except (TypeError,ValueError):
                remote={}
        result.update(count=count,stage="validate")
        if count!=9:
            result.update(state="incomplete",reason="missing_rows")
        else:
            try:
                _valid_rows(remote)
            except (ValueError,TypeError,KeyError):
                result.update(state="invalid",reason="invalid_rows")
            else:
                result.update(state="ready",stage="read",reason="ok")
        if local and remote:
            result["comparison"]=compare_rows(local,remote)
            result["matches"]=sum(row["state"]=="same" for row in result["comparison"])
        return result
    except _ReadFailure as error:
        result.update(state="unavailable",stage=error.stage,reason=error.reason)
    except TimeoutError:
        result.update(state="unavailable",stage="read",reason="timeout")
    except Exception:
        result.update(state="unavailable",stage="read",reason="other")
    return result


def startup(catalog):
    """One bounded read from within Railway; log exact parity without data or secrets."""
    try:
        result=asyncio.run(probe(catalog))
        LOG.warning("NUMEROLOGY_CATALOG_PARITY state=%s stage=%s reason=%s local=%d neon=%d same=%d",
                    result["state"],result["stage"],result["reason"],result["local_count"],result["count"],result["matches"])
        if result["comparison"]:
            LOG.warning("NUMEROLOGY_CATALOG_DIFF numbers=%s",",".join(
                str(row["number"])+":"+"+".join(row["differences"] or [row["state"]])
                for row in result["comparison"] if row["state"]!="same") or "none")
    except Exception:
        LOG.warning("NUMEROLOGY_CATALOG_PARITY state=unavailable reason=internal")


def register(app,db):
    @app.get("/admin/launch-readiness")
    def launch_readiness():
        if admin_role(db)!="owner":
            abort(404)
        payment=commerce.policy(db)
        return render_template("launch_readiness.html",
                               payment=payment, mail_configured=email_delivery.configured(),
                               mail_paused=email_delivery.paused(db),
                               backups=backup_guard.status())

    @app.route("/admin/knowledge-health",methods=["GET","POST"])
    def knowledge_health():
        if admin_role(db)!="owner":
            abort(404)
        detail=None
        copied=None
        if request.method=="POST":
            action=request.form.get("action")
            if action=="probe":
                result=asyncio.run(probe(app.config["KNOWLEDGE_CATALOG"]))
                detail={**result,"checked":datetime.now(UTC).isoformat(timespec="seconds")}
            elif action=="backup":
                try:
                    copied=backup_guard.create(app.config["DATABASE"])
                except backup_guard.BackupError as error:
                    copied=str(error)
                except (OSError,ValueError,sqlite3.Error):
                    copied="storage_error"
            elif action=="verify":
                try:
                    copied=backup_guard.verify(request.form.get("label",""))
                except (backup_guard.BackupError,OSError,ValueError,sqlite3.Error):
                    copied="verification_failed"
            else:
                abort(400)
        return render_template("knowledge_health.html",result=detail,copied=copied,
                               backups=backup_guard.status(),
                               configured=bool(os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL")),
                               eligible=backup_guard.eligible(app.config["DATABASE"]),
                               maximum=backup_guard.MAX_SNAPSHOTS)
