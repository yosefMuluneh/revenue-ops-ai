from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from app.core.config import settings

# 1. Setup Async Engine
# Note: DATABASE_URL must start with 'postgresql+asyncpg://'
engine = create_async_engine(settings.DATABASE_URL, echo=True)

# 2. Session factory for creating DB connections
SessionLocal = async_sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

# 3. Base class for our models
class Base(DeclarativeBase):
    pass

# Dependency to get DB session in FastAPI routes
async def get_db():
    async with SessionLocal() as session:
        yield session