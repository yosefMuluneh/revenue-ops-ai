from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ResearchSource(BaseModel):
    """A source returned by the web-search provider."""

    model_config = ConfigDict(extra="forbid")

    source_id: Optional[str] = None
    category: str
    title: str
    url: str
    snippet: str
    published_at: Optional[str] = None
    retrieved_at: datetime


class ResearchQueryResult(BaseModel):
    """Outcome of one targeted search query."""

    category: str
    query: str
    sources: list[ResearchSource] = Field(default_factory=list)
    error: Optional[str] = None


class CompanyResearchResult(BaseModel):
    """Research synthesis plus the source records used to produce it."""

    summary: str
    sources: list[ResearchSource]
    query_results: list[ResearchQueryResult]
