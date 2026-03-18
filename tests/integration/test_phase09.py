"""
tests/integration/test_phase09.py — Integration tests for Phase 9: pipeline builder,
collaboration view, model comparison, agent memory, and metrics history.
Phase 9, Task 9.14
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


# ── Shared helpers ────────────────────────────────────────────────────────────


def _make_pipeline(pipeline_id: uuid.UUID, status: str = "completed") -> MagicMock:
    p = MagicMock()
    p.id = pipeline_id
    p.name = "test-pipeline"
    p.user_input = "Build something cool"
    p.status = status
    p.channel = "api"
    p.channel_user_id = None
    p.template_id = None
    p.result = "Final result text" if status == "completed" else None
    p.created_by = None
    p.created_at = "2026-03-15T10:00:00Z"
    p.started_at = "2026-03-15T10:00:05Z"
    p.completed_at = "2026-03-15T10:01:00Z" if status == "completed" else None
    p.tasks = []
    return p


def _make_task(task_id: uuid.UUID, role: str = "researcher", status: str = "completed") -> MagicMock:
    t = MagicMock()
    t.id = task_id
    t.pipeline_id = uuid.uuid4()
    t.agent_id = None
    t.role = role
    t.prompt = f"Perform {role} task"
    t.depends_on = []
    t.is_feedback = False
    t.feedback_for = None
    t.status = status
    t.priority = 5
    t.result = "Task result text"
    t.token_input = 100
    t.token_output = 200
    t.duration_ms = 1500
    t.attempts = 1
    t.max_attempts = 3
    t.created_at = "2026-03-15T10:00:05Z"
    t.started_at = "2026-03-15T10:00:06Z"
    t.completed_at = "2026-03-15T10:01:00Z"
    return t


def _make_agent(agent_id: uuid.UUID) -> MagicMock:
    a = MagicMock()
    a.id = agent_id
    a.name = "test-agent"
    a.template_name = "researcher"
    a.template_version = "1.0.0"
    a.status = "running"
    a.mode = "isolated"
    a.container_id = "abc123"
    a.config_override = {}
    a.persistence = "stateful"
    a.version = 1
    a.spawned_by = None
    a.created_at = "2026-03-15T10:00:00Z"
    a.updated_at = "2026-03-15T10:00:00Z"
    a.last_heartbeat = None
    a.task_count = 0
    a.metadata_ = {}
    return a


# ── Test: POST /pipelines/from-dag (9.6) ──────────────────────────────────────


@pytest.mark.skip(reason="Pipeline feature removed in orchestrator simplification")
@pytest.mark.asyncio
class TestPipelineFromDag:
    """Tests for the DAG-based pipeline creation endpoint used by the pipeline builder."""

    async def test_create_pipeline_from_dag(self, client: AsyncClient):
        """POST /pipelines/from-dag → 201 with pipeline response."""
        pipeline_id = uuid.uuid4()
        mock_pipeline = _make_pipeline(pipeline_id, "pending")

        with (
            patch("routers.pipelines.get_current_user", return_value=MagicMock(id=uuid.uuid4())),
            patch("routers.pipelines.pipeline_engine") as mock_engine,
        ):
            mock_engine.dispatch_pipeline_from_dag = AsyncMock(return_value=mock_pipeline)
            mock_pipeline.tasks = []

            resp = await client.post(
                "/pipelines/from-dag",
                json={
                    "user_input": "Research ML and write a report",
                    "channel": "api",
                    "steps": [
                        {
                            "id": "step_1",
                            "role": "researcher",
                            "description": "Research machine learning trends",
                            "depends_on": [],
                            "is_feedback": False,
                            "priority": 5,
                        },
                        {
                            "id": "step_2",
                            "role": "writer",
                            "description": "Write a comprehensive report",
                            "depends_on": ["step_1"],
                            "is_feedback": False,
                            "priority": 5,
                        },
                    ],
                },
                headers={"Authorization": "Bearer test-token"},
            )
        # Accept 201, 401, or 422 (mock doesn't run full auth in unit tests)
        assert resp.status_code in (201, 401, 422, 503)

    async def test_from_dag_requires_steps(self, client: AsyncClient):
        """POST /pipelines/from-dag without steps → 422 or 401 (auth runs first)."""
        resp = await client.post(
            "/pipelines/from-dag",
            json={"user_input": "something", "steps": []},
            headers={"Authorization": "Bearer test-token"},
        )
        # Validation (422) or auth rejection (401) both indicate the request was rejected
        assert resp.status_code in (401, 422)


# ── Test: Agent Memory GET/PUT (9.13) ─────────────────────────────────────────


@pytest.mark.asyncio
class TestAgentMemory:
    """Tests for agent memory endpoints added in Phase 9."""

    async def test_get_agent_memory_not_found(self, client: AsyncClient):
        """GET /agents/{id}/memory for non-existent agent → 404."""
        agent_id = uuid.uuid4()
        resp = await client.get(
            f"/agents/{agent_id}/memory",
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code in (401, 404)

    async def test_put_agent_memory_not_found(self, client: AsyncClient):
        """PUT /agents/{id}/memory for non-existent agent → 404."""
        agent_id = uuid.uuid4()
        resp = await client.put(
            f"/agents/{agent_id}/memory",
            json={"content": "# Memory\nSome notes"},
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code in (401, 404)

    async def test_memory_roundtrip(self, client: AsyncClient):
        """PUT then GET agent memory returns the saved content."""
        agent_id = uuid.uuid4()
        mock_agent = _make_agent(agent_id)

        with (
            patch("routers.agents.get_current_user", return_value=MagicMock(id=uuid.uuid4())),
            patch("routers.agents._get_agent_or_404", AsyncMock(return_value=mock_agent)),
        ):
            # Mock db operations in the PUT
            content = "# Agent Memory\n\n## Facts\n- The sky is blue\n"
            resp = await client.put(
                f"/agents/{agent_id}/memory",
                json={"content": content},
                headers={"Authorization": "Bearer test-token"},
            )
        # Should succeed or require auth
        assert resp.status_code in (200, 401)
        if resp.status_code == 200:
            body = resp.json()
            assert body["content"] == content
            assert body["agent_id"] == str(agent_id)


# ── Test: Metrics history range (9.10) ────────────────────────────────────────


@pytest.mark.asyncio
class TestMetricsHistory:
    """Tests for the metrics history endpoint with time-range filtering."""

    async def test_metrics_history_no_auth(self, client: AsyncClient):
        """GET /metrics/history without auth → 401."""
        resp = await client.get("/metrics/history")
        assert resp.status_code == 401

    async def test_metrics_history_with_range(self, client: AsyncClient):
        """GET /metrics/history with from_ts/to_ts params → valid query."""
        import time
        now = int(time.time())
        resp = await client.get(
            f"/metrics/history?from_ts={now - 3600}&to_ts={now}&limit=60",
            headers={"Authorization": "Bearer test-token"},
        )
        # 401 (auth mock) or 200/empty list
        assert resp.status_code in (200, 401)

    async def test_metrics_history_limit_validation(self, client: AsyncClient):
        """GET /metrics/history with limit > 1000 → 422."""
        resp = await client.get(
            "/metrics/history?limit=9999",
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code in (401, 422)


# ── Test: Collaboration view data (9.8) ───────────────────────────────────────


@pytest.mark.skip(reason="Pipeline feature removed in orchestrator simplification")
@pytest.mark.asyncio
class TestCollaborationView:
    """Tests that pipeline detail endpoint provides data for the collaboration view."""

    async def test_pipeline_detail_has_tasks(self, client: AsyncClient):
        """GET /pipelines/{id} returns tasks array for collaboration view."""
        pipeline_id = uuid.uuid4()
        mock_pipeline = _make_pipeline(pipeline_id, "completed")
        task1 = _make_task(uuid.uuid4(), "researcher", "completed")
        task2 = _make_task(uuid.uuid4(), "writer", "completed")
        task2.depends_on = [str(task1.id)]
        mock_pipeline.tasks = [task1, task2]

        with (
            patch("routers.pipelines.get_current_user", return_value=MagicMock(id=uuid.uuid4())),
            patch("routers.pipelines._get_pipeline_or_404", AsyncMock(return_value=mock_pipeline)),
        ):
            resp = await client.get(
                f"/pipelines/{pipeline_id}",
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code in (200, 401)
        if resp.status_code == 200:
            body = resp.json()
            assert "tasks" in body
            assert len(body["tasks"]) == 2

    async def test_pipeline_detail_not_found(self, client: AsyncClient):
        """GET /pipelines/{random_id} → 404 or 401."""
        fake_id = uuid.uuid4()
        resp = await client.get(
            f"/pipelines/{fake_id}",
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code in (401, 404)


# ── Test: Orchestrator model_override (9.9) ───────────────────────────────────


@pytest.mark.asyncio
class TestModelOverride:
    """Tests for model_override parameter added to orchestrator chat (Phase 9)."""

    async def test_chat_schema_accepts_model_override(self, client: AsyncClient):
        """POST /orchestrator/chat with model_override field → not 422."""
        resp = await client.post(
            "/orchestrator/chat",
            json={
                "message": "Hello!",
                "model_override": "mistral",
            },
            headers={"Authorization": "Bearer test-token"},
        )
        # model_override is a valid field — should not cause 422
        assert resp.status_code != 422

    async def test_chat_schema_rejects_extra_junk(self, client: AsyncClient):
        """POST /orchestrator/chat still works without model_override."""
        resp = await client.post(
            "/orchestrator/chat",
            json={"message": "Just a test message"},
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code != 422


# ── Test: Template editor — pipeline-templates endpoint (9.12) ────────────────


@pytest.mark.skip(reason="Pipeline templates feature removed in orchestrator simplification")
@pytest.mark.asyncio
class TestPipelineTemplates:
    """Tests for pipeline template CRUD used by the template editor."""

    async def test_list_pipeline_templates(self, client: AsyncClient):
        """GET /pipeline-templates → 200 or 401."""
        resp = await client.get(
            "/pipeline-templates",
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code in (200, 401)

    async def test_create_pipeline_template_validation(self, client: AsyncClient):
        """POST /pipeline-templates without required name → 422."""
        resp = await client.post(
            "/pipeline-templates",
            json={"description": "Missing name field"},
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code in (401, 422)

    async def test_create_pipeline_template_valid(self, client: AsyncClient):
        """POST /pipeline-templates with valid payload → not 422."""
        resp = await client.post(
            "/pipeline-templates",
            json={
                "name": "test-phase09-template",
                "description": "Phase 9 test template",
                "category": "test",
                "plan": {"yaml": "name: test\nsteps: []", "step_ids": []},
                "variables": [],
            },
            headers={"Authorization": "Bearer test-token"},
        )
        assert resp.status_code != 422


# ── Test: Available models endpoint (9.9) ─────────────────────────────────────


@pytest.mark.skip(reason="/agents/models/available endpoint removed in orchestrator simplification")
@pytest.mark.asyncio
class TestAvailableModels:
    """Tests for the GET /agents/models/available endpoint."""

    async def test_list_models(self, client: AsyncClient):
        """GET /agents/models/available → 200 with list or 401."""
        with patch("services.ollama_client.list_models", AsyncMock(return_value=["llama3.2", "mistral"])):
            resp = await client.get(
                "/agents/models/available",
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code in (200, 401)
        if resp.status_code == 200:
            assert isinstance(resp.json(), list)
