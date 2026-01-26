from pydantic import BaseModel, EmailStr, field_validator, computed_field
from typing import Optional

# These are domains we want to filter out for B2B Rev-Ops
DISALLOWED_DOMAINS = ["gmail.com", "yahoo.com", "outlook.com", "hotmail.com"]

class LeadCreate(BaseModel):
    first_name: str
    last_name: str
    email: EmailStr
    company: str
    industry: str
    use_case: Optional[str] = "Genral Inquiry"

    @field_validator("email")
    @classmethod
    def ensure_business_model(cls, v: str) -> str:
        domain = v.split("@")[-1].lower()
        if domain in DISALLOWED_DOMAINS:
            raise ValueError(
                f"Registration with {domain} is not permitted. Please use a company email."
            )
        return v
    
    @computed_field
    @property
    def priority(self) -> str:
        """
        Logic: High-value industries get flagged for 
        immediate AI processing.
        """
        high_value_sectors = ["fintech", "saas", "artificial intelligence", "finance"]
        if self.industry.lower() in high_value_sectors:
            return "High"
        return "Standard"
