"""
tests/unit/test_orchestrator.py — Unit tests for Phase 4: intent classification,
deployment flow, task decomposition, session persistence, model fallback.

Task 4.15
"""

from __future__ import annotations

import json
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ═══════════════════════════════════════════════════════════════════════════════
# 4.3 — Intent Classification
# ═══════════════════════════════════════════════════════════════════════════════


class TestIntentClassification:
    """Validate keyword-based and LLM-fallback intent classification."""

    @pytest.mark.asyncio
    async def test_deploy_keyword(self):
        from services.orchestrator import classify_intent
        from schemas.orchestrator import IntentType

        intent = await classify_intent("deploy 3 researcher agents")
        assert intent == IntentType.deploy

    @pytest.mark.asyncio
    async def test_spawn_keyword(self):
        from services.orchestrator import classify_intent
        from schemas.orchestrator import IntentType

        intent = await classify_intent("spawn a new writer agent")
        assert intent == IntentType.deploy

    @pytest.mark.asyncio
    async def test_task_keyword(self):
        from services.orchestrator import classify_intent
        from schemas.orchestrator import IntentType

        intent = await classify_intent("decompose this task into a pipeline")
        assert intent == IntentType.task

    @pytest.mark.asyncio
    async def test_manage_keyword_stop(self):
        from services.orchestrator import classify_intent
        from schemas.orchestrator import IntentType

        intent = await classify_intent("stop all paused agents")
        assert intent == IntentType.manage

    @pytest.mark.asyncio
    async def test_query_keyword(self):
        from services.orchestrator import classify_intent
        from schemas.orchestrator import IntentType

        intent = await classify_intent("show me all running agents")
        assert intent == IntentType.query

    @pytest.mark.asyncio
    async def test_settings_keyword(self):
        from services.orchestrator import classify_intent
        from schemas.orchestrator import IntentType

        intent = await classify_intent("configure system threshold for RAM")
        assert intent == IntentType.settings

    @pytest.mark.asyncio
    async def test_llm_fallback_on_ambiguous(self):
        """LLM path is used when keywords don't match; mock it returning 'deploy'."""
        from services.orchestrator import classify_intent
        from schemas.orchestrator import IntentType

        with patch(
            "services.orchestrator.ollama_client.chat_with_fallback",
            new=AsyncMock(return_value=("deploy", "llama3.2", False)),
        ):
            intent = await classify_intent("I need one of those AI things for writing")
        assert intent == IntentType.deploy

    @pytest.mark.asyncio
    async def test_llm_fallback_exception_returns_chat(self):
        """If LLM call throws, default intent is 'chat'."""
        from services.orchestrator import classify_intent
        from schemas.orchestrator import IntentType

        with patch(
            "services.orchestrator.ollama_client.chat_with_fallback",
            new=AsyncMock(side_effect=Exception("timeout")),
        ):
            intent = await classify_intent("hmm interesting question")
        assert intent == IntentType.chat


# ═══════════════════════════════════════════════════════════════════════════════
# 4.4 — Deployment Flow
# ═══════════════════════════════════════════════════════════════════════════════


class TestDeploymentFlow:
    """Validate deployment intent handler: resource check, recommendation, confirmation."""

    def _make_mock_db(self) -> AsyncMock:
        db = AsyncMock()
        db.execute = AsyncMock(
            return_value=MagicMock(
                scalar_one_or_none=MagicMock(return_value=None),
                scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))),
            )
        )
        db.commit = AsyncMock()
        return db

    @pytest.mark.asyncio
    async def test_no_template_asks_for_one(self):
        """When no template is recognised, orchestrator asks which one to use."""
        from services.orchestrator import _handle_deploy_intent

        db = self._make_mock_db()
        with patch(
            "services.orchestrator.ollama_client.chat_with_fallback",
            new=AsyncMock(return_value=('{"template": null, "count": 1, "mode": null}', "llama3.2", False)),
        ):
            with patch("services.orchestrator.template_registry.get_all", return_value=[]):
                text, ctx = await _handle_deploy_intent("launch something", {}, db)

        assert "which template" in text.lower() or "available" in text.lower()

    @pytest.mark.asyncio
    async def test_unknown_template_lists_available(self):
        """Requesting an unknown template name returns list of known templates."""
        from services.orchestrator import _handle_deploy_intent
        from schemas.template import AgentTemplate

        mock_template = MagicMock()
        mock_template.metadata.name = "researcher"
        mock_template.metadata.display_name = "Researcher"

        db = self._make_mock_db()
        with patch(
            "services.orchestrator.ollama_client.chat_with_fallback",
            new=AsyncMock(
                return_value=('{"template": "nonexistent", "count": 1, "mode": "isolated"}', "llama3.2", False)
            ),
        ):
            with patch("services.orchestrator.template_registry.get_by_name", return_value=None):
                with patch(
                    "services.orchestrator.template_registry.get_all",
                    return_value=[mock_template],
                ):
                    text, ctx = await _handle_deploy_intent("deploy nonexistent agent", {}, db)

        assert "not found" in text.lower() or "available" in text.lower()

    @pytest.mark.asyncio
    async def test_resource_guard_blocks_deployment(self):
        """If resource guard denies the request, orchestrator explains why."""
        from services.orchestrator import _handle_deploy_intent
        from services.resource_guard import GuardResult

        mock_template = MagicMock()
        mock_template.metadata.name = "researcher"
        mock_template.metadata.display_name = "Researcher"
        mock_capacity = MagicMock()
        mock_capacity.max_additional = 0

        db = self._make_mock_db()
        with patch(
            "services.orchestrator.ollama_client.chat_with_fallback",
            new=AsyncMock(
                return_value=('{"template": "researcher", "count": 5, "mode": "isolated"}', "llama3.2", False)
            ),
        ):
            with patch("services.orchestrator.template_registry.get_by_name", return_value=mock_template):
                with patch(
                    "services.orchestrator.resource_guard.pre_flight_check",
                    new=AsyncMock(
                        return_value=GuardResult(
                            allowed=False,
                            reason="Insufficient RAM",
                            detail={"free_ram_mb": 100, "required_ram_mb": 2560},
                        )
                    ),
                ):
                    with patch(
                        "services.orchestrator.resource_guard.compute_capacity",
                        new=AsyncMock(return_value=mock_capacity),
                    ):
                        with patch("services.orchestrator.resource_guard._template_ram_mb", return_value=512):
                            text, ctx = await _handle_deploy_intent(
                                "deploy 5 researchers", {}, db
                            )

        assert "cannot deploy" in text.lower() or "insufficient" in text.lower()

    @pytest.mark.asyncio
    async def test_successful_recommendation_sets_pending_context(self):
        """A resource-allowed deploy request sets pending_deploy in context."""
        from services.orchestrator import _handle_deploy_intent
        from services.resource_guard import GuardResult

        mock_template = MagicMock()
        mock_template.metadata.name = "writer"
        mock_template.metadata.display_name = "Writer"
        mock_capacity = MagicMock()
        mock_capacity.max_additional = 5

        db = self._make_mock_db()
        with patch(
            "services.orchestrator.ollama_client.chat_with_fallback",
            new=AsyncMock(
                return_value=('{"template": "writer", "count": 1, "mode": "isolated"}', "llama3.2", False)
            ),
        ):
            with patch("services.orchestrator.template_registry.get_by_name", return_value=mock_template):
                with patch(
                    "services.orchestrator.resource_guard.pre_flight_check",
                    new=AsyncMock(return_value=GuardResult(allowed=True)),
                ):
                    with patch(
                        "services.orchestrator.resource_guard.compute_capacity",
                        new=AsyncMock(return_value=mock_capacity),
                    ):
                        with patch("services.orchestrator.resource_guard._template_ram_mb", return_value=256):
                            text, ctx = await _handle_deploy_intent(
                                "deploy a writer agent", {}, db
                            )

        assert "pending_deploy" in ctx
        assert ctx["pending_deploy"]["template"] == "writer"
        assert "confirm" in text.lower()


# ═══════════════════════════════════════════════════════════════════════════════
# 4.5 — Task Decomposition
# ═══════════════════════════════════════════════════════════════════════════════


class TestTaskDecomposition:
    """Validate JSON pipeline plan generation and cycle detection."""

    _VALID_PLAN = json.dumps({
        "pipeline_name": "Market Research",
        "description": "Research and write a market report",
        "steps": [
            {"id": "step_1", "role": "researcher", "description": "Gather data", "inputs": [], "outputs": ["data"]},
            {"id": "step_2", "role": "analyst", "description": "Analyse data", "inputs": ["step_1"], "outputs": ["analysis"]},
            {"id": "step_3", "role": "writer", "description": "Write report", "inputs": ["step_2"], "outputs": ["report"]},
        ],
    })

    @pytest.mark.asyncio
    async def test_valid_plan_parsed(self):
        from services.orchestrator import decompose_task
        from schemas.orchestrator import TaskPlan

        mock_template = MagicMock()
        mock_template.metadata.name = "researcher"

        with patch(
            "services.orchestrator.ollama_client.chat_with_fallback",
            new=AsyncMock(return_value=(self._VALID_PLAN, "llama3.2", False)),
        ):
            with patch("services.orchestrator.template_registry.get_all", return_value=[mock_template]):
                plan = await decompose_task("Write a market analysis on AI trends")

        assert plan is not None
        assert plan.pipeline_name == "Market Research"
        assert len(plan.steps) == 3

    @pytest.mark.asyncio
    async def test_cycle_detected(self):
        """Pipeline with a cycle should fail _validate_pipeline."""
        from services.orchestrator import _validate_pipeline
        from schemas.orchestrator import TaskPlan, PipelineStep

        plan = TaskPlan(
            pipeline_name="cyclic",
            description="bad",
            steps=[
                PipelineStep(id="a", role="researcher", description="a", inputs=["b"]),
                PipelineStep(id="b", role="writer", description="b", inputs=["a"]),
            ],
        )
        with pytest.raises(ValueError, match="Cycle"):
            _validate_pipeline(plan)

    @pytest.mark.asyncio
    async def test_unknown_dependency_raises(self):
        """Reference to a non-existent step id should raise."""
        from services.orchestrator import _validate_pipeline
        from schemas.orchestrator import TaskPlan, PipelineStep

        plan = TaskPlan(
            pipeline_name="bad",
            description="bad",
            steps=[
                PipelineStep(id="step_1", role="researcher", description="a", inputs=["missing_id"]),
            ],
        )
        with pytest.raises(ValueError, match="unknown step"):
            _validate_pipeline(plan)

    @pytest.mark.asyncio
    async def test_llm_returns_no_json_returns_none(self):
        """If LLM response has no JSON block, decompose_task returns None."""
        from services.orchestrator import decompose_task

        with patch(
            "services.orchestrator.ollama_client.chat_with_fallback",
            new=AsyncMock(return_value=("Sorry, I cannot help with that.", "llama3.2", False)),
        ):
            with patch("services.orchestrator.template_registry.get_all", return_value=[]):
                plan = await decompose_task("do something vague")

        assert plan is None


# ═══════════════════════════════════════════════════════════════════════════════
# 4.8 — Session Persistence
# ═══════════════════════════════════════════════════════════════════════════════


class TestSessionPersistence:
    """Validate Redis fast-path and PostgreSQL session persistence."""

    def _make_mock_db(self, session_obj=None) -> AsyncMock:
        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none = MagicMock(return_value=session_obj)
        mock_result.scalars = MagicMock(
            return_value=MagicMock(all=MagicMock(return_value=[session_obj] if session_obj else []))
        )
        db.execute = AsyncMock(return_value=mock_result)
        db.commit = AsyncMock()
        db.add = MagicMock()
        db.delete = AsyncMock()
        db.refresh = AsyncMock()
        return db

    @pytest.mark.asyncio
    async def test_create_session_seeds_redis(self):
        """create_session should persist to Redis after committing to PostgreSQL."""
        from services.orchestrator import create_session

        user_id = uuid.uuid4()
        mock_session = MagicMock()
        mock_session.id = uuid.uuid4()
        mock_session.title = "Test"
        mock_session.messages = []
        mock_session.context = {}

        db = self._make_mock_db()

        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock()

        with patch("services.orchestrator.get_redis", new=AsyncMock(return_value=mock_redis)):
            # After refresh, the session object is returned from db
            db.refresh = AsyncMock(side_effect=lambda s: setattr(s, "id", mock_session.id) or None)
            session = await create_session(db, user_id, title="Test Session")

        db.add.assert_called_once()
        db.commit.assert_called_once()
        mock_redis.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_load_session_from_redis_hit(self):
        """_load_session_from_redis should return parsed JSON on cache hit."""
        from services.orchestrator import _load_session_from_redis

        session_id = uuid.uuid4()
        cached = json.dumps({"messages": [{"role": "user", "content": "hi"}], "context": {}})
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=cached)

        with patch("services.orchestrator.get_redis", new=AsyncMock(return_value=mock_redis)):
            data = await _load_session_from_redis(session_id)

        assert data is not None
        assert len(data["messages"]) == 1

    @pytest.mark.asyncio
    async def test_load_session_redis_miss_returns_none(self):
        """_load_session_from_redis returns None on cache miss."""
        from services.orchestrator import _load_session_from_redis

        session_id = uuid.uuid4()
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)

        with patch("services.orchestrator.get_redis", new=AsyncMock(return_value=mock_redis)):
            data = await _load_session_from_redis(session_id)

        assert data is None

    @pytest.mark.asyncio
    async def test_delete_session_removes_from_redis(self):
        """delete_session should call redis.delete for the session key."""
        from services.orchestrator import delete_session

        session_id = uuid.uuid4()
        user_id = uuid.uuid4()
        mock_session = MagicMock()
        mock_session.id = session_id
        mock_session.user_id = user_id

        db = self._make_mock_db(session_obj=mock_session)
        mock_redis = AsyncMock()
        mock_redis.delete = AsyncMock()

        with patch("services.orchestrator.get_redis", new=AsyncMock(return_value=mock_redis)):
            result = await delete_session(db, session_id, user_id)

        assert result is True
        mock_redis.delete.assert_called_once()

    @pytest.mark.asyncio
    async def test_delete_nonexistent_session_returns_false(self):
        """delete_session returns False when the session doesn't exist."""
        from services.orchestrator import delete_session

        db = self._make_mock_db(session_obj=None)
        result = await delete_session(db, uuid.uuid4(), uuid.uuid4())
        assert result is False


# ═══════════════════════════════════════════════════════════════════════════════
# 4.7 — Model Fallback
# ═══════════════════════════════════════════════════════════════════════════════


class TestModelFallback:
    """Validate primary → fallback model retry on failure."""

    @pytest.mark.asyncio
    async def test_primary_success_no_fallback(self):
        """When primary model succeeds, used_fallback is False."""
        import httpx
        from services import ollama_client

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json = MagicMock(return_value={"message": {"content": "hello"}})

        with patch.object(ollama_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_get_client.return_value = mock_client

            text, model, fallback = await ollama_client.chat_with_fallback(
                [{"role": "user", "content": "hi"}]
            )

        assert text == "hello"
        assert fallback is False

    @pytest.mark.asyncio
    async def test_primary_fail_triggers_fallback(self):
        """When primary model raises, fallback model is used and used_fallback=True."""
        from services import ollama_client
        from core.config import settings

        primary_mock = AsyncMock(side_effect=Exception("connection refused"))
        fallback_response = MagicMock()
        fallback_response.raise_for_status = MagicMock()
        fallback_response.json = MagicMock(return_value={"message": {"content": "fallback text"}})

        call_count = 0

        async def mock_post(path, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("primary failed")
            return fallback_response

        with patch.object(ollama_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_client.post = AsyncMock(side_effect=mock_post)
            mock_get_client.return_value = mock_client

            text, model, fallback = await ollama_client.chat_with_fallback(
                [{"role": "user", "content": "hi"}]
            )

        assert fallback is True
        assert text == "fallback text"
        assert model == settings.ollama_fallback_model

    @pytest.mark.asyncio
    async def test_both_models_fail_raises(self):
        """When both primary and fallback fail, the exception propagates."""
        from services import ollama_client

        with patch.object(ollama_client, "_get_client") as mock_get_client:
            mock_client = AsyncMock()
            mock_client.post = AsyncMock(side_effect=Exception("all failed"))
            mock_get_client.return_value = mock_client

            with pytest.raises(Exception):
                await ollama_client.chat_with_fallback([{"role": "user", "content": "hi"}])


# ═══════════════════════════════════════════════════════════════════════════════
# 4.6 — Agent Selection
# ═══════════════════════════════════════════════════════════════════════════════


class TestAgentSelection:
    """Validate role-to-running-agent matching."""

    @pytest.mark.asyncio
    async def test_matching_agents_returned(self):
        from services.orchestrator import select_agents_for_roles

        agent_id = uuid.uuid4()
        mock_agent = MagicMock()
        mock_agent.id = agent_id
        mock_agent.template_name = "researcher"
        mock_agent.status = "running"

        db = AsyncMock()
        db.execute = AsyncMock(
            return_value=MagicMock(
                scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[mock_agent])))
            )
        )

        role_map = await select_agents_for_roles(["researcher", "writer"], db)

        assert len(role_map["researcher"]) == 1
        assert str(agent_id) in role_map["researcher"]
        assert role_map["writer"] == []

    @pytest.mark.asyncio
    async def test_no_running_agents_returns_empty_lists(self):
        from services.orchestrator import select_agents_for_roles

        db = AsyncMock()
        db.execute = AsyncMock(
            return_value=MagicMock(
                scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
            )
        )

        role_map = await select_agents_for_roles(["researcher", "analyst"], db)

        assert role_map["researcher"] == []
        assert role_map["analyst"] == []


# ═══════════════════════════════════════════════════════════════════════════════
# 4.9 — Context Awareness
# ═══════════════════════════════════════════════════════════════════════════════


class TestContextAwareness:
    """Validate context summary generation."""

    def test_empty_context_returns_empty_string(self):
        from services.orchestrator import _build_context_summary

        summary = _build_context_summary({})
        assert summary == ""

    def test_deployed_agents_in_summary(self):
        from services.orchestrator import _build_context_summary

        ctx = {"deployed_agents": ["2× researcher (id:abc)", "1× writer (id:xyz)"]}
        summary = _build_context_summary(ctx)
        assert "researcher" in summary
        assert "deployed" in summary.lower()

    def test_pending_deploy_in_summary(self):
        from services.orchestrator import _build_context_summary

        ctx = {"pending_deploy": {"count": 3, "template": "analyst", "mode": "isolated"}}
        summary = _build_context_summary(ctx)
        assert "analyst" in summary
        assert "confirmation" in summary.lower() or "awaiting" in summary.lower()

    def test_pipeline_in_summary(self):
        from services.orchestrator import _build_context_summary

        ctx = {"last_pipeline": {"pipeline_name": "AI Research Pipeline"}}
        summary = _build_context_summary(ctx)
        assert "AI Research Pipeline" in summary
