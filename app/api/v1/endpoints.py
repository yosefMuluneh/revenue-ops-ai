from fastapi import APIRouter, HTTPException
from app.schemas.lead import LeadCreate

router = APIRouter()

@router.post("/research", status_code=201)
async def create_lead_research(lead: LeadCreate):
    """
    Receives a lead, validates the business email, 
    and calculates priority.
    """

    return {
        "message": "Lead received and prioritized for research.",
        "data": lead.model_dump() # model_dump() includes the computed_field
    }