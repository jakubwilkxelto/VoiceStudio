"""Each user's MCP servers for workflow tool steps and agents (fork G2.3).

Revision ID: x0006
Revises: x0005

A server is a name, an http(s) URL (streamable HTTP transport) and headers.
Header values may name the user's secrets as ``{{secret.NAME}}``; they are
filled in only when a run connects, so no secret is copied here.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "x0006"
down_revision: str | None = "x0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS xelto_workflow_mcp_server (
            sub TEXT NOT NULL,
            id TEXT NOT NULL,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            headers TEXT NOT NULL,
            updated_at REAL NOT NULL,
            PRIMARY KEY (sub, id)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS xelto_workflow_mcp_server")
