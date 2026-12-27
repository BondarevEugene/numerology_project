"""Owner-only checks and private bounded recoverable copies on an isolated volume."""
import asyncio
import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import backup_guard
from knowledge_health import probe
from numerology_bot.editorial import _ReadFailure
from numerology_bot.knowledge_store import KnowledgeCatalog, seed_rows, open_knowledge
from test_num_admin import csrf, login, setup


def test_verified_snapshot_exists_and_does_not_replace(tmp_path, monkeypatch):
    app, path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    monkeypatch.setattr(backup_guard,"MOUNT",tmp_path)
    now=datetime(2026,12,27,tzinfo=UTC)
    assert backup_guard.create(path,now=now)=="created"
    assert backup_guard.create(path,now=now)=="exists"
    root=backup_guard.snapshot_root()
    folder=root/"snapshot-2026-12-27"
    info=json.loads((folder/"manifest.json").read_text())
    for item in info["files"]:
        f=folder/item["name"]
        assert f.stat().st_mode & 0o077==0
        assert hashlib.sha256(f.read_bytes()).hexdigest()==item["sha256"]
        with sqlite3.connect(f) as conn:
            assert conn.execute("PRAGMA integrity_check").fetchone()==("ok",)
    assert len(backup_guard.status())==1
    for delta in (1,2):
        assert backup_guard.create(path,now=now+timedelta(days=delta))=="created"
    with pytest.raises(backup_guard.BackupError,match="retention_limit"):
        backup_guard.create(path,now=now+timedelta(days=3))
    assert len(backup_guard.status())==3
    assert (folder/"portal.sqlite3").exists()


def test_snapshot_refuses_missing_and_unsafe_source(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_guard,"MOUNT",tmp_path)
    with pytest.raises(backup_guard.BackupError,match="no_persistent_database"):
        backup_guard.create(tmp_path/"missing.db")
    _,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    link=tmp_path/"linked.db"
    link.symlink_to(path)
    assert not backup_guard.eligible(link)


def test_probe_categorizes_synthetic_results(tmp_path):
    import copy
    path=tmp_path/"x"
    open_knowledge(path)
    async def valid(*_): return {"records":{str(k):v for k,v in seed_rows().items()}}
    async def incomplete(*_): return {"records":{"1":seed_rows()[1]}}
    async def invalid(*_): return {"records":{str(k):{} for k in range(1,10)}}
    async def error(*_): raise _ReadFailure("query","table_missing")
    async def different(*_):
        rows=copy.deepcopy(seed_rows());rows[8]["depth"][0]+=" Изменение."
        return {"records":{str(k):v for k,v in rows.items()}}
    for reader,state in ((valid,"ready"),(different,"ready"),(incomplete,"incomplete"),(invalid,"invalid"),(error,"unavailable"),(None,"not_configured")):
        result=asyncio.run(probe(KnowledgeCatalog(tmp_path/"x",reader)))
        assert result["state"]==state
        assert result["local_count"]==9
        if reader is valid: assert result["matches"]==9
        elif reader is different:
            assert result["matches"]==8 and result["comparison"][7]["differences"]==["depth"]
        elif reader in (error,None): assert not result["comparison"]


def test_owner_only_and_snapshot_route(tmp_path,monkeypatch):
    monkeypatch.setattr(backup_guard,"MOUNT",tmp_path)
    app,path=setup(tmp_path,NUMEROLOGY_ADMIN_OWNER_ID="1")
    owner=login(app,"owner-test")
    other=login(app,"client-test")
    route="/admin/knowledge-health"
    assert other.get(route).status_code==404
    assert owner.get(route).status_code==200
    assert owner.post(route,data={"action":"backup"}).status_code==400
    token=csrf(owner,route)
    response=owner.post(route,data={"csrf":token,"action":"backup"})
    assert response.status_code==200 and "Копия создана и проверена" in response.text
    assert len(backup_guard.status())==1
