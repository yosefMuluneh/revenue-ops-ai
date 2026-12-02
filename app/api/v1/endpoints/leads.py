from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import WorkspaceContext, get_current_workspace
from app.core.db import get_db
from app.repositories.lead_repo import LeadRepository

router = APIRouter()


@router.get("/")
async def list_leads(
    context: WorkspaceContext = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    leads = await LeadRepository(db, context.workspace.id).get_all_leads()
    return jsonable_encoder(leads)
