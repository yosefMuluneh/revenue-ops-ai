from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.lead import Lead

class LeadRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_lead(self, company: str, industry: str, research: str) -> Lead:
        new_lead = Lead(
            company=company,
            industry=industry,
            research_summary=research
        )
        self.session.add(new_lead)
        await self.session.commit()
        await self.session.refresh(new_lead)
        return new_lead

    async def get_all_leads(self):
        result = await self.session.execute(select(Lead).order_by(Lead.created_at.desc()))
        return result.scalars().all()