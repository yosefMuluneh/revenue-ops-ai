# app/models/lead.py
from datetime import datetime
from sqlalchemy import String, DateTime, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.core.db import Base

class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    company: Mapped[str] = mapped_column(String(255), index=True)
    industry: Mapped[str] = mapped_column(String(100))
    research_summary: Mapped[str] = mapped_column(Text, nullable=True)
    
    # Consistent 2.0 Style for structured email data
    email_subject: Mapped[str] = mapped_column(String(255), nullable=True)
    email_body: Mapped[str] = mapped_column(Text, nullable=True)
    
    # Keeping this for backward compatibility or removing if you prefer
    email_draft: Mapped[str] = mapped_column(Text, nullable=True) 
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)