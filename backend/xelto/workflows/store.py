"""Workflow runs and webhook tokens in the fork's database (``x0004``).

Synchronous SQLite, like :mod:`xelto.workflow_store`; callers run it in a
worker thread. Every read takes the owner's ``sub``, so one user can never
name another user's run.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from xelto.identity import Identity

LIVE = ("queued", "running")
INTERRUPTED = "interrupted by a server restart"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Run:
    id: str
    sub: str
    doc_id: str
    hook: str | None
    status: str
    items: list[dict]
    error: str | None
    created_at: float
    updated_at: float
    callback_url: str | None = None
    callback: str | None = None  # delivery of the result: None, "sent" or "failed"
    trigger: str | None = None  # "editor", "api" or "webhook" (fork G5.3); None before x0008
    workflow_name: str | None = None
    # Fork G6.1 (x0009): the workflow as it was run, and how much of it was asked for.
    document: dict | None = None
    mode: str | None = None
    target: str | None = None

    def public(self) -> dict:
        return {
            "id": self.id,
            "workflow_id": self.doc_id,
            "status": self.status,
            "error": self.error,
            "items": self.items,
            "callback": self.callback,
            "trigger": self.trigger,
            "workflow_name": self.workflow_name,
            "mode": self.mode,
            "target": self.target,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class Hook:
    sub: str
    doc_id: str
    owner: Identity
    created_at: float


def _run(row) -> Run:
    return Run(row[0], row[1], row[2], row[3], row[4], json.loads(row[5]), row[6], row[7], row[8],
               row[9], row[10], row[11], row[12], json.loads(row[13]) if row[13] else None,
               row[14], row[15])


_RUN_COLUMNS = ("id, sub, doc_id, hook, status, items, error, created_at, updated_at, "
                "callback_url, callback, trigger, workflow_name, document, mode, target")
TRIGGERS = ("editor", "api", "webhook")
MAX_LIST = 100


class RunStore:
    def __init__(self, db_path: Callable[[], str]):
        self._db_path = db_path

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path())
        try:
            with conn:  # commits, or rolls back on error
                yield conn
        finally:
            conn.close()

    # ── runs

    def create(self, sub: str, doc_id: str, items: list[dict], hook: str | None,
               callback_url: str | None = None, trigger: str | None = None,
               workflow_name: str | None = None, document: dict | None = None,
               mode: str | None = None, target: str | None = None) -> Run:
        now = time.time()
        run = Run(uuid.uuid4().hex, sub, doc_id, hook, "queued", items, None, now, now,
                  callback_url, None, trigger, workflow_name, document, mode, target)
        with self._tx() as conn:
            conn.execute(
                f"INSERT INTO xelto_workflow_run({_RUN_COLUMNS}) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run.id, sub, doc_id, hook, run.status, json.dumps(items), None, now, now,
                 callback_url, None, trigger, workflow_name,
                 json.dumps(document) if document is not None else None, mode, target))
        return run

    def set_callback(self, run_id: str, outcome: str) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE xelto_workflow_run SET callback = ? WHERE id = ?",
                         (outcome, run_id))

    def get_any(self, run_id: str) -> Run | None:
        """A run by id alone, for the server's own work (callbacks); never for a caller."""
        with self._tx() as conn:
            row = conn.execute(f"SELECT {_RUN_COLUMNS} FROM xelto_workflow_run WHERE id = ?",
                               (run_id,)).fetchone()
        return _run(row) if row else None

    def update(self, run_id: str, *, status: str, items: list[dict],
               error: str | None = None) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE xelto_workflow_run SET status = ?, items = ?, error = ?, updated_at = ? "
                "WHERE id = ?", (status, json.dumps(items), error, time.time(), run_id))

    def get(self, sub: str, run_id: str) -> Run | None:
        with self._tx() as conn:
            row = conn.execute(f"SELECT {_RUN_COLUMNS} FROM xelto_workflow_run "
                               "WHERE id = ? AND sub = ?", (run_id, sub)).fetchone()
        return _run(row) if row else None

    def get_for_hook(self, hook: str, run_id: str) -> Run | None:
        with self._tx() as conn:
            row = conn.execute(f"SELECT {_RUN_COLUMNS} FROM xelto_workflow_run "
                               "WHERE id = ? AND hook = ?", (run_id, hook)).fetchone()
        return _run(row) if row else None

    def recent(self, sub: str, doc_id: str, limit: int = 20) -> list[Run]:
        with self._tx() as conn:
            rows = conn.execute(f"SELECT {_RUN_COLUMNS} FROM xelto_workflow_run "
                                "WHERE sub = ? AND doc_id = ? ORDER BY created_at DESC LIMIT ?",
                                (sub, doc_id, limit)).fetchall()
        return [_run(r) for r in rows]

    def newest(self, sub: str, limit: int = 500) -> list[Run]:
        """Every run of the owner's, newest first, for clearing old step values."""
        with self._tx() as conn:
            rows = conn.execute(f"SELECT {_RUN_COLUMNS} FROM xelto_workflow_run "
                                "WHERE sub = ? ORDER BY created_at DESC LIMIT ?",
                                (sub, limit)).fetchall()
        return [_run(r) for r in rows]

    def history(self, sub: str, *, status: str | None = None, doc_id: str | None = None,
                before: float | None = None, limit: int = 50) -> list[Run]:
        """The owner's runs of every workflow, newest first (fork G5.3).

        ``before`` is the ``created_at`` of the last run a caller already has."""
        where, args = ["sub = ?"], [sub]
        if status:
            where.append("status = ?")
            args.append(status)
        if doc_id:
            where.append("doc_id = ?")
            args.append(doc_id)
        if before is not None:
            where.append("created_at < ?")
            args.append(before)
        with self._tx() as conn:
            rows = conn.execute(
                f"SELECT {_RUN_COLUMNS} FROM xelto_workflow_run WHERE {' AND '.join(where)} "
                "ORDER BY created_at DESC LIMIT ?",
                (*args, max(1, min(limit, MAX_LIST)))).fetchall()
        return [_run(r) for r in rows]

    def delete(self, sub: str, run_id: str) -> bool:
        """Forget a finished run of the owner's; a live one stays."""
        with self._tx() as conn:
            return conn.execute(
                "DELETE FROM xelto_workflow_run WHERE id = ? AND sub = ? AND status NOT IN (?, ?)",
                (run_id, sub, *LIVE)).rowcount > 0

    def live_count(self, sub: str) -> int:
        with self._tx() as conn:
            return conn.execute("SELECT COUNT(*) FROM xelto_workflow_run "
                                "WHERE sub = ? AND status IN (?, ?)", (sub, *LIVE)).fetchone()[0]

    def prune(self, sub: str, doc_id: str, keep: int, *, steps: bool = False) -> list[str]:
        """Remove finished runs past the newest ``keep``; their ids, to delete their files.

        Runs of a single step (``steps``) are counted apart, so trying things out on the
        canvas never pushes a whole run's results out."""
        which = "mode = 'step'" if steps else "(mode IS NULL OR mode != 'step')"
        with self._tx() as conn:
            rows = conn.execute(
                f"SELECT id FROM xelto_workflow_run WHERE sub = ? AND doc_id = ? AND {which} "
                "AND status NOT IN (?, ?) ORDER BY created_at DESC LIMIT -1 OFFSET ?",
                (sub, doc_id, *LIVE, keep)).fetchall()
            ids = [r[0] for r in rows]
            conn.executemany("DELETE FROM xelto_workflow_run WHERE id = ?", [(i,) for i in ids])
        return ids

    def sweep_interrupted(self) -> int:
        """Runs a previous process left queued or running can never finish."""
        with self._tx() as conn:
            cur = conn.execute("UPDATE xelto_workflow_run SET status = 'failed', error = ?, "
                               "updated_at = ? WHERE status IN (?, ?)",
                               (INTERRUPTED, time.time(), *LIVE))
            return cur.rowcount

    # ── hooks

    def issue_hook(self, owner: Identity, doc_id: str) -> str:
        """A new token for ``doc_id``; any earlier one stops working."""
        token = secrets.token_urlsafe(32)
        # A webhook never acts with administrator rights, whoever created it.
        saved = {"sub": owner.sub, "username": owner.username, "name": owner.name}
        with self._tx() as conn:
            conn.execute("DELETE FROM xelto_workflow_hook WHERE sub = ? AND doc_id = ?",
                         (owner.sub, doc_id))
            conn.execute("INSERT INTO xelto_workflow_hook(token_hash, sub, doc_id, owner, "
                         "created_at) VALUES (?,?,?,?,?)",
                         (token_hash(token), owner.sub, doc_id, json.dumps(saved), time.time()))
        return token

    def revoke_hook(self, sub: str, doc_id: str) -> bool:
        with self._tx() as conn:
            return conn.execute("DELETE FROM xelto_workflow_hook WHERE sub = ? AND doc_id = ?",
                                (sub, doc_id)).rowcount > 0

    def hook_created(self, sub: str, doc_id: str) -> float | None:
        with self._tx() as conn:
            row = conn.execute("SELECT created_at FROM xelto_workflow_hook "
                               "WHERE sub = ? AND doc_id = ?", (sub, doc_id)).fetchone()
        return row[0] if row else None

    def resolve_hook(self, token: str) -> Hook | None:
        if not token or len(token) > 256:
            return None
        with self._tx() as conn:
            row = conn.execute("SELECT sub, doc_id, owner, created_at FROM xelto_workflow_hook "
                               "WHERE token_hash = ?", (token_hash(token),)).fetchone()
        if row is None:
            return None
        saved = json.loads(row[2])
        owner = Identity(sub=row[0], username=saved.get("username", ""),
                         name=saved.get("name", ""))
        return Hook(row[0], row[1], owner, row[3])
