"""What started a workflow run and the workflow's name at the time (fork G5.3).

Revision ID: x0008
Revises: x0007

``trigger`` is ``editor`` (the signed-in page), ``api`` (a bearer token) or
``webhook``; runs from before this revision have none. ``workflow_name`` keeps
the name the run history shows after the workflow is renamed or deleted.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "x0008"
down_revision: str | None = "x0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE xelto_workflow_run ADD COLUMN trigger TEXT")
    op.execute("ALTER TABLE xelto_workflow_run ADD COLUMN workflow_name TEXT")
    op.execute("CREATE INDEX IF NOT EXISTS xelto_workflow_run_by_owner "
               "ON xelto_workflow_run(sub, created_at)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS xelto_workflow_run_by_owner")
    op.execute("ALTER TABLE xelto_workflow_run DROP COLUMN workflow_name")
    op.execute("ALTER TABLE xelto_workflow_run DROP COLUMN trigger")
