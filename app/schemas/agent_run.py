from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AgentRunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"


class AgentRunCreate(BaseModel):
    lead_id: int = Field(gt=0)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class AgentRunDecision(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class AgentRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    lead_id: int
    status: AgentRunStatus
    current_step: str | None
    attempt_count: int
    max_attempts: int
    input_snapshot: dict[str, Any]
    result: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    decision_note: str | None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    approved_at: datetime | None
    rejected_at: datetime | None
