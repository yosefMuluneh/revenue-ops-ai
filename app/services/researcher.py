import asyncio
import logging
import openai  # Correct library for Groq/OpenRouter
from openai import AsyncOpenAI  # Use Async for FastAPI
from tavily import TavilyClient
from app.core.config import settings

logger = logging.getLogger(__name__)

class ResearchService:
    def __init__(self):
        # We use AsyncOpenAI to prevent blocking your FastAPI server
        self.client = AsyncOpenAI(
            base_url="https://api.groq.com/openai/v1",
            api_key=settings.GROQ_API_KEY
        )
        self.tavily = TavilyClient(api_key=settings.TAVILY_API_KEY)

    async def perform_company_research(self, company_name: str, industry: str):
        # 1. Tavily Search with Fallback
        try:
            search_query = f"{company_name} {industry} value proposition and news"
            # Tavily is currently synchronous; we wrap it to keep it non-blocking
            search_results = await asyncio.to_thread(
                self.tavily.search, query=search_query, search_depth="basic"
            )
        except Exception as e:
            logger.warning(f"Tavily Search failed: {e}. Falling back to AI knowledge.")
            search_results = "No recent web data found."

        # 2. AI Research with Proper Groq/OpenAI Error Handling
        prompt = f"Analyze this company: {company_name} in {industry}. Context: {search_results}"
        
        try:
            response = await self.client.chat.completions.create(
                model=settings.MODEL_NAME,
                messages=[{"role": "user", "content": prompt}]
            )
            return response.choices[0].message.content

        except openai.RateLimitError:
            logger.error("Groq Rate Limit Hit (429).")
            return "Error: The AI service is currently busy. Please try again in a moment."
            
        except openai.AuthenticationError:
            logger.error("Groq API Key is invalid or missing.")
            return "Error: AI authentication failed. Check your API configuration."
            
        except openai.APIError as e:
            logger.error(f"Groq API Error: {e}")
            return f"Error: The AI service returned an error."
            
        except Exception as e:
            logger.error(f"Unexpected Research Error: {e}")
            return "Error: An unexpected error occurred."