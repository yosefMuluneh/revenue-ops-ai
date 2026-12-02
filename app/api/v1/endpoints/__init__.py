from fastapi import APIRouter
from .research import router as research_router
from .leads import router as leads_router
from .outreach import router as outreach_router
from .agent_runs import router as agent_runs_router\nfrom .auth import router as auth_router

# This is the "Parent" router for all v1 endpoints
router = APIRouter()\nrouter.include_router(auth_router, prefix="/auth", tags=["Authentication"])

# Register the sub-routers
# This makes endpoints available at /api/v1/research and /api/v1/leads
router.include_router(research_router, prefix="/research", tags=["Research"])
router.include_router(leads_router, prefix="/leads", tags=["Leads"])
router.include_router(outreach_router, prefix="/outreach", tags=["Outreach"])
router.include_router(agent_runs_router, prefix="/agent-runs", tags=["Agent Runs"])
