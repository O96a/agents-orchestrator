"""
tests/unit/test_agent_core.py — Unit tests for Backend — Agent Core issues.

Issues tested:
  #1  Agent Versioning & Rollback Enhancement
  #5  Agent Memory & State Persistence
  #8  Agent Resource Quotas & Limits
  #15 Agent Template Validation & Schema
  #18 Agent Hot-Reload Without Restart
  #21 Agent Pause/Resume State Persistence
  #23 Agent Cloning/Duplication
  #34 Agent Status History & Metrics Retention
  #35 Agent Configuration Diff Viewer
"""

import pytest

# All features tested here (agent memory, versioning, quotas, pause/resume,
# cloning, hot-reload, status history, config diff) were removed in the
# simplification to a pure container orchestrator.
pytestmark = pytest.mark.skip(reason="Tests for removed features (agent memory, versioning, quotas, etc.)")

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest_asyncio
from httpx import AsyncClient


# ────────────────────────────────────────────────────────────────────────────────
# Issue #5 — Agent Memory Service
# ────────────────────────────────────────────────────────────────────────────────

class TestAgentMemoryService:
    """Unit tests for services/agent_memory.py"""

    def _make_db(self, existing: object = None, rowcount: int = 0):
        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = existing
        mock_result.rowcount = rowcount
        db.execute = AsyncMock(return_value=mock_result)
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        db.delete = AsyncMock()
        db.add = MagicMock()
        return db

    @pytest.mark.asyncio
    async def test_save_memory_creates_new_entry(self):
        from services.agent_memory import save_memory
        from models.agent import AgentMemory

        agent_id = uuid.uuid4()
        db = AsyncMock()
        # Simulate no existing record
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        db.execute = AsyncMock(return_value=mock_result)
        db.commit = AsyncMock()
        db.add = MagicMock()
        db.refresh = AsyncMock(side_effect=lambda m: None)

        await save_memory(db, agent_id, "prefs", {"theme": "dark"})

        db.add.assert_called_once()
        added_obj = db.add.call_args[0][0]
        assert isinstance(added_obj, AgentMemory)
        assert added_obj.key == "prefs"
        assert added_obj.value == {"theme": "dark"}
        db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_save_memory_updates_existing(self):
        from services.agent_memory import save_memory
        from models.agent import AgentMemory

        agent_id = uuid.uuid4()
        existing = AgentMemory(
            agent_id=agent_id, key="prefs", value={"theme": "light"}
        )
        db = self._make_db(existing=existing)
        await save_memory(db, agent_id, "prefs", {"theme": "dark"})
        assert existing.value == {"theme": "dark"}
        db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_load_memory_returns_none_for_expired(self):
        from services.agent_memory import load_memory
        from models.agent import AgentMemory

        agent_id = uuid.uuid4()
        expired = AgentMemory(
            agent_id=agent_id,
            key="old",
            value={},
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        db = self._make_db(existing=expired)
        result = await load_memory(db, agent_id, "old")
        assert result is None
        db.delete.assert_called_once()

    @pytest.mark.asyncio
    async def test_load_memory_returns_valid_entry(self):
        from services.agent_memory import load_memory
        from models.agent import AgentMemory

        agent_id = uuid.uuid4()
        entry = AgentMemory(
            agent_id=agent_id,
            key="facts",
            value={"answer": 42},
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        )
        db = self._make_db(existing=entry)
        result = await load_memory(db, agent_id, "facts")
        assert result is entry

    @pytest.mark.asyncio
    async def test_list_memories_filters_expired(self):
        from services.agent_memory import list_memories
        from models.agent import AgentMemory

        agent_id = uuid.uuid4()
        valid = AgentMemory(agent_id=agent_id, key="a", value={}, expires_at=None)
        expired = AgentMemory(
            agent_id=agent_id,
            key="b",
            value={},
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        )
        db = AsyncMock()
        mock_res = MagicMock()
        mock_res.scalars.return_value.all.return_value = [valid, expired]
        db.execute = AsyncMock(return_value=mock_res)

        result = await list_memories(db, agent_id)
        assert result == [valid]

    @pytest.mark.asyncio
    async def test_delete_memory_returns_true_when_exists(self):
        from services.agent_memory import delete_memory

        agent_id = uuid.uuid4()
        db = self._make_db(rowcount=1)
        # Simulate delete returning rowcount=1
        mock_result = MagicMock()
        mock_result.rowcount = 1
        db.execute = AsyncMock(return_value=mock_result)

        result = await delete_memory(db, agent_id, "key")
        assert result is True

    @pytest.mark.asyncio
    async def test_delete_memory_returns_false_when_missing(self):
        from services.agent_memory import delete_memory

        agent_id = uuid.uuid4()
        mock_result = MagicMock()
        mock_result.rowcount = 0
        db = AsyncMock()
        db.execute = AsyncMock(return_value=mock_result)
        db.commit = AsyncMock()

        result = await delete_memory(db, agent_id, "missing")
        assert result is False

    @pytest.mark.asyncio
    async def test_save_memory_with_ttl(self):
        from services.agent_memory import save_memory
        from models.agent import AgentMemory

        agent_id = uuid.uuid4()
        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        db.execute = AsyncMock(return_value=mock_result)
        db.commit = AsyncMock()
        db.add = MagicMock()
        db.refresh = AsyncMock(side_effect=lambda m: None)

        await save_memory(db, agent_id, "tmp", {}, ttl_days=7)

        added_obj = db.add.call_args[0][0]
        assert isinstance(added_obj, AgentMemory)
        assert added_obj.expires_at is not None
        future = datetime.now(timezone.utc) + timedelta(days=7)
        assert abs((added_obj.expires_at - future).total_seconds()) < 5

    @pytest.mark.asyncio
    async def test_purge_expired_returns_count(self):
        from services.agent_memory import purge_expired_memories

        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.rowcount = 3
        db.execute = AsyncMock(return_value=mock_result)
        db.commit = AsyncMock()

        count = await purge_expired_memories(db)
        assert count == 3


# ────────────────────────────────────────────────────────────────────────────────
# Issue #15 — Template Validation & Schema
# ────────────────────────────────────────────────────────────────────────────────

class TestTemplateValidator:
    """Unit tests for services/template_validator.py"""

    def _valid_template(self) -> dict:
        return {
            "apiVersion": "agents-orchestrator/v1",
            "kind": "AgentTemplate",
            "metadata": {"name": "test-agent", "version": "1.0.0"},
            "spec": {
                "container": {"image": "python:3.11-slim"},
                "resources": {"memory": "512Mi", "cpu": "0.5"},
                "security": {"runAsUser": 1000, "noNewPrivileges": True, "dropCapabilities": ["ALL"]},
            },
        }

    def test_valid_template_passes(self):
        from services.template_validator import validate_template
        validate_template(self._valid_template())  # Should not raise

    def test_missing_required_field_fails(self):
        from services.template_validator import TemplateValidationError, validate_template
        bad = self._valid_template()
        del bad["spec"]["container"]["image"]
        with pytest.raises(TemplateValidationError):
            validate_template(bad)

    def test_wrong_apiversion_fails(self):
        from services.template_validator import TemplateValidationError, validate_template
        bad = self._valid_template()
        bad["apiVersion"] = "wrong/v2"
        with pytest.raises(TemplateValidationError) as exc_info:
            validate_template(bad)
        assert exc_info.value.errors

    def test_invalid_name_pattern_fails(self):
        from services.template_validator import TemplateValidationError, validate_template
        bad = self._valid_template()
        bad["metadata"]["name"] = "UPPER_CASE_Invalid"
        with pytest.raises(TemplateValidationError):
            validate_template(bad)

    def test_missing_kind_fails(self):
        from services.template_validator import TemplateValidationError, validate_template
        bad = self._valid_template()
        del bad["kind"]
        with pytest.raises(TemplateValidationError):
            validate_template(bad)

    def test_validate_safe_returns_empty_on_valid(self):
        from services.template_validator import validate_template_safe
        errors = validate_template_safe(self._valid_template())
        assert errors == []

    def test_validate_safe_returns_errors_on_invalid(self):
        from services.template_validator import validate_template_safe
        bad = {"apiVersion": "agents-orchestrator/v1"}  # missing required fields
        errors = validate_template_safe(bad)
        assert len(errors) > 0

    def test_all_real_templates_pass_validation(self):
        """Issue #15: every shipped template in templates/agents/ must be valid."""
        import yaml
        from pathlib import Path
        from services.template_validator import validate_template

        template_dir = Path(__file__).parent.parent.parent / "templates" / "agents"
        for path in template_dir.glob("*.yaml"):
            raw = yaml.safe_load(path.read_text())
            errors = []
            try:
                validate_template(raw)
            except Exception as exc:
                errors = getattr(exc, "errors", [str(exc)])
            assert not errors, f"{path.name} failed: {errors}"


# ────────────────────────────────────────────────────────────────────────────────
# Issue #8 — Resource Quotas
# ────────────────────────────────────────────────────────────────────────────────

class TestAgentQuotas:
    """Unit tests for quotas via agent_manager.update_quotas."""

    @pytest.mark.asyncio
    async def test_update_quotas_merges_defaults(self):
        from services.agent_manager import update_quotas, _DEFAULT_QUOTAS
        from models.agent import Agent

        agent = Agent(id=uuid.uuid4(), name="bot", template_name="generic",
                      template_version="1.0", quotas={})
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()

        updated = await update_quotas(db, agent, {"max_memory_mb": 1024})
        assert updated.quotas["max_memory_mb"] == 1024
        # Defaults filled in
        assert "max_cpu_percent" in updated.quotas
        db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_update_quotas_overwrites_completely(self):
        from services.agent_manager import update_quotas
        from models.agent import Agent

        agent = Agent(id=uuid.uuid4(), name="bot", template_name="generic",
                      template_version="1.0", quotas={"max_cpu_percent": 50})
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()

        await update_quotas(db, agent, {"max_cpu_percent": 10, "max_memory_mb": 256})
        assert agent.quotas["max_cpu_percent"] == 10
        assert agent.quotas["max_memory_mb"] == 256


# ────────────────────────────────────────────────────────────────────────────────
# Issue #18 — Hot-Reload Config
# ────────────────────────────────────────────────────────────────────────────────

class TestHotReload:
    """Unit tests for agent_manager.hot_reload_config."""

    def _agent(self) -> "Agent":
        from models.agent import Agent
        return Agent(
            id=uuid.uuid4(), name="bot", template_name="generic",
            template_version="1.0", config_override={"rate_limit_rpm": 60},
            status="running",
        )

    @pytest.mark.asyncio
    async def test_hot_reloadable_fields_apply_without_restart(self):
        from services.agent_manager import hot_reload_config

        agent = self._agent()
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()

        with patch("core.redis_client.get_redis") as mock_get_redis:
            redis_mock = AsyncMock()
            mock_get_redis.return_value = redis_mock

            _, reloaded, reason = await hot_reload_config(
                db, agent, {"rate_limit_rpm": 200, "plugins": ["file_ops"]}
            )

        assert reloaded is True
        assert reason is None
        assert agent.config_override["rate_limit_rpm"] == 200
        assert agent.config_override["plugins"] == ["file_ops"]
        db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_non_hot_reloadable_field_requires_restart(self):
        from services.agent_manager import hot_reload_config

        agent = self._agent()
        db = AsyncMock()

        _, reloaded, reason = await hot_reload_config(db, agent, {"memory": "1Gi"})

        assert reloaded is False
        assert reason is not None
        assert "restart" in reason.lower()

    @pytest.mark.asyncio
    async def test_redis_publish_best_effort_on_failure(self):
        """Hot-reload should succeed even if Redis publish fails."""
        from services.agent_manager import hot_reload_config

        agent = self._agent()
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()

        with patch("core.redis_client.get_redis", side_effect=Exception("redis down")):
            _, reloaded, _ = await hot_reload_config(db, agent, {"rate_limit_rpm": 10})

        assert reloaded is True  # Redis failure is non-fatal


# ────────────────────────────────────────────────────────────────────────────────
# Issue #21 — Pause/Resume State Persistence
# ────────────────────────────────────────────────────────────────────────────────

class TestPauseStatesPersistence:
    """Unit tests for state serialization on pause."""

    @pytest.mark.asyncio
    async def test_pause_persists_state_snapshot(self):
        from services.agent_manager import pause_agent
        from models.agent import Agent

        agent = Agent(
            id=uuid.uuid4(), name="bot", template_name="generic",
            template_version="1.0", status="running", container_id="ctr-123",
        )
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        db.add = MagicMock()

        state_payload = {"current_step": 3, "progress": 0.6, "task_inputs": {"q": "hi"}}

        with patch("services.agent_manager._sync_pause"):
            with patch("asyncio.to_thread", new=AsyncMock()):
                await pause_agent(db, agent, state=state_payload)

        # db.add should be called with AgentState and AgentStatusHistory
        assert db.add.call_count >= 2  # AgentState + AgentStatusHistory

    @pytest.mark.asyncio
    async def test_pause_without_state_does_not_add_agent_state(self):
        from services.agent_manager import pause_agent
        from models.agent import Agent, AgentState

        agent = Agent(
            id=uuid.uuid4(), name="bot", template_name="generic",
            template_version="1.0", status="running", container_id=None,
        )
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        db.add = MagicMock()

        await pause_agent(db, agent, state=None)

        # Only AgentStatusHistory should be added
        added_types = [type(call.args[0]).__name__ for call in db.add.call_args_list]
        assert "AgentState" not in added_types

    @pytest.mark.asyncio
    async def test_get_latest_state_returns_most_recent(self):
        from services.agent_manager import get_latest_state
        from models.agent import AgentState

        agent_id = uuid.uuid4()
        saved = AgentState(agent_id=agent_id, state={"step": 5})
        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = saved
        db.execute = AsyncMock(return_value=mock_result)

        result = await get_latest_state(db, agent_id)
        assert result is saved


# ────────────────────────────────────────────────────────────────────────────────
# Issue #23 — Agent Cloning/Duplication
# ────────────────────────────────────────────────────────────────────────────────

class TestAgentCloning:
    """Unit tests for agent_manager.clone_agent."""

    def _make_source_agent(self) -> "Agent":
        from models.agent import Agent
        return Agent(
            id=uuid.uuid4(), name="original", template_name="generic",
            template_version="1.0", mode="isolated",
            config_override={"rate_limit_rpm": 60}, status="running",
        )

    def _make_template(self):
        import services.template_registry as reg
        reg.refresh_cache()
        t = reg.get_by_name("generic")
        return t

    @pytest.mark.asyncio
    async def test_clone_copies_config(self):
        from services.agent_manager import clone_agent

        source = self._make_source_agent()
        template = self._make_template()

        from models.agent import Agent
        cloned = Agent(
            id=uuid.uuid4(), name="clone-1", template_name="generic",
            template_version="1.0", mode="isolated",
            config_override={"rate_limit_rpm": 60}, status="running",
        )

        with patch("services.agent_manager.spawn_agent", new=AsyncMock(return_value=cloned)) as mock_spawn:
            db = AsyncMock()
            result = await clone_agent(db, source, template, "clone-1", uuid.uuid4())

        assert result is cloned
        mock_spawn.assert_called_once()
        call_payload = mock_spawn.call_args[0][1]  # AgentSpawn payload
        assert call_payload.config_override == source.config_override

    @pytest.mark.asyncio
    async def test_clone_with_memory_copies_entries(self):
        from services.agent_manager import clone_agent
        import services.agent_memory as mem_module

        source = self._make_source_agent()
        template = self._make_template()

        from models.agent import Agent, AgentMemory
        cloned = Agent(
            id=uuid.uuid4(), name="clone-mem", template_name="generic",
            template_version="1.0", mode="isolated",
            config_override={}, status="running",
        )
        mem_entry = AgentMemory(agent_id=source.id, key="prefs", value={"x": 1})

        db = AsyncMock()

        with patch("services.agent_manager.spawn_agent", new=AsyncMock(return_value=cloned)), \
             patch.object(mem_module, "list_memories", new=AsyncMock(return_value=[mem_entry])), \
             patch.object(mem_module, "save_memory", new=AsyncMock()) as mock_save:
            result = await clone_agent(
                db, source, template, "clone-mem", uuid.uuid4(), include_memory=True
            )

        mock_save.assert_called_once()
        saved_key = mock_save.call_args[0][2]  # key argument
        assert saved_key == "prefs"


# ────────────────────────────────────────────────────────────────────────────────
# Issue #34 — Agent Status History
# ────────────────────────────────────────────────────────────────────────────────

class TestStatusHistory:
    """Unit tests for status history recording."""

    @pytest.mark.asyncio
    async def test_stop_agent_records_status_change(self):
        from services.agent_manager import stop_agent
        from models.agent import Agent, AgentStatusHistory

        agent = Agent(
            id=uuid.uuid4(), name="bot", template_name="generic",
            template_version="1.0", status="running", container_id=None,
        )
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        db.add = MagicMock()

        await stop_agent(db, agent)

        added_types = [type(call.args[0]).__name__ for call in db.add.call_args_list]
        assert "AgentStatusHistory" in added_types

    @pytest.mark.asyncio
    async def test_resume_records_running_transition(self):
        from services.agent_manager import resume_agent
        from models.agent import Agent, AgentStatusHistory

        agent = Agent(
            id=uuid.uuid4(), name="bot", template_name="generic",
            template_version="1.0", status="paused", container_id=None,
        )
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        db.add = MagicMock()

        with patch("asyncio.to_thread", new=AsyncMock()):
            await resume_agent(db, agent)

        added_types = [type(call.args[0]).__name__ for call in db.add.call_args_list]
        assert "AgentStatusHistory" in added_types
        history_calls = [
            call.args[0] for call in db.add.call_args_list
            if isinstance(call.args[0], AgentStatusHistory)
        ]
        assert history_calls[0].to_status == "running"

    @pytest.mark.asyncio
    async def test_spawn_records_initial_status(self):
        from services.agent_manager import spawn_agent
        from models.agent import AgentStatusHistory
        from schemas.agent import AgentSpawn

        payload = AgentSpawn(name="test-bot", template_name="generic")
        import services.template_registry as reg
        reg.refresh_cache()
        template = reg.get_by_name("generic")

        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock(side_effect=lambda x: None)
        db.add = MagicMock()

        mock_container = MagicMock()
        mock_container.id = "ctr-abc"
        mock_docker = MagicMock()
        mock_docker.containers.run.return_value = mock_container

        with patch("services.agent_manager.get_docker", return_value=mock_docker):
            await spawn_agent(db, payload, template, uuid.uuid4())

        added_types = [type(call.args[0]).__name__ for call in db.add.call_args_list]
        assert "AgentStatusHistory" in added_types


# ────────────────────────────────────────────────────────────────────────────────
# Issue #1 — Enhanced Versioning (config_snapshot & changelog)
# ────────────────────────────────────────────────────────────────────────────────

class TestEnhancedVersioning:
    """Unit tests for enhanced version snapshots."""

    @pytest.mark.asyncio
    async def test_spawn_creates_version_with_snapshot(self):
        from services.agent_manager import spawn_agent
        from models.agent import AgentVersion
        from schemas.agent import AgentSpawn

        payload = AgentSpawn(name="v-agent", template_name="generic")
        import services.template_registry as reg
        reg.refresh_cache()
        template = reg.get_by_name("generic")

        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock(side_effect=lambda x: None)
        db.add = MagicMock()

        mock_container = MagicMock()
        mock_container.id = "ctr-xyz"
        mock_docker = MagicMock()
        mock_docker.containers.run.return_value = mock_container

        with patch("services.agent_manager.get_docker", return_value=mock_docker):
            await spawn_agent(db, payload, template, uuid.uuid4())

        version_calls = [
            call.args[0] for call in db.add.call_args_list
            if isinstance(call.args[0], AgentVersion)
        ]
        assert len(version_calls) == 1
        ver = version_calls[0]
        assert isinstance(ver.config_snapshot, dict)
        assert "template_name" in ver.config_snapshot
        assert ver.changelog == "Initial spawn"

    @pytest.mark.asyncio
    async def test_upgrade_creates_snapshot_with_created_by(self):
        from services.agent_manager import upgrade_agent
        from models.agent import Agent, AgentVersion
        from schemas.agent import AgentUpdate

        agent = Agent(
            id=uuid.uuid4(), name="v-agent", template_name="generic",
            template_version="1.0", version=1, status="running",
            config_override={"rate_limit_rpm": 60}, quotas={},
            container_id=None,
        )
        import services.template_registry as reg
        reg.refresh_cache()
        template = reg.get_by_name("generic")

        user_id = uuid.uuid4()
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock(side_effect=lambda x: None)
        db.add = MagicMock()

        with patch("asyncio.to_thread", new=AsyncMock(return_value="ctr-new")):
            await upgrade_agent(
                db, agent, template,
                AgentUpdate(change_reason="bump rate limit"),
                created_by=user_id,
            )

        version_calls = [
            call.args[0] for call in db.add.call_args_list
            if isinstance(call.args[0], AgentVersion)
        ]
        assert version_calls
        ver = version_calls[0]
        assert ver.created_by == user_id
        assert ver.changelog == "bump rate limit"
        assert "template_name" in ver.config_snapshot


# ────────────────────────────────────────────────────────────────────────────────
# Issue #35 — Config Diff Viewer
# ────────────────────────────────────────────────────────────────────────────────

class TestConfigDiff:
    """Unit tests for deepdiff-based config comparison."""

    def test_deepdiff_detects_changed_value(self):
        from deepdiff import DeepDiff
        import json
        c1 = {"rate_limit_rpm": 60, "plugins": ["file_ops"]}
        c2 = {"rate_limit_rpm": 120, "plugins": ["file_ops", "http_request"]}
        diff = DeepDiff(c1, c2, ignore_order=True)
        parsed = json.loads(diff.to_json())
        assert "values_changed" in parsed or "iterable_item_added" in parsed

    def test_deepdiff_empty_on_same_config(self):
        from deepdiff import DeepDiff
        c1 = {"rate_limit_rpm": 60}
        diff = DeepDiff(c1, c1, ignore_order=True)
        assert not diff  # Empty diff means no change

    def test_deepdiff_detects_removed_key(self):
        from deepdiff import DeepDiff
        import json
        c1 = {"a": 1, "b": 2}
        c2 = {"a": 1}
        diff = DeepDiff(c1, c2, ignore_order=True)
        parsed = json.loads(diff.to_json())
        assert "dictionary_item_removed" in parsed


# ────────────────────────────────────────────────────────────────────────────────
# API endpoint smoke-tests via HTTP client
# ────────────────────────────────────────────────────────────────────────────────

# ────────────────────────────────────────────────────────────────────────────────
# API endpoint smoke-tests via HTTP client
# ────────────────────────────────────────────────────────────────────────────────


@pytest_asyncio.fixture
async def auth_client():
    """Client fixture with mocked auth (get_current_user returns mock user)."""
    from core.database import get_db
    from core.dependencies import get_current_user
    from main import app
    from models.user import User as UserModel

    mock_user = MagicMock(spec=UserModel)
    mock_user.id = uuid.uuid4()
    mock_user.role = "admin"
    mock_user.status = "active"

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(
        return_value=MagicMock(
            scalar_one_or_none=MagicMock(return_value=None),
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))),
        )
    )
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()

    async def override_get_db():
        yield mock_db

    async def override_get_current_user():
        return mock_user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    with (
        patch("core.redis_client._redis", new=None),
        patch("core.docker_client._client", new=None),
    ):
        from httpx import ASGITransport, AsyncClient as _AsyncClient
        async with _AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac

    app.dependency_overrides.clear()


class TestAgentCoreEndpoints:
    """HTTP-level smoke tests for the new endpoints (uses mocked DB + auth)."""

    @pytest.mark.asyncio
    async def test_validate_template_endpoint_valid(self, auth_client: AsyncClient):
        payload = {
            "raw": {
                "apiVersion": "agents-orchestrator/v1",
                "kind": "AgentTemplate",
                "metadata": {"name": "my-agent", "version": "1.0.0"},
                "spec": {
                    "container": {"image": "python:3.11"},
                    "resources": {"memory": "256Mi", "cpu": "0.25"},
                    "security": {},
                },
            }
        }
        resp = await auth_client.post("/agents/validate-template", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert "valid" in data
        assert "errors" in data

    @pytest.mark.asyncio
    async def test_validate_template_endpoint_invalid(self, auth_client: AsyncClient):
        resp = await auth_client.post(
            "/agents/validate-template",
            json={"raw": {"apiVersion": "wrong"}},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is False
        assert len(data["errors"]) > 0

    @pytest.mark.asyncio
    async def test_quotas_endpoint_get_404(self, auth_client: AsyncClient):
        """GET /agents/{id}/quotas returns 404 for unknown agent."""
        agent_id = uuid.uuid4()
        resp = await auth_client.get(f"/agents/{agent_id}/quotas")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_hot_reload_returns_404_for_unknown(self, auth_client: AsyncClient):
        agent_id = uuid.uuid4()
        resp = await auth_client.patch(
            f"/agents/{agent_id}/config",
            json={"patch": {"rate_limit_rpm": 200}},
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_status_history_returns_404_for_unknown(self, auth_client: AsyncClient):
        agent_id = uuid.uuid4()
        resp = await auth_client.get(f"/agents/{agent_id}/status-history")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_memories_list_returns_404_for_unknown(self, auth_client: AsyncClient):
        agent_id = uuid.uuid4()
        resp = await auth_client.get(f"/agents/{agent_id}/memories")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_agent_state_returns_404_for_unknown(self, auth_client: AsyncClient):
        agent_id = uuid.uuid4()
        resp = await auth_client.get(f"/agents/{agent_id}/state")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_version_diff_returns_404_for_unknown_agent(self, auth_client: AsyncClient):
        agent_id = uuid.uuid4()
        resp = await auth_client.get(f"/agents/{agent_id}/versions/1/2/diff")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_validate_template_requires_auth(self, client: AsyncClient):
        """Validate-template endpoint requires auth."""
        resp = await client.post("/agents/validate-template", json={"raw": {}})
        assert resp.status_code == 401
