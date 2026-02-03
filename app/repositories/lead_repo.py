from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.lead import Lead

class LeadRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_or_update_lead(self, company: str, industry: str, research: str) -> Lead:
        # 1. Check if the lead already exists
        result = await self.session.execute(
            select(Lead).where(Lead.company.ilike(company)) # ilike handles "Tesla" vs "tesla"
        )
        existing_lead = result.scalar_one_or_none()

        if existing_lead:
            # 2. Update existing research
            existing_lead.research_summary = research
            existing_lead.industry = industry
            # Reset the draft since research changed
            existing_lead.email_draft = None 
            await self.session.commit()
            return existing_lead
        else:
            # 3. Create a brand new lead
            new_lead = Lead(
                company=company,
                industry=industry,
                research_summary=research
            )
            self.session.add(new_lead)
            await self.session.commit()
            return new_lead

    async def get_lead_by_id(self, lead_id: int) -> Lead | None:
        # Modern 2.0 select style
        result = await self.session.execute(
            select(Lead).where(Lead.id == lead_id)
        )
        return result.scalar_one_or_none()

    async def update_lead_email(self, lead_id: int, subject: str, body: str) -> None:
        """Updates both subject and body in a single transaction."""
        await self.session.execute(
            update(Lead)
            .where(Lead.id == lead_id)
            .values(
                email_subject=subject,
                email_body=body,
                email_draft=f"Subject: {subject}\n\n{body}" # Syncing the old field just in case
            )
        )
        await self.session.commit()

    async def get_all_leads(self):
        result = await self.session.execute(select(Lead))
        return result.scalars().all()