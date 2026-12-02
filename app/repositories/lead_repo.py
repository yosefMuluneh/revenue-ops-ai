from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead import Lead


class LeadRepository:
    def __init__(self, session: AsyncSession, workspace_id: str):
        self.session = session
        self.workspace_id = workspace_id

    async def create_or_update_lead(
        self,
        company: str,
        industry: str,
        research: str,
        research_sources: list[dict] | None = None,
    ) -> Lead:
        result = await self.session.execute(
            select(Lead).where(
                Lead.workspace_id == self.workspace_id,
                Lead.company.ilike(company),
            )
        )
        existing_lead = result.scalar_one_or_none()

        if existing_lead:
            existing_lead.research_summary = research
            existing_lead.research_sources = research_sources or []
            existing_lead.industry = industry
            existing_lead.email_draft = None
            await self.session.commit()
            return existing_lead

        new_lead = Lead(
            workspace_id=self.workspace_id,
            company=company,
            industry=industry,
            research_summary=research,
            research_sources=research_sources or [],
        )
        self.session.add(new_lead)
        await self.session.commit()
        return new_lead

    async def get_lead_by_id(self, lead_id: int) -> Lead | None:
        result = await self.session.execute(
            select(Lead).where(
                Lead.id == lead_id,
                Lead.workspace_id == self.workspace_id,
            )
        )
        return result.scalar_one_or_none()

    async def update_lead_email(self, lead_id: int, subject: str, body: str) -> None:
        await self.session.execute(
            update(Lead)
            .where(
                Lead.id == lead_id,
                Lead.workspace_id == self.workspace_id,
            )
            .values(
                email_subject=subject,
                email_body=body,
                email_draft=f"Subject: {subject}\n\n{body}",
            )
        )
        await self.session.commit()

    async def get_all_leads(self):
        result = await self.session.execute(
            select(Lead).where(Lead.workspace_id == self.workspace_id)
        )
        return result.scalars().all()
