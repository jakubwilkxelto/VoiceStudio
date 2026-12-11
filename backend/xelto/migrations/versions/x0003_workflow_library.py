"""Each user's workflow library, kept on the server.

Revision ID: x0003
Revises: x0002

Upstream keeps workflow definitions in the browser's localStorage, so they
existed in one browser only and were wiped when another user signed in there.
One JSON document per user (the editor already saves the library as one
object); ``revision`` lets a stale tab be refused instead of overwriting. Keyed
by the Keycloak ``sub`` without a foreign key: bearer-token users never get a
``xelto_users`` row, and users are disabled, never deleted.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "x0003"
down_revision: str | None = "x0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS xelto_workflow_library (
            sub TEXT PRIMARY KEY,
            data TEXT NOT NULL,
            revision INTEGER NOT NULL,
            updated_at REAL NOT NULL
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS xelto_workflow_library")
