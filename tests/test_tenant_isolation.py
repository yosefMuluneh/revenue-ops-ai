import unittest
from unittest.mock import MagicMock

from sqlalchemy import select

from app.core.db import apply_database_security_context
from app.models.agent_run import AgentRun
from app.models.lead import Lead
from app.repositories.agent_run_repo import AgentRunRepository
from app.repositories.lead_repo import LeadRepository


class TenantRepositoryScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_lead_lookup_always_includes_workspace_predicate(self):
        session = MagicMock()
        captured = {}

        async def execute(statement):
            captured["statement"] = statement
            return MagicMock(scalar_one_or_none=lambda: None)

        session.execute = execute
        await LeadRepository(session, "workspace-a").get_lead_by_id(17)
        sql = str(captured["statement"])
        self.assertIn("leads.workspace_id", sql)
        self.assertIn("leads.id", sql)

    async def test_agent_run_lookup_always_includes_workspace_predicate(self):
        session = MagicMock()
        captured = {}

        async def execute(statement):
            captured["statement"] = statement
            return MagicMock(scalar_one_or_none=lambda: None)

        session.execute = execute
        await AgentRunRepository(session, "workspace-a").get_by_id("run-1")
        sql = str(captured["statement"])
        self.assertIn("agent_runs.workspace_id", sql)
        self.assertIn("agent_runs.id", sql)

    async def test_agent_run_list_is_workspace_scoped(self):
        session = MagicMock()
        captured = {}

        async def execute(statement):
            captured["statement"] = statement
            return MagicMock(scalars=lambda: MagicMock(all=lambda: []))

        session.execute = execute
        await AgentRunRepository(session, "workspace-a").list_runs()
        self.assertIn("agent_runs.workspace_id", str(captured["statement"]))

    def test_database_context_sets_transaction_local_workspace(self):
        session = MagicMock()
        session.info = {"workspace_id": "workspace-a"}
        connection = MagicMock()
        apply_database_security_context(session, None, connection)
        statement = connection.execute.call_args.args[0]
        self.assertIn("set_config('app.workspace_id'", str(statement))
        self.assertEqual(
            connection.execute.call_args.kwargs["params"]["workspace_id"],
            "workspace-a",
        )

    def test_worker_context_is_distinct_from_user_workspace_context(self):
        session = MagicMock()
        session.info = {"worker_mode": True, "workspace_id": "workspace-a"}
        connection = MagicMock()
        apply_database_security_context(session, None, connection)
        self.assertIn("app.worker_mode", str(connection.execute.call_args.args[0]))
        self.assertNotIn("workspace_id", connection.execute.call_args.kwargs.get("params", {}))


if __name__ == "__main__":
    unittest.main()
