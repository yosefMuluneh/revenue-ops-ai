"""add workspace tenancy, ownership and PostgreSQL RLS

Revision ID: f71b2c9d4e60
Revises: e3a7c9d1f205
Create Date: 2026-12-02
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f71b2c9d4e60"
down_revision: Union[str, Sequence[str], None] = "e3a7c9d1f205"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_WORKSPACE_ID = "00000000-0000-4000-8000-000000000001"


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(255), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=True),
        sa.Column("image_url", sa.String(2048), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"])

    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_legacy", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "workspace_memberships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(255), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(24), nullable=False, server_default="owner"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_member"),
    )
    op.create_index("ix_workspace_memberships_workspace_id", "workspace_memberships", ["workspace_id"])
    op.create_index("ix_workspace_memberships_user_id", "workspace_memberships", ["user_id"])

    op.execute(
        sa.text(
            "INSERT INTO workspaces (id, name, is_legacy, created_at) "
            "VALUES (:id, 'Legacy workspace', TRUE, NOW())"
        ).bindparams(id=LEGACY_WORKSPACE_ID)
    )

    op.add_column("leads", sa.Column("workspace_id", sa.String(36), nullable=True))
    op.add_column("agent_runs", sa.Column("workspace_id", sa.String(36), nullable=True))
    op.execute(sa.text("UPDATE leads SET workspace_id = :id").bindparams(id=LEGACY_WORKSPACE_ID))
    op.execute(sa.text("UPDATE agent_runs SET workspace_id = :id").bindparams(id=LEGACY_WORKSPACE_ID))
    op.alter_column("leads", "workspace_id", nullable=False)
    op.alter_column("agent_runs", "workspace_id", nullable=False)
    op.create_foreign_key("fk_leads_workspace_id", "leads", "workspaces", ["workspace_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_agent_runs_workspace_id", "agent_runs", "workspaces", ["workspace_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_leads_workspace_id", "leads", ["workspace_id"])
    op.create_index("ix_agent_runs_workspace_id", "agent_runs", ["workspace_id"])
    op.drop_constraint("agent_runs_idempotency_key_key", "agent_runs", type_="unique")
    op.create_unique_constraint(
        "uq_agent_run_workspace_idempotency", "agent_runs", ["workspace_id", "idempotency_key"]
    )

    for table in ("leads", "agent_runs"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_workspace_isolation ON {table}
            USING (
                workspace_id = NULLIF(current_setting('app.workspace_id', true), '')
                OR current_setting('app.worker_mode', true) = 'true'
            )
            WITH CHECK (
                workspace_id = NULLIF(current_setting('app.workspace_id', true), '')
                OR current_setting('app.worker_mode', true) = 'true'
            )
            """
        )


def downgrade() -> None:
    for table in ("leads", "agent_runs"):
        op.execute(f"DROP POLICY IF EXISTS {table}_workspace_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.drop_constraint("uq_agent_run_workspace_idempotency", "agent_runs", type_="unique")
    op.create_unique_constraint("agent_runs_idempotency_key_key", "agent_runs", ["idempotency_key"])
    op.drop_index("ix_agent_runs_workspace_id", table_name="agent_runs")
    op.drop_index("ix_leads_workspace_id", table_name="leads")
    op.drop_constraint("fk_agent_runs_workspace_id", "agent_runs", type_="foreignkey")
    op.drop_constraint("fk_leads_workspace_id", "leads", type_="foreignkey")
    op.drop_column("agent_runs", "workspace_id")
    op.drop_column("leads", "workspace_id")
    op.drop_index("ix_workspace_memberships_user_id", table_name="workspace_memberships")
    op.drop_index("ix_workspace_memberships_workspace_id", table_name="workspace_memberships")
    op.drop_table("workspace_memberships")
    op.drop_table("workspaces")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
