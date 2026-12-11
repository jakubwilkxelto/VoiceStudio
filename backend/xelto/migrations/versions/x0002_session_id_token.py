"""Keep the Keycloak id_token with the browser session.

Revision ID: x0002
Revises: x0001

Sign-out sends it to Keycloak as ``id_token_hint``; without the hint Keycloak
asks the user to confirm a sign-out they already chose. Stored Fernet-encrypted
like the refresh token. Sessions created before this revision have none and
sign out with the confirmation page, as before.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "x0002"
down_revision: str | None = "x0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE xelto_sessions ADD COLUMN id_token_enc BLOB")


def downgrade() -> None:
    with op.batch_alter_table("xelto_sessions") as batch:
        batch.drop_column("id_token_enc")
