from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.db import get_db
from app.repositories.lead_repo import LeadRepository
from fastapi.encoders import jsonable_encoder

router = APIRouter()

@router.get("/")
async def list_leads(db: AsyncSession = Depends(get_db)):
    repo = LeadRepository(db)
    leads = await repo.get_all_leads()
    return jsonable_encoder(leads)