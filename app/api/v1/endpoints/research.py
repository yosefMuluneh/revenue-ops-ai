from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.db import get_db
from app.repositories.lead_repo import LeadRepository
from app.services.researcher import ResearchService
from pydantic import BaseModel

router = APIRouter()
research_service = ResearchService()

class ResearchRequest(BaseModel):
    company: str
    industry: str

@router.post("/")
async def start_research(
    request: ResearchRequest, 
    db: AsyncSession = Depends(get_db)
):
    # 1. Perform AI Research
    summary = await research_service.perform_company_research(
        request.company, 
        request.industry
    )
    
    # 2. Save to Database using Repository
    repo = LeadRepository(db)
    lead = await repo.create_or_update_lead(
        company=request.company,
        industry=request.industry,
        research=summary
    )
    
    return {
        "status": "success",
        "lead_id": lead.id,
        "research": lead.research_summary
    }