"""Each user's files for workflow media steps (fork G4).

:class:`AssetStore` keeps the background beds a user uploads for the Mix step;
:class:`ExportStore` keeps the copies the Export step makes, keyed by the id of
the Exports row (``export_history``) they belong to. Both are capped per user:
an upload past the cap is refused, an export past it pushes out the oldest.

Files live under a directory per user named by a hash of the subject, so a
subject never becomes a path.
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

MAX_ASSET_BYTES = 50 * 1024 * 1024
MAX_ASSETS = 20
MAX_ASSET_TOTAL = 500 * 1024 * 1024
MAX_EXPORTS = 500
MAX_EXPORT_TOTAL = 5 * 1024 * 1024 * 1024
MAX_NAME = 200


class AssetLimit(Exception):
    """The upload would exceed the user's file count or total size."""


def _user_dir(root: Path, sub: str) -> Path:
    return root / hashlib.sha256(sub.encode("utf-8")).hexdigest()[:32]


def _valid_id(value: str) -> bool:
    return bool(value) and len(value) <= 64 and all(c.isalnum() or c in "-_" for c in value)


class _Store:
    table = ""

    def __init__(self, db_path: Callable[[], str], root: Callable[[], Path]):
        self._db_path = db_path
        self._root = root

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path())
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _file(self, sub: str, item_id: str) -> Path:
        return _user_dir(self._root(), sub) / item_id

    def path(self, sub: str, item_id: str) -> Path | None:
        if not _valid_id(item_id):
            return None
        with self._tx() as conn:
            row = conn.execute(f"SELECT 1 FROM {self.table} WHERE sub = ? AND id = ?",
                               (sub, item_id)).fetchone()
        path = self._file(sub, item_id)
        return path if row and path.is_file() else None

    def delete(self, sub: str, item_id: str) -> bool:
        if not _valid_id(item_id):
            return False
        with self._tx() as conn:
            gone = conn.execute(f"DELETE FROM {self.table} WHERE sub = ? AND id = ?",
                                (sub, item_id)).rowcount > 0
        self._file(sub, item_id).unlink(missing_ok=True)
        return gone


@dataclass(frozen=True)
class Asset:
    id: str
    name: str
    size: int
    created_at: float

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "size": self.size,
                "created_at": self.created_at}


class AssetStore(_Store):
    table = "xelto_workflow_asset"

    def list(self, sub: str) -> list[Asset]:
        with self._tx() as conn:
            rows = conn.execute("SELECT id, name, size, created_at FROM xelto_workflow_asset "
                                "WHERE sub = ? ORDER BY created_at DESC, id", (sub,)).fetchall()
        return [Asset(*row) for row in rows]

    def add(self, sub: str, name: str, source: Path) -> Asset:
        """Take ``source`` (a checked upload) as a new asset; the file is moved."""
        size = source.stat().st_size
        asset = Asset(secrets.token_hex(8), (name or "audio")[:MAX_NAME], size, time.time())
        with self._tx() as conn:
            count, total = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(size), 0) FROM xelto_workflow_asset WHERE sub = ?",
                (sub,)).fetchone()
            if size > MAX_ASSET_BYTES or count >= MAX_ASSETS or total + size > MAX_ASSET_TOTAL:
                raise AssetLimit
            target = self._file(sub, asset.id)
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)
            conn.execute("INSERT INTO xelto_workflow_asset(sub, id, name, size, created_at) "
                         "VALUES (?,?,?,?,?)", (sub, asset.id, asset.name, size, asset.created_at))
        return asset


class ExportStore(_Store):
    table = "xelto_workflow_export"

    def filename(self, sub: str, export_id: str) -> str | None:
        with self._tx() as conn:
            row = conn.execute("SELECT filename FROM xelto_workflow_export "
                               "WHERE sub = ? AND id = ?", (sub, export_id)).fetchone()
        return row[0] if row else None

    def put(self, sub: str, export_id: str, filename: str, data: bytes) -> list[str]:
        """Keep a copy; returns the ids of older copies removed to stay under the cap."""
        if not _valid_id(export_id):
            raise ValueError("bad export id")
        target = self._file(sub, export_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        with self._tx() as conn:
            conn.execute("INSERT OR REPLACE INTO xelto_workflow_export"
                         "(sub, id, filename, size, created_at) VALUES (?,?,?,?,?)",
                         (sub, export_id, filename[:MAX_NAME], len(data), time.time()))
            rows = conn.execute("SELECT id, size FROM xelto_workflow_export WHERE sub = ? "
                                "ORDER BY created_at DESC, rowid DESC", (sub,)).fetchall()
            removed, total = [], 0
            for index, (item_id, size) in enumerate(rows):
                total += size
                if item_id != export_id and (index >= MAX_EXPORTS or total > MAX_EXPORT_TOTAL):
                    removed.append(item_id)
            conn.executemany("DELETE FROM xelto_workflow_export WHERE sub = ? AND id = ?",
                             [(sub, i) for i in removed])
        for item_id in removed:
            self._file(sub, item_id).unlink(missing_ok=True)
        return removed
