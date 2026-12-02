import time
import unittest
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.v1.endpoints.leads import router as leads_router

from app.core.auth import _verify_session_token
from app.core.config import settings


class ClerkTokenVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public_key = cls.private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()

    def token(self, **overrides):
        now = int(time.time())
        claims = {
            "sub": "user_clerk_123",
            "iss": "https://example.clerk.accounts.dev",
            "iat": now,
            "exp": now + 300,
            "azp": "http://localhost:5173",
        }
        claims.update(overrides)
        return jwt.encode(claims, self.private_key, algorithm="RS256")

    def configured(self):
        return patch.multiple(
            settings,
            CLERK_JWT_KEY=self.public_key,
            CLERK_ISSUER="https://example.clerk.accounts.dev",
        )

    def test_accepts_valid_signed_session_from_authorized_frontend(self):
        with self.configured():
            claims = _verify_session_token(
                self.token(),
                ["http://localhost:5173"],
            )
        self.assertEqual(claims["sub"], "user_clerk_123")

    def test_rejects_when_authorized_party_allowlist_is_empty(self):
        with self.configured():
            with self.assertRaises(HTTPException) as raised:
                _verify_session_token(self.token(), [])
        self.assertEqual(raised.exception.status_code, 401)

    def test_rejects_token_from_untrusted_frontend_origin(self):
        with self.configured():
            with self.assertRaises(HTTPException) as raised:
                _verify_session_token(
                    self.token(azp="https://attacker.example"),
                    ["http://localhost:5173"],
                )
        self.assertEqual(raised.exception.status_code, 401)

    def test_rejects_wrong_issuer(self):
        with self.configured():
            with self.assertRaises(HTTPException) as raised:
                _verify_session_token(
                    self.token(iss="https://another.clerk.accounts.dev"),
                    ["http://localhost:5173"],
                )
        self.assertEqual(raised.exception.status_code, 401)

    def test_rejects_expired_token(self):
        with self.configured():
            with self.assertRaises(HTTPException) as raised:
                _verify_session_token(
                    self.token(exp=int(time.time()) - 30, iat=int(time.time()) - 60),
                    ["http://localhost:5173"],
                )
        self.assertEqual(raised.exception.status_code, 401)

    def test_protected_lead_endpoint_rejects_missing_bearer_token(self):
        app = FastAPI()
        app.include_router(leads_router, prefix="/api/v1/leads")
        with TestClient(app) as client:
            response = client.get("/api/v1/leads/")
        self.assertEqual(response.status_code, 401)

    def test_fails_closed_when_clerk_verification_is_not_configured(self):
        with patch.multiple(settings, CLERK_JWT_KEY=None, CLERK_ISSUER=None):
            with self.assertRaises(HTTPException) as raised:
                _verify_session_token(self.token(), ["http://localhost:5173"])
        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
