"""
tests/unit/test_audit_and_perf.py — Unit tests for:
  - Performance: user Redis cache (core/dependencies.py)
  - Issue #9:  Audit log service + router
  - Issue #13: Theme toggle (ThemeProvider — frontend, validated at build time)
  - Issue #40: HTTPS redirect middleware
  - Issue #43: Task priority update endpoint + priority book-keeping
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


def _make_user_mock(uid: str | None = None):
    """Return a MagicMock shaped like a User ORM instance."""
    uid = uid or str(uuid.uuid4())
    m = MagicMock()
    m.id = uuid.UUID(uid)
    m.email = "test@example.com"
    m.display_name = "Test User"
    m.role = "user"
    m.status = "active"
    m.permissions = {}
    m.channel_ids = {}
    m.password_hash = "$2b$12$xxx"
    return m


# ─────────────────────────────────────────────────────────────────────────────
# Performance — user cache helpers
# ─────────────────────────────────────────────────────────────────────────────

class TestUserCache:
    """Pure-unit tests for the Redis user-cache helpers in core.dependencies."""

    def test_user_to_dict_round_trips(self):
        from core.dependencies import _user_from_dict, _user_to_dict
        user = _make_user_mock()
        d = _user_to_dict(user)
        restored = _user_from_dict(d)
        assert str(restored.id) == str(user.id)
        assert restored.email == user.email
        assert restored.role == user.role
        assert restored.status == user.status

    def test_user_cache_key_format(self):
        from core.dependencies import _user_cache_key
        key = _user_cache_key("abc-123")
        assert key.startswith("user_auth:")

    def test_apikey_cache_key_is_sha256(self):
        import hashlib
        from core.dependencies import _apikey_cache_key
        raw_key = "alb_someapikey"
        cache_key = _apikey_cache_key(raw_key)
        expected_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        assert expected_hash in cache_key

    @pytest.mark.asyncio
    async def test_get_user_cached_returns_from_cache(self):
        from core.dependencies import _user_to_dict
        user = _make_user_mock()
        cached_data = json.dumps(_user_to_dict(user))

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=cached_data)
        mock_db = AsyncMock()

        with patch("core.redis_client.get_redis", new=AsyncMock(return_value=mock_redis)):
            from core.dependencies import _get_user_cached
            result = await _get_user_cached(str(user.id), mock_db)

        assert result is not None
        assert str(result.id) == str(user.id)
        # DB should NOT have been hit
        mock_db.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_get_user_cached_falls_back_to_db_on_miss(self):
        user = _make_user_mock()

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)  # cache miss
        mock_redis.set = AsyncMock()
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = user
        mock_db.execute = AsyncMock(return_value=mock_result)

        with patch("core.redis_client.get_redis", new=AsyncMock(return_value=mock_redis)):
            from core.dependencies import _get_user_cached
            result = await _get_user_cached(str(user.id), mock_db)

        assert result is user
        mock_db.execute.assert_called_once()
        # Cache should be populated
        mock_redis.set.assert_called_once()

    @pytest.mark.asyncio
    async def test_invalidate_user_cache_deletes_key(self):
        mock_redis = AsyncMock()
        mock_redis.delete = AsyncMock()

        with patch("core.redis_client.get_redis", new=AsyncMock(return_value=mock_redis)):
            from core.dependencies import invalidate_user_cache
            await invalidate_user_cache("test-uid")

        mock_redis.delete.assert_called_once()

    @pytest.mark.asyncio
    async def test_cache_miss_on_redis_failure_still_queries_db(self):
        """Redis failure must not break auth — falls back to DB."""
        user = _make_user_mock()

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(side_effect=Exception("Redis down"))
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = user
        mock_db.execute = AsyncMock(return_value=mock_result)

        with patch("core.redis_client.get_redis", new=AsyncMock(return_value=mock_redis)):
            from core.dependencies import _get_user_cached
            result = await _get_user_cached(str(user.id), mock_db)

        assert result is user


# ─────────────────────────────────────────────────────────────────────────────
# Issue #9 — Audit log service
# ─────────────────────────────────────────────────────────────────────────────

class TestAuditService:
    @pytest.mark.asyncio
    async def test_log_event_adds_record(self):
        from services.audit_service import log_event

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_db.commit = AsyncMock()

        await log_event(
            mock_db,
            "spawn",
            user_id=uuid.uuid4(),
            resource_type="agent",
            resource_id=uuid.uuid4(),
        )
        mock_db.add.assert_called_once()
        mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_log_event_swallows_errors(self):
        """DB failure must not propagate to caller."""
        from services.audit_service import log_event

        mock_db = AsyncMock()
        mock_db.add = MagicMock(side_effect=Exception("DB error"))
        mock_db.rollback = AsyncMock()

        # Should not raise
        await log_event(mock_db, "delete")

    @pytest.mark.asyncio
    async def test_log_event_string_uuid_coercion(self):
        """String user_id / resource_id must be coerced to UUID."""
        from services.audit_service import log_event
        from models.audit_log import AuditLog

        uid = str(uuid.uuid4())
        rid = str(uuid.uuid4())
        captured: list = []

        mock_db = AsyncMock()
        mock_db.add = MagicMock(side_effect=lambda obj: captured.append(obj))
        mock_db.commit = AsyncMock()

        await log_event(mock_db, "update", user_id=uid, resource_id=rid, resource_type="pipeline")

        assert len(captured) == 1
        assert isinstance(captured[0].user_id, uuid.UUID)
        assert isinstance(captured[0].resource_id, uuid.UUID)

    @pytest.mark.asyncio
    async def test_log_event_no_user_id(self):
        """log_event with no user_id (system action) should still work."""
        from services.audit_service import log_event

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_db.commit = AsyncMock()

        await log_event(mock_db, "system_boot", actor_type="system")
        mock_db.add.assert_called_once()


class TestAuditEndpoints:
    @pytest.mark.asyncio
    async def test_list_audit_logs_requires_auth(self, client: AsyncClient):
        resp = await client.get("/audit/logs")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_agent_timeline_requires_auth(self, client: AsyncClient):
        resp = await client.get(f"/audit/agents/{uuid.uuid4()}")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_export_requires_auth(self, client: AsyncClient):
        resp = await client.get("/audit/export")
        assert resp.status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# Issue #40 — HTTPS redirect middleware
# ─────────────────────────────────────────────────────────────────────────────

class TestHTTPSRedirectMiddleware:
    def test_dev_mode_does_not_redirect(self):
        """In dev mode the middleware is transparent — no redirect."""
        from core.https_redirect import HTTPSRedirectMiddleware
        from starlette.applications import Starlette
        from starlette.responses import PlainTextResponse
        from starlette.routing import Route
        from starlette.testclient import TestClient

        async def view(request):
            return PlainTextResponse("OK")

        app = Starlette(routes=[Route("/ping", view)])
        app.add_middleware(HTTPSRedirectMiddleware, production=False)

        client = TestClient(app, follow_redirects=False)
        resp = client.get("/ping", headers={"x-forwarded-proto": "http"})
        assert resp.status_code == 200

    def test_production_redirects_http(self):
        """In production mode, plain HTTP → HTTPS 301 redirect."""
        from core.https_redirect import HTTPSRedirectMiddleware
        from starlette.applications import Starlette
        from starlette.responses import PlainTextResponse
        from starlette.routing import Route
        from starlette.testclient import TestClient

        async def view(request):
            return PlainTextResponse("OK")

        app = Starlette(routes=[Route("/ping", view)])
        app.add_middleware(HTTPSRedirectMiddleware, production=True)

        client = TestClient(app, follow_redirects=False)
        resp = client.get(
            "/ping",
            headers={"x-forwarded-proto": "http"},
        )
        assert resp.status_code in (301, 307)
        assert resp.headers["location"].startswith("https://")

    def test_health_exempt_from_redirect(self):
        """Health endpoint never redirected even in production."""
        from core.https_redirect import HTTPSRedirectMiddleware
        from starlette.applications import Starlette
        from starlette.responses import PlainTextResponse
        from starlette.routing import Route
        from starlette.testclient import TestClient

        async def health(request):
            return PlainTextResponse("ok")

        app = Starlette(routes=[Route("/health", health)])
        app.add_middleware(HTTPSRedirectMiddleware, production=True)

        client = TestClient(app, follow_redirects=False)
        resp = client.get("/health", headers={"x-forwarded-proto": "http"})
        assert resp.status_code == 200

    def test_https_requests_pass_through(self):
        """Requests already on HTTPS must not be redirected."""
        from core.https_redirect import HTTPSRedirectMiddleware
        from starlette.applications import Starlette
        from starlette.responses import PlainTextResponse
        from starlette.routing import Route
        from starlette.testclient import TestClient

        async def view(request):
            return PlainTextResponse("OK")

        app = Starlette(routes=[Route("/secure", view)])
        app.add_middleware(HTTPSRedirectMiddleware, production=True)

        client = TestClient(app, follow_redirects=False)
        resp = client.get("/secure", headers={"x-forwarded-proto": "https"})
        assert resp.status_code == 200


# ─────────────────────────────────────────────────────────────────────────────
# Issue #43 — Task priority endpoint
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.skip(reason="Task priority endpoint removed (tasks feature deleted)")
class TestTaskPriorityEndpoint:
    @pytest.mark.asyncio
    async def test_priority_update_requires_auth(self, client: AsyncClient):
        resp = await client.patch(
            f"/tasks/{uuid.uuid4()}/priority",
            json={"priority": 1},
        )
        assert resp.status_code == 401


@pytest.mark.skip(reason="Task queue service deleted in orchestrator simplification")
class TestPriorityBoost:
    @pytest.mark.asyncio
    async def test_boost_stale_tasks_no_stale_returns_zero(self):
        """boost_stale_tasks returns 0 when no stale tasks exist."""
        from services.task_queue import boost_stale_tasks

        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        with patch("core.database.AsyncSessionLocal") as mock_session_cls:
            ctx = AsyncMock()
            ctx.__aenter__ = AsyncMock(return_value=mock_db)
            ctx.__aexit__ = AsyncMock(return_value=False)
            mock_session_cls.return_value = ctx
            result = await boost_stale_tasks()

        assert result == 0

    @pytest.mark.asyncio
    async def test_boost_reduces_priority_value(self):
        """Stale pending tasks should have their priority integer decremented."""
        from services.task_queue import boost_stale_tasks
        # Use a plain object so we can track attribute mutation
        class FakeTask:
            priority = 5
            status = "pending"

        task = FakeTask()

        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [task]
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        with patch("core.database.AsyncSessionLocal") as mock_session_cls:
            ctx = AsyncMock()
            ctx.__aenter__ = AsyncMock(return_value=mock_db)
            ctx.__aexit__ = AsyncMock(return_value=False)
            mock_session_cls.return_value = ctx
            result = await boost_stale_tasks(age_minutes=0, boost_amount=1)

        assert task.priority == 4
        assert result == 1

    @pytest.mark.asyncio
    async def test_boost_clamps_to_one(self):
        """Priority must never go below 1 (1 = highest urgency)."""
        from services.task_queue import boost_stale_tasks
        class FakeTask:
            priority = 1
            status = "pending"

        task = FakeTask()

        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [task]
        mock_db.execute = AsyncMock(return_value=mock_result)
        mock_db.commit = AsyncMock()

        with patch("core.database.AsyncSessionLocal") as mock_session_cls:
            ctx = AsyncMock()
            ctx.__aenter__ = AsyncMock(return_value=mock_db)
            ctx.__aexit__ = AsyncMock(return_value=False)
            mock_session_cls.return_value = ctx
            result = await boost_stale_tasks(age_minutes=0, boost_amount=5)

        assert task.priority >= 1
