"""Workflow secrets and result callbacks (fork G2.2).

Revision ID: x0005
Revises: x0004

``xelto_workflow_secret`` holds each user's values for ``{{secret.NAME}}`` in
HTTP tool steps, encrypted with a key derived from the deployment secret.
A run may name a ``callback_url`` that receives its result once it ends;
``callback`` records whether that delivery succeeded (``sent`` / ``failed``).
"""
from collections.abc import Sequence

from alembic import op

revision: str = "x0005"
down_revision: str | None = "x0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS xelto_workflow_secret (
            sub TEXT NOT NULL,
            name TEXT NOT NULL,
            value TEXT NOT NULL,
            updated_at REAL NOT NULL,
            PRIMARY KEY (sub, name)
        )
    """)
    op.execute("ALTER TABLE xelto_workflow_run ADD COLUMN callback_url TEXT")
    op.execute("ALTER TABLE xelto_workflow_run ADD COLUMN callback TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE xelto_workflow_run DROP COLUMN callback")
    op.execute("ALTER TABLE xelto_workflow_run DROP COLUMN callback_url")
    op.execute("DROP TABLE IF EXISTS xelto_workflow_secret")
