"""store source records alongside company research

Revision ID: c4e8a21f6b90
Revises: a7c31f9d2e84
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4e8a21f6b90"
down_revision: Union[str, Sequence[str], None] = "a7c31f9d2e84"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "leads",
        sa.Column("research_sources", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("leads", "research_sources")
