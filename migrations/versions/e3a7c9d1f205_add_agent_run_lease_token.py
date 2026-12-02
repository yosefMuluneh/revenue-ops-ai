"""add agent run lease fencing token

Revision ID: e3a7c9d1f205
Revises: d2f6a1b9c840
Create Date: 2026-12-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e3a7c9d1f205"
down_revision: Union[str, Sequence[str], None] = "d2f6a1b9c840"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "agent_runs",
        sa.Column("lease_token", sa.String(length=36), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_runs", "lease_token")
