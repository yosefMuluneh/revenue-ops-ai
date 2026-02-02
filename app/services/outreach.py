# app/services/outreach.py
import json
from openai import AsyncOpenAI
from app.core.config import settings
from app.repositories.lead_repo import LeadRepository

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

        prompt = f"""
        Write a 3-sentence cold email to {lead.company} based on this research: {lead.research_summary}.
        
        You MUST return a JSON object with exactly these two keys:
        "subject": A short, punchy subject line.
        "body": The email body with line breaks (\n).
        
        Rules:
        - No 'Here is your email' or 'Sure!'.
        - Professional tone.
        """

        response = await self.client.chat.completions.create(
            model=settings.MODEL_NAME,
            messages=[{"role": "user", "content": prompt}],
            # This forces the AI to output valid JSON
            response_format={"type": "json_object"}, 
            temperature=0.7
        )

        # 1. Parse the JSON string into a Python dict
        raw_content = response.choices[0].message.content
        data = json.loads(raw_content)
        
        subject = data.get("subject", "Quick Question")
        body = data.get("body", "")

        # 2. Save structured data using the new repo method
        await self.repo.update_lead_email(lead_id, subject, body)

        return data