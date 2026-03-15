"""
tests/unit/test_auth.py — Unit tests for auth endpoints and security.
Task 1.16
"""

import pytest
from httpx import AsyncClient

from core.security import (
    create_access_token,
    extract_subject,
    generate_api_key,
    hash_password,
    verify_password,
)


# ── security.py unit tests ────────────────────────────────────────────────────

class TestPasswordHashing:
    def test_hash_and_verify(self):
        hashed = hash_password("mypassword")
        assert verify_password("mypassword", hashed) is True

    def test_wrong_password_fails(self):
        hashed = hash_password("mypassword")
        assert verify_password("wrongpassword", hashed) is False

    def test_hash_is_not_plaintext(self):
        hashed = hash_password("mypassword")
        assert hashed != "mypassword"


class TestJWT:
    def test_create_and_extract(self):
        token = create_access_token(subject="user-123")
        subject = extract_subject(token)
        assert subject == "user-123"

    def test_invalid_token_returns_none(self):
        result = extract_subject("not.a.valid.token")
        assert result is None

    def test_token_with_extra_claims(self):
        token = create_access_token(
            subject="user-456", extra_claims={"role": "admin"}
        )
        from core.security import decode_access_token
        payload = decode_access_token(token)
        assert payload["role"] == "admin"
        assert payload["sub"] == "user-456"


class TestAPIKey:
    def test_generate_and_verify(self):
        plain, hashed = generate_api_key()
        assert plain.startswith("alb_")
        assert verify_password(plain, hashed) is True

    def test_wrong_key_fails(self):
        _plain, hashed = generate_api_key()
        from core.security import verify_api_key
        assert verify_api_key("alb_wrongkey", hashed) is False


# ── auth endpoints integration tests ─────────────────────────────────────────

@pytest.mark.asyncio
class TestHealthEndpoint:
    async def test_health_returns_200(self, client: AsyncClient):
        resp = await client.get("/health")
        # Docker/Redis won't be available in unit tests — just check structure
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "services" in data

    async def test_health_has_api_service(self, client: AsyncClient):
        resp = await client.get("/health")
        data = resp.json()
        assert data["services"]["api"] == "ok"


@pytest.mark.asyncio
class TestLoginEndpoint:
    async def test_login_with_wrong_credentials(self, client: AsyncClient):
        resp = await client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        assert resp.status_code == 401

    async def test_me_without_token_raises_401(self, client: AsyncClient):
        resp = await client.get("/auth/me")
        assert resp.status_code == 401
