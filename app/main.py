from fastapi import FastAPI
from app.api.v1.endpoints import router as v1_router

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