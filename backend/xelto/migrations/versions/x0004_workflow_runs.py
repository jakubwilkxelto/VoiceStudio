"""Workflow runs on the server and their webhook tokens (fork G2).

Revision ID: x0004
Revises: x0003

A run records what one execution of a saved workflow did: its input, each
clip's state and output, and the error that stopped it. Outputs are files in
``workflow_runs/<run id>/`` next to this database; the row names them.

A hook is a secret URL that starts a run of one workflow as its owner. Only
the token's SHA-256 is kept; ``owner`` is the identity the run acts as, saved
when the owner created the token (never with administrator rights).
"""
from collections.abc import Sequence

from alembic import op

revision: str = "x0004"
down_revision: str | None = "x0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS xelto_workflow_run (
            id TEXT PRIMARY KEY,
            sub TEXT NOT NULL,
            doc_id TEXT NOT NULL,
            hook TEXT,
            status TEXT NOT NULL,
            items TEXT NOT NULL,
            error TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS xelto_workflow_run_by_doc "
               "ON xelto_workflow_run(sub, doc_id, created_at)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS xelto_workflow_hook (
            token_hash TEXT PRIMARY KEY,
            sub TEXT NOT NULL,
            doc_id TEXT NOT NULL,
            owner TEXT NOT NULL,
            created_at REAL NOT NULL,
            UNIQUE (sub, doc_id)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS xelto_workflow_hook")
    op.execute("DROP INDEX IF EXISTS xelto_workflow_run_by_doc")
    op.execute("DROP TABLE IF EXISTS xelto_workflow_run")
