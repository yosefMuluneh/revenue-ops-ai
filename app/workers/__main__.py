"""Run the durable agent queue as a standalone process.

Start with: uv run python -m app.workers
Stop with Ctrl+C. The worker shares the API database configuration but runs
independently from the FastAPI process.
"""
import asyncio
import logging

from app.core.db import SessionLocal
# Register Lead's table in shared SQLAlchemy metadata before AgentRun flushes
# its foreign key to leads.id. The API imports this model through its routers,
# but the standalone worker has no API import chain.
from app.models.lead import Lead  # noqa: F401\nfrom app.models.workspace import Workspace  # noqa: F401
from app.services.agent_run_handler import build_agent_run_handler
from app.workers.agent_run_worker import AgentRunWorker


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    worker = AgentRunWorker(
        SessionLocal,
        build_agent_run_handler(),
    )
    stop_event = asyncio.Event()
    try:
        await worker.run_forever(stop_event)
    finally:
        stop_event.set()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Agent run worker stopped")
