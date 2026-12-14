"""Workflow media steps: each user's background beds and exported files (fork G4).

Revision ID: x0007
Revises: x0006

``xelto_workflow_asset`` lists the audio a user uploaded for the Mix step;
``xelto_workflow_export`` maps an Exports row (upstream's ``export_history``,
whose id is the same) to the copy the Export step kept. The files themselves
sit beside the fork's database (``workflow_assets/``, ``workflow_exports/``).
"""
from collections.abc import Sequence

from alembic import op

revision: str = "x0007"
down_revision: str | None = "x0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS xelto_workflow_asset (
            sub TEXT NOT NULL,
            id TEXT NOT NULL,
            name TEXT NOT NULL,
            size INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (sub, id)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS xelto_workflow_export (
            sub TEXT NOT NULL,
            id TEXT NOT NULL,
            filename TEXT NOT NULL,
            size INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (sub, id)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS xelto_workflow_export")
    op.execute("DROP TABLE IF EXISTS xelto_workflow_asset")
