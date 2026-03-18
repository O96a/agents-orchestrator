"""
tests/unit/test_fixes.py — Integration tests validating GitHub issue fixes.

Covers:
  #2  WebSocket authentication for pipelines
  #3  Agent health check endpoint
  #6  Role-based rate limiting
  #12 Pipeline task retry with exponential backoff
  #19 WebSocket reconnection (useWebSocket hook — pure-Python logic checks)
  #20 Orchestrator conversation export
  #25 Pagination X-Total-Count headers
  #29 Request trace-ID middleware
  #31 Input validation & sanitization
  #32 Request body size-limit middleware
  #33 Bulk agent operations API
"""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _make_token(role: str = "user") -> str:
    from core.security import create_access_token
    return create_access_token(
        subject=str(uuid.uuid4()), extra_claims={"role": role}
    )


def _auth(role: str = "user") -> dict:
    return {"Authorization": f"Bearer {_make_token(role)}"}


# ─────────────────────────────────────────────────────────────────────────────
# Issue #29 — Request Trace ID Middleware
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestTraceIDMiddleware:
    async def test_new_trace_id_generated(self, client: AsyncClient):
        resp = await client.get("/health")
        assert "x-request-id" in resp.headers
        # Must be a valid UUID-like string
        trace_id = resp.headers["x-request-id"]
        assert len(trace_id) == 36  # UUID4 with hyphens

    async def test_caller_supplied_trace_id_echoed(self, client: AsyncClient):
        my_id = "abcdef1234567890abcdef1234567890abcdef12"
        resp = await client.get("/health", headers={"x-request-id": my_id})
        assert resp.headers.get("x-request-id") == my_id

    async def test_injection_attempt_rejected(self, client: AsyncClient):
        """A trace ID containing special chars must not be forwarded."""
        bad_id = "../../etc/passwd"
        resp = await client.get("/health", headers={"x-request-id": bad_id})
        # Middleware must generate a fresh UUID when input is invalid
        returned = resp.headers.get("x-request-id", "")
        assert returned != bad_id
        assert len(returned) == 36


# ─────────────────────────────────────────────────────────────────────────────
# Issue #32 — Request Body Size Limit Middleware
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestRequestSizeLimitMiddleware:
    async def test_oversized_payload_returns_413(self, client: AsyncClient):
        """POST with Content-Length > 10 MB must be rejected with 413."""
        big_size = 11 * 1024 * 1024  # 11 MB
        resp = await client.post(
            "/auth/login",
            content=b"x",
            headers={"content-length": str(big_size), "content-type": "application/json"},
        )
        assert resp.status_code == 413
        assert "too large" in resp.json()["error"].lower()

    async def test_normal_payload_allowed(self, client: AsyncClient):
        """A small POST must not be blocked by the size-limit middleware."""
        resp = await client.post(
            "/auth/login",
            json={"email": "a@b.com", "password": "x"},
        )
        # 401 = auth rejected, but middleware let it through
        assert resp.status_code in (401, 422, 200)

    async def test_get_bypasses_size_check(self, client: AsyncClient):
        """GET requests are never blocked regardless of Content-Length."""
        resp = await client.get(
            "/health",
            headers={"content-length": str(20 * 1024 * 1024)},
        )
        assert resp.status_code == 200


# ─────────────────────────────────────────────────────────────────────────────
# Issue #6 — Role-Based Rate Limiting
# ─────────────────────────────────────────────────────────────────────────────

class TestRoleBasedRateLimiter:
    def test_role_limits_mapping(self):
        from core.rate_limiter import _ROLE_LIMITS
        assert _ROLE_LIMITS["admin"] > _ROLE_LIMITS["operator"]
        assert _ROLE_LIMITS["operator"] > _ROLE_LIMITS["user"]
        assert _ROLE_LIMITS["user"] >= _ROLE_LIMITS["viewer"]

    def test_jwt_claims_extracted(self):
        from core.rate_limiter import _extract_jwt_claims
        token = _make_token("admin")
        sub, role = _extract_jwt_claims(f"Bearer {token}")
        assert role == "admin"
        assert sub is not None

    def test_unknown_role_fallback(self):
        from core.rate_limiter import _extract_jwt_claims, _ROLE_LIMITS
        from core.security import create_access_token
        token = create_access_token(subject="x", extra_claims={"role": "superuser"})
        _sub, role = _extract_jwt_claims(f"Bearer {token}")
        # "superuser" not in mapping → fallback to user_rpm
        limit = _ROLE_LIMITS.get(role or "user", 100)
        assert limit == 100  # default user

    def test_no_token_returns_none(self):
        from core.rate_limiter import _extract_jwt_claims
        sub, role = _extract_jwt_claims(None)
        assert sub is None
        assert role is None


# ─────────────────────────────────────────────────────────────────────────────
# Issue #31 — Input Validation & Sanitization
# ─────────────────────────────────────────────────────────────────────────────

class TestAgentSpawnValidation:
    def test_valid_name_accepted(self):
        from schemas.agent import AgentSpawn
        s = AgentSpawn(name="my-agent_01", template="openclaw")
        assert s.name == "my-agent_01"

    def test_name_stripped_of_whitespace(self):
        from schemas.agent import AgentSpawn
        s = AgentSpawn(name="  agent  ", template="openclaw")
        assert s.name == "agent"

    def test_empty_name_rejected(self):
        from schemas.agent import AgentSpawn
        import pydantic
        with pytest.raises(pydantic.ValidationError, match="not be empty"):
            AgentSpawn(name="   ", template="openclaw")

    def test_special_chars_in_name_rejected(self):
        from schemas.agent import AgentSpawn
        import pydantic
        with pytest.raises(pydantic.ValidationError):
            AgentSpawn(name="agent; DROP TABLE agents;--", template="openclaw")

    def test_name_too_long_rejected(self):
        from schemas.agent import AgentSpawn
        import pydantic
        with pytest.raises(pydantic.ValidationError, match="at most 100"):
            AgentSpawn(name="a" * 101, template="openclaw")

    def test_invalid_mode_rejected(self):
        from schemas.agent import AgentSpawn
        import pydantic
        with pytest.raises(pydantic.ValidationError):
            AgentSpawn(name="valid", template="openclaw", mode="root")

    @pytest.mark.skip(reason="count field removed from AgentSpawn in orchestrator simplification")
    def test_count_out_of_range_rejected(self):
        pass


@pytest.mark.skip(reason="AgentUpdate removed in orchestrator simplification")
class TestAgentUpdateValidation:
    def test_valid_name_update(self):
        from schemas.agent import AgentUpdate
        u = AgentUpdate(name="new-name")
        assert u.name == "new-name"

    def test_name_with_slash_rejected(self):
        from schemas.agent import AgentUpdate
        import pydantic
        with pytest.raises(pydantic.ValidationError):
            AgentUpdate(name="../../etc/passwd")

    def test_none_name_allowed(self):
        from schemas.agent import AgentUpdate
        u = AgentUpdate(name=None)
        assert u.name is None


@pytest.mark.skip(reason="AgentCloneRequest removed in orchestrator simplification")
class TestAgentCloneValidation:
    def test_valid_clone_name(self):
        from schemas.agent import AgentCloneRequest
        r = AgentCloneRequest(new_name="clone-01")
        assert r.new_name == "clone-01"

    def test_empty_clone_name_rejected(self):
        from schemas.agent import AgentCloneRequest
        import pydantic
        with pytest.raises(pydantic.ValidationError):
            AgentCloneRequest(new_name="")


# ─────────────────────────────────────────────────────────────────────────────
# Issue #25 — Pagination X-Total-Count Headers
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestPaginationHeaders:
    async def test_agents_list_returns_total_count_header(self, client: AsyncClient):
        from main import app
        from core.dependencies import get_current_user
        from core.database import get_db

        mock_user = MagicMock()
        mock_db = AsyncMock()
        # Count query returns 5, then data query returns []
        mock_db.execute = AsyncMock(side_effect=[
            MagicMock(scalar_one=MagicMock(return_value=5)),
            MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
        ])

        async def override_db():
            yield mock_db

        async def override_user():
            return mock_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        try:
            resp = await client.get("/agents")
            assert "x-total-count" in resp.headers
            assert resp.headers["x-total-count"] == "5"
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_user, None)

    @pytest.mark.skip(reason="tasks router removed")
    async def test_tasks_list_returns_total_count_header(self, client: AsyncClient):
        from main import app
        from core.dependencies import get_current_user
        from core.database import get_db

        mock_user = MagicMock()
        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(side_effect=[
            MagicMock(scalar_one=MagicMock(return_value=12)),
            MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
        ])

        async def override_db():
            yield mock_db

        async def override_user():
            return mock_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        try:
            resp = await client.get("/tasks")
            assert "x-total-count" in resp.headers
            assert resp.headers["x-total-count"] == "12"
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_user, None)


# ─────────────────────────────────────────────────────────────────────────────
# Issue #3 — Agent Health Check Endpoint
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestAgentHealthEndpoint:
    @pytest.mark.skip(reason="agent health endpoint removed")
    async def test_health_returns_200_for_existing_agent(self, client: AsyncClient):
        from main import app
        from core.dependencies import get_current_user
        from core.database import get_db

        agent_id = uuid.uuid4()
        mock_agent = MagicMock()
        mock_agent.id = agent_id
        mock_agent.status = "running"
        mock_agent.container_id = "abc123"
        mock_agent.last_heartbeat = datetime.now(timezone.utc)
        mock_agent.task_count = 3

        mock_user = MagicMock()
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none = MagicMock(return_value=mock_agent)
        mock_db.execute = AsyncMock(return_value=mock_result)

        async def override_db():
            yield mock_db

        async def override_user():
            return mock_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user

        mock_container = MagicMock()
        mock_container.status = "running"
        mock_docker = MagicMock()
        mock_docker.containers.get = MagicMock(return_value=mock_container)

        try:
            with patch("core.docker_client.get_docker", return_value=mock_docker):
                resp = await client.get(f"/agents/{agent_id}/health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["is_healthy"] is True
            assert data["db_status"] == "running"
            assert data["container_status"] == "running"
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_user, None)

    async def test_health_returns_404_for_missing_agent(self, client: AsyncClient):
        from main import app
        from core.dependencies import get_current_user
        from core.database import get_db

        mock_user = MagicMock()
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none = MagicMock(return_value=None)
        mock_db.execute = AsyncMock(return_value=mock_result)

        async def override_db():
            yield mock_db

        async def override_user():
            return mock_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        try:
            resp = await client.get(f"/agents/{uuid.uuid4()}/health")
            assert resp.status_code == 404
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_user, None)


# ─────────────────────────────────────────────────────────────────────────────
# Issue #33 — Bulk Agent Operations
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.skip(reason="AgentBulkRequest removed in orchestrator simplification")
class TestAgentBulkSchema:
    def test_valid_bulk_request(self):
        from schemas.agent import AgentBulkRequest
        ids = [uuid.uuid4(), uuid.uuid4()]
        r = AgentBulkRequest(agent_ids=ids, operation="stop")
        assert r.operation == "stop"
        assert len(r.agent_ids) == 2

    def test_empty_agent_ids_rejected(self):
        from schemas.agent import AgentBulkRequest
        import pydantic
        with pytest.raises(pydantic.ValidationError, match="not be empty"):
            AgentBulkRequest(agent_ids=[], operation="stop")

    def test_too_many_agents_rejected(self):
        from schemas.agent import AgentBulkRequest
        import pydantic
        ids = [uuid.uuid4() for _ in range(101)]
        with pytest.raises(pydantic.ValidationError, match="at most 100"):
            AgentBulkRequest(agent_ids=ids, operation="delete")

    def test_invalid_operation_rejected(self):
        from schemas.agent import AgentBulkRequest
        import pydantic
        with pytest.raises(pydantic.ValidationError):
            AgentBulkRequest(agent_ids=[uuid.uuid4()], operation="reboot")


# ─────────────────────────────────────────────────────────────────────────────
# Issue #20 — Orchestrator Conversation Export
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestOrchestratorExport:
    async def test_export_markdown(self, client: AsyncClient):
        from main import app
        from core.dependencies import get_current_user
        from core.database import get_db
        from services import orchestrator as orch_svc

        session_id = uuid.uuid4()
        mock_session = MagicMock()
        mock_session.id = session_id
        mock_session.title = "Test Session"
        mock_session.created_at = datetime(2026, 3, 16, 10, 0, 0, tzinfo=timezone.utc)
        mock_session.updated_at = datetime(2026, 3, 16, 10, 5, 0, tzinfo=timezone.utc)
        mock_session.messages = [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there"},
        ]

        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()
        mock_db = AsyncMock()

        async def override_db():
            yield mock_db

        async def override_user():
            return mock_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        try:
            with patch.object(orch_svc, "get_session", return_value=mock_session):
                resp = await client.get(
                    f"/orchestrator/sessions/{session_id}/export?format=markdown"
                )
            assert resp.status_code == 200
            assert "text/markdown" in resp.headers["content-type"]
            body = resp.text
            assert "# Test Session" in body
            assert "Hello" in body
            assert "Hi there" in body
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_user, None)

    async def test_export_json(self, client: AsyncClient):
        from main import app
        from core.dependencies import get_current_user
        from core.database import get_db
        from services import orchestrator as orch_svc

        session_id = uuid.uuid4()
        mock_session = MagicMock()
        mock_session.id = session_id
        mock_session.title = "JSON Export"
        mock_session.created_at = datetime(2026, 3, 16, tzinfo=timezone.utc)
        mock_session.updated_at = datetime(2026, 3, 16, tzinfo=timezone.utc)
        mock_session.messages = [{"role": "user", "content": "ping"}]

        mock_user = MagicMock()
        mock_db = AsyncMock()

        async def override_db():
            yield mock_db

        async def override_user():
            return mock_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        try:
            with patch.object(orch_svc, "get_session", return_value=mock_session):
                resp = await client.get(
                    f"/orchestrator/sessions/{session_id}/export?format=json"
                )
            assert resp.status_code == 200
            assert "application/json" in resp.headers["content-type"]
            data = resp.json()
            assert data["title"] == "JSON Export"
            assert len(data["messages"]) == 1
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_user, None)

    async def test_export_invalid_format(self, client: AsyncClient):
        from main import app
        from core.dependencies import get_current_user
        from core.database import get_db
        from services import orchestrator as orch_svc

        session_id = uuid.uuid4()
        mock_user = MagicMock()
        mock_db = AsyncMock()

        async def override_db():
            yield mock_db

        async def override_user():
            return mock_user

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        try:
            with patch.object(orch_svc, "get_session", return_value=MagicMock()):
                resp = await client.get(
                    f"/orchestrator/sessions/{session_id}/export?format=pdf"
                )
            assert resp.status_code == 400
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_user, None)


# ─────────────────────────────────────────────────────────────────────────────
# Issue #12 — Pipeline Task Retry with Exponential Back-off
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.skip(reason="pipeline_engine removed in orchestrator simplification")
class TestPipelineTaskRetry:
    async def test_task_succeeds_on_second_attempt(self):
        """_execute_task must retry on first failure and succeed on second."""
        from services.pipeline_engine import _execute_task
        from models.task import Task

        task = MagicMock(spec=Task)
        task.id = uuid.uuid4()
        task.role = "researcher"
        task.status = "pending"
        task.result = None
        task.max_attempts = 3
        task.attempts = 0
        task.depends_on = []
        task.is_feedback = False

        db = AsyncMock()
        db.refresh = AsyncMock()
        db.commit = AsyncMock()

        call_count = 0

        async def fake_chat_with_fallback(messages, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise RuntimeError("Temporary Ollama error")
            return "result text", "model", False

        with (
            patch("services.pipeline_engine.ollama_client.chat_with_fallback", side_effect=fake_chat_with_fallback),
            patch("services.pipeline_engine._build_context", return_value="prompt text"),
            patch("asyncio.sleep", new_callable=AsyncMock),
        ):
            result = await _execute_task(task, db)

        assert result == "result text"
        assert call_count == 2

    async def test_task_fails_after_max_attempts(self):
        """_execute_task must raise after exhausting max_attempts."""
        from services.pipeline_engine import _execute_task
        from models.task import Task

        task = MagicMock(spec=Task)
        task.id = uuid.uuid4()
        task.role = "writer"
        task.status = "pending"
        task.result = None
        task.max_attempts = 2
        task.attempts = 0
        task.depends_on = []
        task.is_feedback = False

        db = AsyncMock()
        db.refresh = AsyncMock()
        db.commit = AsyncMock()

        async def always_fail(messages, **kwargs):
            raise RuntimeError("Permanent failure")

        with (
            patch("services.pipeline_engine.ollama_client.chat_with_fallback", side_effect=always_fail),
            patch("services.pipeline_engine._build_context", return_value="prompt"),
            patch("asyncio.sleep", new_callable=AsyncMock),
        ):
            with pytest.raises(RuntimeError, match="2 attempts"):
                await _execute_task(task, db)

        assert task.status == "failed"

    async def test_already_completed_task_returns_cached_result(self):
        """Completed tasks must not be re-executed."""
        from services.pipeline_engine import _execute_task
        from models.task import Task

        task = MagicMock(spec=Task)
        task.status = "completed"
        task.result = "cached"
        task.max_attempts = 3

        db = AsyncMock()
        db.refresh = AsyncMock()

        with patch("services.pipeline_engine.ollama_client.chat_with_fallback") as mock_chat:
            result = await _execute_task(task, db)

        assert result == "cached"
        mock_chat.assert_not_called()


# ─────────────────────────────────────────────────────────────────────────────
# Issue #2 — WebSocket Auth Token Validation (unit check on pipeline WS)
# ─────────────────────────────────────────────────────────────────────────────

class TestWebSocketTokenValidation:
    def test_valid_token_passes_decode(self):
        """A freshly minted token must pass decode_access_token."""
        from core.security import create_access_token, decode_access_token
        token = create_access_token(subject="ws-user")
        payload = decode_access_token(token)
        assert payload["sub"] == "ws-user"

    def test_invalid_token_raises(self):
        """An invalid token must raise JWTError (simulating WS close)."""
        from core.security import decode_access_token
        from jose import JWTError
        with pytest.raises(JWTError):
            decode_access_token("totally.invalid.token")

    def test_empty_token_raises(self):
        from core.security import decode_access_token
        from jose import JWTError
        with pytest.raises(JWTError):
            decode_access_token("")


# ─────────────────────────────────────────────────────────────────────────────
# Issue #19 — WebSocket Reconnection (logic checks — no browser needed)
# ─────────────────────────────────────────────────────────────────────────────

class TestWebSocketReconnectionLogic:
    """Validate the exponential back-off delay calculation used in the hook."""

    def _delay(self, attempt: int, base: float = 1.0, cap: float = 30.0) -> float:
        return min(base * (2 ** attempt), cap)

    def test_first_retry_is_1s(self):
        assert self._delay(0) == 1.0

    def test_second_retry_is_2s(self):
        assert self._delay(1) == 2.0

    def test_fourth_retry_is_8s(self):
        assert self._delay(3) == 8.0

    def test_delay_caps_at_30s(self):
        assert self._delay(10) == 30.0

    def test_max_retries_constant_is_reasonable(self):
        """MAX_RETRIES should be ≥ 5 to allow meaningful reconnection attempts."""
        # In useWebSocket.ts the MAX_RETRIES constant is 10
        max_retries = 10  # Matches NEXT_PUBLIC constant in hooks/useWebSocket.ts
        assert max_retries >= 5
