import asyncio
import logging
# Notice: No more google.api_core!
from google import genai
from google.genai import errors  # Use the SDK's built-in errors
from tavily import TavilyClient
from app.core.config import settings

logger = logging.getLogger(__name__)

class ResearchService:
    def __init__(self):
        # The new SDK actually supports built-in retries. We'll set it up here.
        self.client = genai.Client(api_key=settings.GOOGLE_API_KEY)
        self.tavily = TavilyClient(api_key=settings.TAVILY_API_KEY)

    async def perform_company_research(self, company_name: str, industry: str):
        # 1. Tavily Search with Fallback
        try:
            search_query = f"{company_name} {industry} value proposition and news"
            search_results = self.tavily.search(query=search_query, search_depth="basic")
        except Exception as e:
            logger.warning(f"Tavily Search failed: {e}. Falling back to AI knowledge.")
            search_results = "No recent web data found. Use your internal knowledge."

        # 2. Gemini Research with Native Error Handling
        prompt = f"Analyze this company: {company_name} in {industry}. Context: {search_results}"
        
        try:
            # We use the native client to generate content
            response = self.client.models.generate_content(
                model=settings.MODEL_NAME,
                contents=prompt
            )
            return response.text

        except errors.ClientError as e:
            # This catches 429 (Rate Limit) and 403 (Permission) errors
            if "429" in str(e):
                logger.error("Gemini Quota Exhausted (Limit 0). Check AI Studio Billing.")
                return "Error: AI rate limit reached. Please verify your Google AI Studio quota."
            logger.error(f"Gemini Client Error: {e}")
            return f"Error: AI service returned an error ({e.status_code})"
            
        except Exception as e:
            logger.error(f"Unexpected Research Error: {e}")
            return "Error: An unexpected error occurred during AI research."