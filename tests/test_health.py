from contextlib import asynccontextmanager
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.main import app


class FakeConnection:
    async def execute(self, statement):
        return None


@asynccontextmanager
async def connected_database():
    yield FakeConnection()


@asynccontextmanager
async def unavailable_database():
    raise SQLAlchemyError("database unavailable")
    yield  # pragma: no cover


class HealthEndpointTests(TestCase):
    def test_liveness_returns_ok_without_database_access(self):
        with TestClient(app) as client:
            response = client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_readiness_returns_ready_when_database_query_succeeds(self):
        with patch("app.main.engine.connect", connected_database):
            with TestClient(app) as client:
                response = client.get("/health/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"status": "ready", "database": "connected"},
        )

    def test_readiness_returns_503_when_database_is_unavailable(self):
        with patch("app.main.engine.connect", unavailable_database):
            with TestClient(app) as client:
                response = client.get("/health/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Database is unavailable")

    def test_api_routes_are_registered(self):
        with TestClient(app) as client:
            response = client.get("/openapi.json")

        self.assertEqual(response.status_code, 200)
        paths = response.json()["paths"]
        self.assertIn("/api/v1/research/", paths)
        self.assertIn("/api/v1/leads/", paths)
        self.assertIn("/api/v1/outreach/{lead_id}/generate-email", paths)
