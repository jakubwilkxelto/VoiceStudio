"""Each user's MCP servers (``xelto_workflow_mcp_server``, fork G2.3)."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from xelto.workflows.mcp_client import McpServer

SERVER_ID = re.compile(r"^[a-z0-9_-]{1,40}$")
MAX_SERVERS = 20


class TooManyServers(Exception):
    pass


class McpServerStore:
    def __init__(self, db_path: Callable[[], str]):
        self._db_path = db_path

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path())
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def all(self, sub: str) -> dict[str, McpServer]:
        with self._tx() as conn:
            rows = conn.execute("SELECT id, name, url, headers FROM xelto_workflow_mcp_server "
                                "WHERE sub = ? ORDER BY name, id", (sub,)).fetchall()
        return {r[0]: McpServer(r[0], r[1], r[2], json.loads(r[3])) for r in rows}

    def get(self, sub: str, server_id: str) -> McpServer | None:
        return self.all(sub).get(server_id)

    def put(self, sub: str, server: McpServer) -> None:
        with self._tx() as conn:
            exists = conn.execute("SELECT 1 FROM xelto_workflow_mcp_server "
                                  "WHERE sub = ? AND id = ?", (sub, server.id)).fetchone()
            count = conn.execute("SELECT COUNT(*) FROM xelto_workflow_mcp_server WHERE sub = ?",
                                 (sub,)).fetchone()[0]
            if not exists and count >= MAX_SERVERS:
                raise TooManyServers
            conn.execute(
                "INSERT INTO xelto_workflow_mcp_server(sub, id, name, url, headers, updated_at) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(sub, id) DO UPDATE SET name = excluded.name, "
                "url = excluded.url, headers = excluded.headers, updated_at = excluded.updated_at",
                (sub, server.id, server.name, server.url, json.dumps(server.headers), time.time()))

    def delete(self, sub: str, server_id: str) -> bool:
        with self._tx() as conn:
            return conn.execute("DELETE FROM xelto_workflow_mcp_server WHERE sub = ? AND id = ?",
                                (sub, server_id)).rowcount > 0
