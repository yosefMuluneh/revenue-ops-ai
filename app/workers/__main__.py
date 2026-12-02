"""Run the durable agent queue with its dedicated database role.

Start with: uv run python -m app.workers
Stop with Ctrl+C.
"""
import asyncio
import logging

from app.core.db import create_worker_session_factory
# Register Lead's table in shared SQLAlchemy metadata before AgentRun flushes
# its foreign key to leads.id. The worker consumes immutable snapshots and
# does not query the leads table, but metadata registration remains required.
from app.models.lead import Lead  # noqa: F401
from app.models.workspace import Workspace  # noqa: F401
from app.services.agent_run_handler import build_agent_run_handler
from app.workers.agent_run_worker import AgentRunWorker


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    worker_engine, worker_sessions = create_worker_session_factory()
    stop_event = asyncio.Event()
    try:
        worker = AgentRunWorker(
            worker_sessions,
            build_agent_run_handler(),
        )
        await worker.run_forever(stop_event)
    finally:
        stop_event.set()
        await worker_engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Agent run worker stopped")
