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
        # 1. Define targeted Deep Research queries
        queries = {
            "financials": f"{company_name} financial news funding revenue growth 2025 2026",
            "strategy": f"{company_name} {industry} new products mergers acquisitions expansion",
            "leadership": f"{company_name} leadership team recent news LinkedIn announcements"
        }

        # 2. Execute searches in parallel for speed
        import asyncio
        search_tasks = [self._search_google(q) for q in queries.values()]
        results = await asyncio.gather(*search_tasks)
        
        # Mapping results back to their categories
        fin_data, strat_data, lead_data = results

        # 3. AI Analysis with "Personalization Hooks" Prompt
        prompt = f"""
        You are a Deep Research Agent. Analyze '{company_name}' ({industry}) using these sources:
        
        FINANCIAL NEWS: {fin_data}
        STRATEGY/MERGERS: {strat_data}
        LEADERSHIP/PEOPLE: {lead_data}
        
        TASK: Create a structured dossier for a Sales Rep. Use the following headers:
        
        ### 💰 Financial & News Triggers
        (Identify funding, growth metrics, or big news)
        
        ### 🚀 Strategic Shifts
        (Identify new products, pivots, or acquisitions)
        
        ### 👤 Personalization Hooks
        (Identify leadership changes or specific topics for a cold email)
        
        ### 📊 Concise Summary
        (One paragraph for the dashboard)
        """
        
        try:
            response = await self.client.chat.completions.create(
                model=settings.MODEL_NAME,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2  # Lower temperature for more factual analysis
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Research Error: {e}")
            return "Error generating deep research summary."