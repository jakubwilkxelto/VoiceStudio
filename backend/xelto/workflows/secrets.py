"""Each user's secrets for workflow tool steps (``xelto_workflow_secret``, fork G2.2).

Values are encrypted with a key derived from the deployment secret and are
decrypted only inside a run, in memory. The API lists names; a value goes in
and never comes back out.
"""
from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from xelto.crypto import InvalidToken, fernet

NAME = re.compile(r"^[A-Z0-9_]{1,64}$")
MAX_VALUE = 4096
MAX_SECRETS = 50


class TooManySecrets(Exception):
    pass


class SecretStore:
    def __init__(self, db_path: Callable[[], str], deployment_secret: str):
        self._db_path = db_path
        self._fernet = fernet(deployment_secret, "workflow-secret")

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path())
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def names(self, sub: str) -> list[dict]:
        with self._tx() as conn:
            rows = conn.execute("SELECT name, updated_at FROM xelto_workflow_secret "
                                "WHERE sub = ? ORDER BY name", (sub,)).fetchall()
        return [{"name": r[0], "updated_at": r[1]} for r in rows]

    def put(self, sub: str, name: str, value: str) -> None:
        token = self._fernet.encrypt(value.encode("utf-8")).decode("ascii")
        with self._tx() as conn:
            exists = conn.execute("SELECT 1 FROM xelto_workflow_secret WHERE sub = ? AND name = ?",
                                  (sub, name)).fetchone()
            count = conn.execute("SELECT COUNT(*) FROM xelto_workflow_secret WHERE sub = ?",
                                 (sub,)).fetchone()[0]
            if not exists and count >= MAX_SECRETS:
                raise TooManySecrets
            conn.execute("INSERT INTO xelto_workflow_secret(sub, name, value, updated_at) "
                         "VALUES (?,?,?,?) ON CONFLICT(sub, name) DO UPDATE SET "
                         "value = excluded.value, updated_at = excluded.updated_at",
                         (sub, name, token, time.time()))

    def delete(self, sub: str, name: str) -> bool:
        with self._tx() as conn:
            return conn.execute("DELETE FROM xelto_workflow_secret WHERE sub = ? AND name = ?",
                                (sub, name)).rowcount > 0

    def values(self, sub: str) -> dict[str, str]:
        """Every secret of ``sub`` in clear, for one run; unreadable ones are skipped."""
        with self._tx() as conn:
            rows = conn.execute("SELECT name, value FROM xelto_workflow_secret WHERE sub = ?",
                                (sub,)).fetchall()
        out = {}
        for name, token in rows:
            try:
                out[name] = self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
            except InvalidToken:
                continue  # the deployment secret changed: the user sets it again
        return out
