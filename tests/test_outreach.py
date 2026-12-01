import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from app.core.config import Settings
from app.core.langsmith import get_langsmith_client, langsmith_trace_context
from app.services.outreach import OutreachService


class LangSmithConfigurationTests(TestCase):
    def test_tracing_is_disabled_by_default(self):
        config = Settings(
            DATABASE_URL="postgresql+asyncpg://user:pass@localhost/db",
            GROQ_API_KEY="test-key",
            SERPER_API_KEY="test-key",
            _env_file=None,
        )

        self.assertFalse(config.LANGSMITH_TRACING_ENABLED)

    def test_enabled_tracing_requires_api_key(self):
        with self.assertRaisesRegex(ValueError, "LANGSMITH_API_KEY is required"):
            Settings(
                DATABASE_URL="postgresql+asyncpg://user:pass@localhost/db",
                GROQ_API_KEY="test-key",
                SERPER_API_KEY="test-key",
                LANGSMITH_TRACING_ENABLED=True,
                _env_file=None,
            )

    def test_langsmith_client_hides_inputs_outputs_and_metadata(self):
        get_langsmith_client.cache_clear()
        try:
            with (
                patch("app.core.langsmith.settings.LANGSMITH_TRACING_ENABLED", True),
                patch("app.core.langsmith.settings.LANGSMITH_API_KEY", "test-key"),
                patch("app.core.langsmith.Client") as client_class,
            ):
                get_langsmith_client()

            client_class.assert_called_once_with(
                api_key="test-key",
                hide_inputs=True,
                hide_outputs=True,
                hide_metadata=True,
            )
        finally:
            get_langsmith_client.cache_clear()

    def test_disabled_context_explicitly_disables_tracing(self):
        with (
            patch("app.core.langsmith.settings.LANGSMITH_TRACING_ENABLED", False),
            patch("app.core.langsmith.get_langsmith_client") as get_client,
            patch("app.core.langsmith.tracing_context") as context_factory,
        ):
            context_factory.return_value = nullcontext()
            with langsmith_trace_context():
                pass

        get_client.assert_not_called()
        context_factory.assert_called_once_with(enabled=False)

    def test_enabled_context_propagates_privacy_configured_client(self):
        fake_client = Mock()
        with (
            patch("app.core.langsmith.settings.LANGSMITH_TRACING_ENABLED", True),
            patch("app.core.langsmith.settings.LANGSMITH_PROJECT", "test-project"),
            patch("app.core.langsmith.get_langsmith_client", return_value=fake_client),
            patch("app.core.langsmith.tracing_context") as context_factory,
        ):
            context_factory.return_value = nullcontext()
            with langsmith_trace_context():
                pass

        context_factory.assert_called_once_with(
            project_name="test-project",
            client=fake_client,
            enabled=True,
            tags=["revops-ai", "outreach"],
        )


class OutreachServiceTests(IsolatedAsyncioTestCase):
    def make_service(self, lead=None):
        repo = Mock()
        repo.get_lead_by_id = AsyncMock(return_value=lead)
        repo.update_lead_email = AsyncMock()
        service = OutreachService.__new__(OutreachService)
        service.repo = repo
        service.client = Mock()
        service.client.chat.completions.create = AsyncMock()
        return service, repo

    async def test_missing_lead_returns_not_found_without_calling_model(self):
        service, repo = self.make_service()

        result = await service.generate_and_save_email(42)

        self.assertEqual(result, {"error": "Lead not found"})
        service.client.chat.completions.create.assert_not_awaited()
        repo.update_lead_email.assert_not_awaited()

    async def test_successful_generation_saves_and_returns_email(self):
        lead = SimpleNamespace(
            company="Example Corp",
            industry="Software",
            research_summary="A recent product launch.",
        )
        service, repo = self.make_service(lead)
        service.client.chat.completions.create.return_value = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {"subject": "A relevant idea", "body": "Hello there."}
                        )
                    )
                )
            ]
        )

        result = await service.generate_and_save_email(42)

        self.assertEqual(
            result,
            {"subject": "A relevant idea", "body": "Hello there."},
        )
        repo.update_lead_email.assert_awaited_once_with(
            42, "A relevant idea", "Hello there."
        )

    async def test_invalid_json_returns_safe_error(self):
        lead = SimpleNamespace(
            company="Example Corp",
            industry="Software",
            research_summary="Research.",
        )
        service, repo = self.make_service(lead)
        service.client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="not-json"))]
        )

        result = await service.generate_and_save_email(42)

        self.assertEqual(result, {"error": "Failed to parse AI response."})
        repo.update_lead_email.assert_not_awaited()

    async def test_provider_error_does_not_leak_exception_text(self):
        lead = SimpleNamespace(
            company="Example Corp",
            industry="Software",
            research_summary="Research.",
        )
        service, repo = self.make_service(lead)
        service.client.chat.completions.create.side_effect = RuntimeError(
            "sensitive provider diagnostic"
        )

        result = await service.generate_and_save_email(42)

        self.assertEqual(
            result,
            {"error": "Unable to generate outreach email."},
        )
        self.assertNotIn("sensitive", str(result))
        repo.update_lead_email.assert_not_awaited()
