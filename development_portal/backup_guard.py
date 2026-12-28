"""Bounded, private SQLite snapshots on the existing volume; never a cloud backup."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

LOG = logging.getLogger(__name__)
MOUNT = Path("/data")
MAX_SNAPSHOTS = 3
RESERVE = 16 * 1024 * 1024


class BackupError(Exception):
    """Static code only, without any path, record or credential."""


def snapshot_root():
    return MOUNT / ".numerology-snapshots"


def eligible(path):
    path = Path(path)
    return MOUNT.is_dir() and not path.is_symlink() and path.is_file() and path.resolve().is_relative_to(MOUNT.resolve())


def private_directory(path):
    if path.is_symlink():
        raise BackupError("unsafe_directory")
    path.mkdir(mode=0o700, exist_ok=True)
    if not path.is_dir() or stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise BackupError("unsafe_directory")


def status():
    root = snapshot_root()
    if not root.is_dir() or root.is_symlink() or stat.S_IMODE(root.stat().st_mode) & 0o077:
        return []
    result = []
    for folder in sorted(root.iterdir(), reverse=True):
        if folder.is_symlink() or not folder.is_dir() or not re.fullmatch(r"snapshot-\d{4}-\d{2}-\d{2}",folder.name):
            continue
        manifest = folder / "manifest.json"
        try:
            if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size > 8192:
                continue
            info = json.loads(manifest.read_text())
            if info["label"] != folder.name or not isinstance(info["files"], list):
                continue
            if set(item["name"] for item in info["files"]) != {"portal.sqlite3","knowledge.sqlite3"} or len(info["files"])!=2:
                continue
            valid=True
            for item in info["files"]:
                file=folder/item["name"]
                if file.is_symlink() or not file.is_file() or file.stat().st_size!=int(item["bytes"]) or stat.S_IMODE(file.stat().st_mode)&0o077 or not re.fullmatch(r"[0-9a-f]{64}",item["sha256"]):
                    valid=False
            if not valid:
                continue
            # Show only documented aggregate metadata, not paths or SQL content.
            result.append({"label":folder.name,"created":info["created"],
                           "bytes":sum(int(item["bytes"]) for item in info["files"]),
                           "files":len(info["files"])})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return result[:MAX_SNAPSHOTS]


def verify(label):
    """Read-only recheck of a private snapshot; never restore over the active DB."""
    if not re.fullmatch(r"snapshot-\d{4}-\d{2}-\d{2}",label):
        raise BackupError("invalid_label")
    if not any(item["label"]==label for item in status()):
        raise BackupError("missing_or_invalid")
    folder=snapshot_root()/label
    if stat.S_IMODE(folder.stat().st_mode)&0o077:
        raise BackupError("unsafe_directory")
    manifest=folder/"manifest.json"
    if stat.S_IMODE(manifest.stat().st_mode)&0o077:
        raise BackupError("unsafe_manifest")
    files=json.loads(manifest.read_text())["files"]
    required={"portal.sqlite3":{"account","route"},
              "knowledge.sqlite3":{"numerology_knowledge_v1"}}
    deadline=time.monotonic()+30
    for item in files:
        source=folder/item["name"]
        with source.open("rb") as handle:
            digest=hashlib.sha256()
            while chunk:=handle.read(1024*1024):
                if time.monotonic()>deadline:
                    raise BackupError("timeout")
                digest.update(chunk)
        if digest.hexdigest()!=item["sha256"]:
            raise BackupError("checksum")
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro&immutable=1",uri=True,timeout=5)) as conn:
            conn.set_progress_handler(lambda: int(time.monotonic()>deadline),1000)
            if conn.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise BackupError("integrity")
            tables={row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not required[item["name"]].issubset(tables):
                raise BackupError("schema")
    return "verified"


def _copy(source, destination, required):
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    deadline = time.monotonic()+30
    def progress(*_):
        if time.monotonic()>deadline:
            raise BackupError("timeout")
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=5)) as original:
        with closing(sqlite3.connect(destination,timeout=5)) as backup:
            original.backup(backup,pages=128,progress=progress,sleep=.1)
            if backup.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise BackupError("integrity")
            tables={row[0] for row in backup.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not required.issubset(tables):
                raise BackupError("schema")
            backup.execute("PRAGMA journal_mode=DELETE")
    with destination.open("rb") as handle:
        digest=hashlib.file_digest(handle,"sha256").hexdigest()
    return {"name":destination.name,"bytes":destination.stat().st_size,"sha256":digest}


def create(path, *, now=None):
    """One snapshot per UTC day; never overwrite or prune any previous copy."""
    path=Path(path)
    knowledge=path.with_name("numerology-knowledge-v1.sqlite3")
    if not eligible(path) or not eligible(knowledge):
        raise BackupError("no_persistent_database")
    root=snapshot_root()
    private_directory(root)
    now=now or datetime.now(UTC)
    label="snapshot-"+now.date().isoformat()
    target=root/label
    if target.exists() or target.is_symlink():
        if any(item["label"]==label for item in status()):
            return "exists"
        raise BackupError("existing_unverified")
    # Count all snapshot directories (even invalid ones) to bound storage.
    if sum(1 for p in root.iterdir() if p.name.startswith("snapshot-"))>=MAX_SNAPSHOTS:
        raise BackupError("retention_limit")
    size=sum(p.stat().st_size+(Path(str(p)+"-wal").stat().st_size if Path(str(p)+"-wal").is_file() else 0)
             for p in (path,knowledge))
    if shutil.disk_usage(MOUNT).free < 2*size+RESERVE:
        raise BackupError("insufficient_space")
    temporary=Path(tempfile.mkdtemp(prefix=".partial-",dir=root))
    try:
        files=[_copy(path.resolve(),temporary/"portal.sqlite3",{"account","route"}),
               _copy(knowledge.resolve(),temporary/"knowledge.sqlite3",{"numerology_knowledge_v1"})]
        with (temporary/"manifest.json").open("x",encoding="utf-8") as handle:
            json.dump({"label":label,"created":now.isoformat(),"files":files},handle)
        (temporary/"manifest.json").chmod(0o600)
        # Rename a complete, nonempty directory. If another copy already won,
        # never replace it (nonempty destination directories cannot be replaced).
        try:
            temporary.rename(target)
        except OSError:
            if any(item["label"]==label for item in status()):
                return "exists"
            raise
        return "created"
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def startup(path):
    """Protect existing databases before schema initialization. Skip development."""
    try:
        if not eligible(path) or not eligible(Path(path).with_name("numerology-knowledge-v1.sqlite3")):
            return
        LOG.info("Numerology local snapshot: %s",create(path))
    except BackupError as error:
        LOG.warning("Numerology local snapshot skipped: %s",str(error))
    except (OSError,sqlite3.Error,ValueError):
        LOG.warning("Numerology local snapshot skipped: storage_error")
