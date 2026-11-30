from datetime import datetime
from typing import Literal, Optional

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


ResearchSection = Literal[
    "financial_news_triggers",
    "strategic_shifts",
    "personalization_hooks",
    "concise_summary",
]


class ResearchClaim(BaseModel):
    """One concise factual statement and the source records supporting it."""

    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)


class ResearchSynthesis(BaseModel):
    """Structured model output; citations are rendered by the application."""

    model_config = ConfigDict(extra="forbid")

    financial_news_triggers: list[ResearchClaim] = Field(default_factory=list)
    strategic_shifts: list[ResearchClaim] = Field(default_factory=list)
    personalization_hooks: list[ResearchClaim] = Field(default_factory=list)
    concise_summary: list[ResearchClaim] = Field(default_factory=list)


class CompanyResearchResult(BaseModel):
    """Research synthesis plus the source records used to produce it."""

    summary: str
    sources: list[ResearchSource]
    query_results: list[ResearchQueryResult]
