from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.repositories.lead_repo import LeadRepository
from app.services.researcher import (
    ResearchGenerationError,
    ResearchService,
    ResearchUnavailableError,
)
from pydantic import BaseModel, Field

router = APIRouter()
research_service = ResearchService()


class ResearchRequest(BaseModel):
    company: str = Field(min_length=1, max_length=255)
    industry: str = Field(min_length=1, max_length=100)


@router.post("/")
async def start_research(
    request: ResearchRequest,
    db: AsyncSession = Depends(get_db),
):
    try:
        result = await research_service.perform_company_research(
            request.company.strip(),
            request.industry.strip(),
        )
    except ResearchUnavailableError as exc:
        raise HTTPException(
            status_code=502,
            detail="Company research could not retrieve web evidence.",
        ) from exc
    except ResearchGenerationError as exc:
        raise HTTPException(
            status_code=502,
            detail="Company research evidence was retrieved, but synthesis failed.",
        ) from exc

    repo = LeadRepository(db)
    lead = await repo.create_or_update_lead(
        company=request.company.strip(),
        industry=request.industry.strip(),
        research=result.summary,
        research_sources=[
            source.model_dump(mode="json")
            for source in result.sources
        ],
    )

    return {
        "status": "success",
        "lead_id": lead.id,
        "research": lead.research_summary,
        "sources": result.sources,
        "search_queries": result.query_results,
    }
