from fastapi import FastAPI
from contextlib import asynccontextmanager
from app.core.config import settings
from app.api.v1.endpoints import router as v1_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    # This runs when the server starts
    print(f"🚀 RevOps AI Engine Online | Model: {settings.MODEL_NAME}")
    yield
    # This runs when the server stops
    print("🛑 AI Engine Shutting Down")

app = FastAPI(
    title="RevOps AI Engine",
    description="Autonomous Lead Research & Outreach Backend",
    version="0.1.0",
    lifespan=lifespan
)

# Root health check
@app.get("/health")
async def health_check():
    return {"status": "online", "database": "connected"}

# Include all our API routes
app.include_router(v1_router, prefix="/api/v1")