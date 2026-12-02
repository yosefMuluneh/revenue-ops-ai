from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.core.db import Base
from app.models.lead import Lead  # noqa: F401 - register model metadata
from app.models.agent_run import AgentRun  # noqa: F401 - register model metadata
from app.models.user import User  # noqa: F401 - register model metadata
from app.models.workspace import Workspace, WorkspaceMembership  # noqa: F401 - register model metadata


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Alembic must use the dedicated schema-administration connection, never the
# restricted API or worker database role.
if not settings.MIGRATION_DATABASE_URL:
    raise RuntimeError(
        "MIGRATION_DATABASE_URL must be configured before running Alembic."
    )
migration_url = settings.MIGRATION_DATABASE_URL.replace(
    "postgresql+asyncpg://",
    "postgresql+psycopg2://",
)
config.set_main_option("sqlalchemy.url", migration_url.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations without creating a database connection."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations using a synchronous SQLAlchemy connection."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
