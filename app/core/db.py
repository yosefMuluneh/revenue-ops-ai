from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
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


class Base(DeclarativeBase):
    pass


@event.listens_for(Session, "after_begin")
def apply_database_security_context(session, transaction, connection):
    """Reapply transaction-local RLS context after every commit/rollback."""
    if session.info.get("worker_mode"):
        connection.execute(text("SELECT set_config('app.worker_mode', 'true', true)"))
    elif session.info.get("workspace_id"):
        connection.execute(
            text("SELECT set_config('app.workspace_id', :workspace_id, true)"),
            {"workspace_id": session.info["workspace_id"]},
        )


async def get_db():
    async with SessionLocal() as session:
        yield session
