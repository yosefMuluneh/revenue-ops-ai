# app/schemas/lead.py
from pydantic import BaseModel, EmailStr, field_validator, computed_field
from typing import Optional
from datetime import datetime

class LeadBase(BaseModel):
    company: str
    industry: str
    # Adding these to the base so they are shared
    email_subject: Optional[str] = None
    email_body: Optional[str] = None
    email_draft: Optional[str] = None

class LeadCreate(LeadBase):
    # Keeping your existing validation logic
    first_name: str
    last_name: str
    email: EmailStr
    use_case: Optional[str] = "General Inquiry"

    @field_validator("email")
    @classmethod
    def ensure_business_model(cls, v: str) -> str:
        disallowed = ["gmail.com", "yahoo.com", "outlook.com", "hotmail.com"]
        domain = v.split("@")[-1].lower()
        if domain in disallowed:
            raise ValueError(f"Registration with {domain} is not permitted.")
        return v

class LeadResponse(LeadBase):
    id: int
    research_summary: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True # Critical for SQLAlchemy Mapped objects