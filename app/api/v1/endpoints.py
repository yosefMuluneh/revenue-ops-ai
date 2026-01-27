from fastapi import APIRouter, BackgroundTasks
from app.schemas.lead import LeadCreate
from app.services.researcher import ResearchService

router = APIRouter()
research_service = ResearchService()

@router.post("/research", status_code=201)
async def create_lead_research(lead: LeadCreate, background_tasks: BackgroundTasks):
    """
    Receives a lead and triggers the AI research.
    """
    # For now, we run it synchronously to see the result immediately. 
    # In Week 2, we will move this to BackgroundTasks or Celery.
    research_summary = await research_service.perform_company_research(
        company_name=lead.company, 
        industry=lead.industry
    )

    return {
        "message": "Research completed successfully",
        "lead_priority": lead.priority,
        "research_data": research_summary
    }