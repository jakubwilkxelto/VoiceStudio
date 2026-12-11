"""Workflow libraries on the server, one per user (``xelto_workflow_library``).

Only the definitions are stored: steps, connections, names. Source recordings
and run results stay in the browser's IndexedDB, as upstream keeps them.
Writes carry the revision they were based on; a mismatch means another tab
saved first, and the caller gets the current copy instead of overwriting it.

Calls are synchronous SQLite; the endpoints run them in a worker thread.
"""
from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Stored:
    data: str | None  # JSON text, None when the user has saved nothing yet
    revision: int


class Conflict(Exception):
    def __init__(self, current: Stored):
        super().__init__("workflow library changed since it was read")
        self.current = current


class WorkflowStore:
    def __init__(self, db_path: Callable[[], str]):
        self._db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path())

    @staticmethod
    def _read(conn: sqlite3.Connection, sub: str) -> Stored:
        row = conn.execute("SELECT data, revision FROM xelto_workflow_library WHERE sub = ?",
                           (sub,)).fetchone()
        return Stored(row[0], row[1]) if row else Stored(None, 0)

    def get(self, sub: str) -> Stored:
        conn = self._connect()
        try:
            return self._read(conn, sub)
        finally:
            conn.close()

    def put(self, sub: str, data: str, base_revision: int) -> int:
        """Save ``data`` if the stored revision is still ``base_revision``; the new revision."""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            current = self._read(conn, sub)
            if current.revision != base_revision:
                conn.rollback()
                raise Conflict(current)
            revision = current.revision + 1
            conn.execute(
                """INSERT INTO xelto_workflow_library(sub, data, revision, updated_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(sub) DO UPDATE SET data = excluded.data,
                     revision = excluded.revision, updated_at = excluded.updated_at""",
                (sub, data, revision, time.time()),
            )
            conn.commit()
            return revision
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()
