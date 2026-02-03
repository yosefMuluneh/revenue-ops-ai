import logging
import httpx
from openai import AsyncOpenAI
from app.core.config import settings

logger = logging.getLogger(__name__)

class ResearchService:
    def __init__(self):
        self.client = AsyncOpenAI(
            base_url="https://api.groq.com/openai/v1",
            api_key=settings.GROQ_API_KEY
        )
        self.serper_url = "https://google.serper.dev/search"

    async def _search_google(self, query: str) -> str:
        """Helper to fetch live Google data via Serper."""
        headers = {
            'X-API-KEY': settings.SERPER_API_KEY,
            'Content-Type': 'application/json'
        }
        payload = {"q": query, "num": 5}

        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(self.serper_url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                
                # Extract snippets from organic results
                snippets = [
                    f"{result.get('title')}: {result.get('snippet')}" 
                    for result in data.get('organic', [])
                ]
                return "\n".join(snippets) if snippets else "No results found."
                
            except Exception as e:
                logger.error(f"Serper Search Error: {e}")
                return "Web search failed. Proceed with internal knowledge."

    async def perform_company_research(self, company_name: str, industry: str):
        # 1. Real Google Search
        search_query = f"{company_name} {industry} latest news and business challenges 2026"
        search_results = await self._search_google(search_query)

        # 2. AI Analysis using Groq/Llama-3
        prompt = f"""
        Analyze the company '{company_name}' in the '{industry}' industry.
        
        Using this live Google data:
        {search_results}
        
        Task:
        1. Identify 2-3 specific business challenges they are currently facing.
        2. Summarize their value proposition.
        3. Write a concise research summary for a sales dashboard.
        """
        
        try:
            response = await self.client.chat.completions.create(
                model=settings.MODEL_NAME,
                messages=[{"role": "user", "content": prompt}]
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Research Error: {e}")
            return "Error generating research summary."