from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import WorkspaceContext, get_current_workspace
from app.core.db import get_db
from app.repositories.lead_repo import LeadRepository
from app.services.outreach import OutreachService

router = APIRouter()


@router.post("/{lead_id}/generate-email")
async def generate_lead_email(
    lead_id: int,
    context: WorkspaceContext = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    repo = LeadRepository(db, context.workspace.id)
    service = OutreachService(repo=repo)
    result = await service.generate_and_save_email(lead_id=lead_id)

    if isinstance(result, dict) and result.get("error"):
        if result["error"] == "Lead not found":
            raise HTTPException(status_code=404, detail="Lead not found")
        raise HTTPException(status_code=502, detail="Unable to generate outreach email")
    return {"lead_id": lead_id, "draft": result}
