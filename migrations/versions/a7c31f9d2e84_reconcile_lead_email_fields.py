"""reconcile lead email fields

Revision ID: a7c31f9d2e84
Revises: 5945407871f0
Create Date: 2026-11-30

The original database schema was created before these two fields were
represented in Alembic history. Add them only when they are missing so this
migration works for both existing and freshly-created databases.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a7c31f9d2e84"
down_revision: Union[str, Sequence[str], None] = "5945407871f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {column["name"] for column in inspector.get_columns("leads")}

    if "email_subject" not in existing_columns:
        op.add_column("leads", sa.Column("email_subject", sa.String(length=255), nullable=True))

    if "email_body" not in existing_columns:
        op.add_column("leads", sa.Column("email_body", sa.Text(), nullable=True))


def downgrade() -> None:
    """Keep reconciled columns: this migration cannot know which pre-existed.

    Existing databases may already contain these columns and their data even
    though the earlier Alembic history did not record them. Dropping them on
    downgrade would therefore risk deleting user data. The reconciliation is
    intentionally irreversible; a future schema migration can manage removal
    explicitly if the application ever stops using these fields.
    """
    pass
