from contextlib import contextmanager
from functools import lru_cache
from typing import Iterator

from langsmith import Client, tracing_context

from app.core.config import settings


@lru_cache(maxsize=1)
def get_langsmith_client() -> Client:
    """Create one privacy-configured LangSmith client when tracing is enabled."""
    if not settings.LANGSMITH_TRACING_ENABLED or not settings.LANGSMITH_API_KEY:
        raise RuntimeError("LangSmith tracing is not configured")

    return Client(
        api_key=settings.LANGSMITH_API_KEY,
        hide_inputs=True,
        hide_outputs=True,
        hide_metadata=True,
    )


@contextmanager
def langsmith_trace_context() -> Iterator[None]:
    """Apply opt-in tracing and privacy settings to the current async context."""
    if not settings.LANGSMITH_TRACING_ENABLED:
        # Explicitly override any process-wide LangSmith tracing environment
        # settings so this feature remains opt-in at the application level.
        with tracing_context(enabled=False):
            yield
        return

    client = get_langsmith_client()
    with tracing_context(
        project_name=settings.LANGSMITH_PROJECT,
        client=client,
        enabled=True,
        tags=["revops-ai", "outreach"],
    ):
        yield
