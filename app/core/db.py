from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session

from app.core.config import settings


engine = create_async_engine(settings.DATABASE_URL, echo=settings.DB_ECHO)

SessionLocal = async_sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


def create_worker_session_factory() -> tuple[
    AsyncEngine, async_sessionmaker[AsyncSession]
]:
    """Create the worker's separate database connection.

    The worker role is provisioned independently and has BYPASSRLS only so it
    can claim jobs across workspaces. Its SQL privileges are restricted to
    SELECT/UPDATE on agent_runs. It must never share the API credentials.
    """
    worker_url = settings.WORKER_DATABASE_URL
    if not worker_url:
        raise RuntimeError(
            "WORKER_DATABASE_URL is required to start the agent worker."
        )
    if worker_url == settings.DATABASE_URL:
        raise RuntimeError(
            "Worker and API database URLs must use separate database roles."
        )

    worker_engine = create_async_engine(worker_url, echo=settings.DB_ECHO)
    worker_sessions = async_sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=worker_engine,
        expire_on_commit=False,
    )
    return worker_engine, worker_sessions


class Base(DeclarativeBase):
    pass


@event.listens_for(Session, "after_begin")
def apply_database_security_context(session, transaction, connection):
    """Apply only the authenticated workspace to each API transaction."""
    workspace_id = session.info.get("workspace_id")
    if workspace_id:
        connection.execute(
            text("SELECT set_config('app.workspace_id', :workspace_id, true)"),
            {"workspace_id": workspace_id},
        )


async def get_db():
    async with SessionLocal() as session:
        yield session
