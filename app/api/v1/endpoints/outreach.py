# app/api/v1/endpoints/outreach.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.db import get_db
from app.repositories.lead_repo import LeadRepository
from app.services.outreach import OutreachService

router = APIRouter()

@router.post("/{lead_id}/generate-email")
async def generate_lead_email(lead_id: int, db: AsyncSession = Depends(get_db)):
    # 1. Initialize Repository
    repo = LeadRepository(db)
    
    # 2. Initialize Service with the Repository injected
    # This allows the service to save the draft later
    service = OutreachService(repo=repo)
    
    # 3. Call the updated service method using lead_id
    email_draft = await service.generate_and_save_email(lead_id=lead_id)
    
    if email_draft == "Lead not found.":
        raise HTTPException(status_code=404, detail="Lead not found")
        
    return {
        "lead_id": lead_id,
        "draft": email_draft
    }