import json
import logging
from openai import AsyncOpenAI
from app.core.config import settings
from app.repositories.lead_repo import LeadRepository

logger = logging.getLogger(__name__)

class OutreachService:
    def __init__(self, repo: LeadRepository):
        self.repo = repo
        self.client = AsyncOpenAI(
            base_url="https://api.groq.com/openai/v1",
            api_key=settings.GROQ_API_KEY
        )

    async def generate_and_save_email(self, lead_id: int) -> dict:
        lead = await self.repo.get_lead_by_id(lead_id)
        if not lead:
            return {"error": "Lead not found"}

        # 🚀 Improved Prompt: Leverages the Deep Research headers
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
                temperature=0.6 # Slightly lower for more consistent professional tone
            )

            # 1. Parse JSON safely
            raw_content = response.choices[0].message.content
            data = json.loads(raw_content)
            
            subject = data.get("subject", f"Strategy for {lead.company}")
            body = data.get("body", "")

            # 2. Save structured data
            await self.repo.update_lead_email(lead_id, subject, body)
            
            return {"subject": subject, "body": body}

        except json.JSONDecodeError as e:
            logger.error(f"JSON Parsing Error for Lead {lead_id}: {e}")
            return {"error": "Failed to parse AI response."}
        except Exception as e:
            logger.error(f"Email Generation Error for Lead {lead_id}: {e}")
            return {"error": str(e)}