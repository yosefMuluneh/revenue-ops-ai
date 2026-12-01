import json
import logging

from langsmith import traceable
from langsmith.wrappers import wrap_openai
from openai import AsyncOpenAI

from app.core.config import settings
from app.core.langsmith import langsmith_trace_context
from app.repositories.lead_repo import LeadRepository

logger = logging.getLogger(__name__)


class OutreachService:
    def __init__(self, repo: LeadRepository):
        self.repo = repo
        self.client = wrap_openai(
            AsyncOpenAI(
                base_url="https://api.groq.com/openai/v1",
                api_key=settings.GROQ_API_KEY,
            )
        )

    async def generate_and_save_email(self, lead_id: int) -> dict:
        # The context supplies the same privacy-configured client to both the
        # outer workflow trace and the nested wrapped OpenAI call.
        with langsmith_trace_context():
            return await self._generate_and_save_email_traced(lead_id)

    @traceable(name="Generate Personalized Email", run_type="chain")
    async def _generate_and_save_email_traced(self, lead_id: int) -> dict:
        lead = await self.repo.get_lead_by_id(lead_id)
        if not lead:
            return {"error": "Lead not found"}

        prompt = f"""
        You are an expert Sales Development Representative.
        Write a hyper-personalized 3-paragraph outreach email to {lead.company} ({lead.industry}).

        RESEARCH DOSSIER:
        {lead.research_summary}

        INSTRUCTIONS:
        1. REFERENCE A HOOK: Start by mentioning a specific detail from the 'Financial & News Triggers' or 'Personalization Hooks' sections.
        2. CONNECT VALUE: Briefly explain how we help companies navigating 'Strategic Shifts' like theirs.
        3. CTA: End with a low-friction question (e.g., "Open to a brief exchange on how we support {lead.company}'s growth?").

        OUTPUT FORMAT:
        You MUST return a JSON object with exactly these two keys:
        "subject": A short, intriguing subject line (avoid "Quick Question").
        "body": The email body. Use double newlines (\\n\\n) between paragraphs.

        CONSTRAINTS:
        - Paragraphs only. No bullet points.
        - No 'Dear [Name]' if name is unknown, use 'Hi there' or 'Hi [Company] Team'.
        - Absolute professional polish. No AI-style preamble.
        """

        try:
            response = await self.client.chat.completions.create(
                model=settings.MODEL_NAME,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                temperature=0.6,
            )
            raw_content = response.choices[0].message.content
            data = json.loads(raw_content)

            subject = data.get("subject") or f"Strategy for {lead.company}"
            body = data.get("body") or ""

            await self.repo.update_lead_email(lead_id, subject, body)
            return {"subject": subject, "body": body}

        except json.JSONDecodeError:
            logger.warning("AI returned invalid JSON for lead_id=%s", lead_id)
            return {"error": "Failed to parse AI response."}
        except Exception:
            # Keep provider/database details in server logs, not API responses.
            logger.exception("Email generation failed for lead_id=%s", lead_id)
            return {"error": "Unable to generate outreach email."}
