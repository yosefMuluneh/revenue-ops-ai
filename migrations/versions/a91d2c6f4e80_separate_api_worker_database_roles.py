"""Separate API and worker database privileges; remove session bypass flag.

Revision ID: a91d2c6f4e80
Revises: f71b2c9d4e60
Create Date: 2026-12-02
"""
from typing import Sequence, Union

from alembic import op


revision: str = "a91d2c6f4e80"
down_revision: Union[str, Sequence[str], None] = "f71b2c9d4e60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Roles are provisioned out-of-band so passwords never enter migrations.
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revops_app') THEN
                RAISE EXCEPTION 'Database role revops_app must be created before this migration';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revops_worker') THEN
                RAISE EXCEPTION 'Database role revops_worker must be created before this migration';
            END IF;
            IF (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = 'revops_app') THEN
                RAISE EXCEPTION 'revops_app must be NOSUPERUSER and NOBYPASSRLS';
            END IF;
            IF (SELECT rolsuper OR NOT rolbypassrls FROM pg_roles WHERE rolname = 'revops_worker') THEN
                RAISE EXCEPTION 'revops_worker must be NOSUPERUSER and BYPASSRLS';
            END IF;
        END;
        $$;
        """
    )

    # Grant CONNECT on whichever database Alembic is currently migrating.
    # Avoid format-string placeholders here: psycopg2 treats percent signs
    # specially when SQL is passed through SQLAlchemy.
    op.execute(
        """
        DO $$
        BEGIN
            EXECUTE 'GRANT CONNECT ON DATABASE '
                || quote_ident(current_database())
                || ' TO revops_app, revops_worker';
        END;
        $$;
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO revops_app, revops_worker")
    op.execute(
        """
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON TABLE leads, agent_runs, users, workspaces, workspace_memberships
            TO revops_app
        """
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO revops_app")
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE "user" IN SCHEMA public
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO revops_app
        """
    )
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE "user" IN SCHEMA public
            GRANT USAGE, SELECT ON SEQUENCES TO revops_app
        """
    )
    # The worker can claim and update queue rows, but cannot read leads,
    # user profiles, workspaces, or memberships.
    op.execute("GRANT SELECT, UPDATE ON TABLE agent_runs TO revops_worker")

    # RLS is now enforced for API connections only through their workspace
    # context. The worker bypasses RLS by virtue of its separate DB role.
    for table in ("leads", "agent_runs"):
        op.execute(f"DROP POLICY IF EXISTS {table}_workspace_isolation ON {table}")
        op.execute(
            f"""
            CREATE POLICY {table}_workspace_isolation ON {table}
            USING (
                workspace_id = NULLIF(current_setting('app.workspace_id', true), '')
            )
            WITH CHECK (
                workspace_id = NULLIF(current_setting('app.workspace_id', true), '')
            )
            """
        )


def downgrade() -> None:
    # Restore the previous policy semantics only when intentionally reverting
    # the application code and its separate database roles.
    for table in ("leads", "agent_runs"):
        op.execute(f"DROP POLICY IF EXISTS {table}_workspace_isolation ON {table}")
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
    op.execute("REVOKE SELECT, UPDATE ON TABLE agent_runs FROM revops_worker")
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLE leads, agent_runs, users, workspaces, workspace_memberships FROM revops_app"
    )
    op.execute("REVOKE USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public FROM revops_app")
