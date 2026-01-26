from fastapi import FastAPI
from contextlib import asynccontextmanager
from google import genai
from app.core.config import settings
from app.api.v1.endpoints import router as v1_router


# Global client holder
ai_client = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    # STARTUP: Initialize the Gemini Client
    global ai_client
    ai_client = genai.Client(api_key=settings.GOOGLE_API_KEY)
    print("🚀 Gemini AI Engine Initialized")
    yield
    # SHUTDOWN: Clean up resources if needed
    print("🛑 AI Engine Shutting Down")


app = FastAPI(
    title="RevOps AI Engine",
    description="Autonomous Lead Research & Outreach Backend",
    version="0.1.0"
)


app.include_router(v1_router, prefix="/api/v1", tags=["Research"])

@app.get("/health")
async def health_check():
    return {"status": "online", "engine": "FastAPI 0.115+"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)