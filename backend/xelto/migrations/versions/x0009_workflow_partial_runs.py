"""The workflow as a run executed it, and how much of it was asked for (fork G6.1).

Revision ID: x0009
Revises: x0008

``document`` is the saved workflow at the moment the run was queued: the canvas
compares it with the current one to mark results that no longer match.
``mode`` is ``all``, ``changed``, ``step`` or ``from``; ``target`` is the step the
last two name. Runs from before this revision have none of them.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "x0009"
down_revision: str | None = "x0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = ("document", "mode", "target")


def upgrade() -> None:
    for column in COLUMNS:
        op.execute(f"ALTER TABLE xelto_workflow_run ADD COLUMN {column} TEXT")


def downgrade() -> None:
    for column in reversed(COLUMNS):
        op.execute(f"ALTER TABLE xelto_workflow_run DROP COLUMN {column}")
