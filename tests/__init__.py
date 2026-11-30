"""Test package configuration.

These defaults allow importing the application in tests without requiring
developers to expose real provider credentials.
"""

import os

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://test:test@127.0.0.1:5432/test_db",
)
os.environ.setdefault("GROQ_API_KEY", "test-groq-key")
os.environ.setdefault("SERPER_API_KEY", "test-serper-key")
os.environ.setdefault("DB_ECHO", "false")
