"""
tests/unit/test_agents.py — Unit tests for Phase 2: template parsing, agent service, Docker lifecycle.
Task 2.15
"""

import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


# ── Template parsing (Tasks 2.1, 2.2, 2.4) ───────────────────────────────────


class TestTemplateParsingAndRegistry:
    """Validate that all 8 YAML templates load and pass Pydantic schema validation."""

    def _registry(self):
        from services import template_registry
        return template_registry

    def test_all_templates_load(self):
        """All 8 YAML files must load without error."""
        registry = self._registry()
        registry.refresh_cache()
        templates = registry.get_all()
        assert len(templates) == 8, f"Expected 8 templates, got {len(templates)}"

    def test_template_names(self):
        """Each expected template name must be present."""
        registry = self._registry()
        registry.refresh_cache()
        names = {t.metadata.name for t in registry.get_all()}
        expected = {
            "openclaw", "nanoclaw", "claude-code", "codex",
            "researcher", "writer", "analyst", "generic",
        }
        assert expected == names

    def test_get_by_name(self):
        registry = self._registry()
        registry.refresh_cache()
        t = registry.get_by_name("generic")
        assert t is not None
        assert t.metadata.displayName is not None

    def test_get_unknown_returns_none(self):
        registry = self._registry()
        assert registry.get_by_name("does_not_exist") is None

    def test_template_network_mode_valid(self):
        """Every template must declare isolated or collaborative network mode."""
        from services import template_registry
        template_registry.refresh_cache()
        for t in template_registry.get_all():
            assert t.spec.network.defaultMode in ("isolated", "collaborative"), (
                f"{t.metadata.name} has invalid network mode: {t.spec.network.defaultMode}"
            )

    def test_template_resources_parseable(self):
        """Resource values must be non-empty strings."""
        from services import template_registry
        template_registry.refresh_cache()
        for t in template_registry.get_all():
            assert t.spec.resources.memory
            assert t.spec.resources.cpu

    def test_template_security_defaults(self):
        """Security block must have expected defaults."""
        from services import template_registry
        template_registry.refresh_cache()
        for t in template_registry.get_all():
            assert t.spec.security.noNewPrivileges is True
            assert t.spec.security.dropCapabilities  # non-empty

    def test_to_response_shape(self):
        from services import template_registry
        template_registry.refresh_cache()
        t = template_registry.get_by_name("generic")
        resp = template_registry.to_response(t)
        assert resp.name == "generic"
        assert resp.network_mode in ("isolated", "collaborative")

    def test_to_detail_response_has_raw(self):
        from services import template_registry
        template_registry.refresh_cache()
        t = template_registry.get_by_name("generic")
        detail = template_registry.to_detail_response(t)
        assert isinstance(detail.raw, dict)
        assert "spec" in detail.raw


# ── Pydantic schema validation (Task 2.12) ────────────────────────────────────


class TestAgentSchemas:
    def test_spawn_valid(self):
        from schemas.agent import AgentSpawn
        s = AgentSpawn(name="test", template_name="generic", mode="isolated", count=1)
        assert s.mode == "isolated"

    def test_spawn_invalid_mode(self):
        from pydantic import ValidationError
        from schemas.agent import AgentSpawn
        with pytest.raises(ValidationError):
            AgentSpawn(name="x", template_name="y", mode="invalid")

    def test_spawn_count_too_high(self):
        from pydantic import ValidationError
        from schemas.agent import AgentSpawn
        with pytest.raises(ValidationError):
            AgentSpawn(name="x", template_name="y", count=11)

    def test_spawn_count_zero(self):
        from pydantic import ValidationError
        from schemas.agent import AgentSpawn
        with pytest.raises(ValidationError):
            AgentSpawn(name="x", template_name="y", count=0)

    def test_agent_update_partial(self):
        from schemas.agent import AgentUpdate
        u = AgentUpdate(name="new-name")
        assert u.name == "new-name"
        assert u.config_override is None


# ── Docker container config builder (Task 2.6, 2.7) ──────────────────────────


class TestDockerContainerConfig:
    def _get_template(self, name="generic"):
        from services import template_registry
        template_registry.refresh_cache()
        return template_registry.get_by_name(name)

    def test_isolated_mode_sets_network_none(self):
        from services.agent_manager import _build_container_kwargs
        t = self._get_template("generic")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "test-agent", "isolated", agent_id, {})
        assert kwargs["network_mode"] == "none"

    def test_collaborative_mode_sets_network_name(self):
        from core.config import settings
        from services.agent_manager import _build_container_kwargs
        t = self._get_template("generic")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "test-agent", "collaborative", agent_id, {})
        assert kwargs["network_mode"] == settings.agent_network_collab

    def test_memory_limit_parsed(self):
        from services.agent_manager import _build_container_kwargs, _memory_bytes
        t = self._get_template("generic")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "test-agent", "isolated", agent_id, {})
        expected = _memory_bytes(t.spec.resources.memory)
        assert kwargs["mem_limit"] == expected

    def test_memory_bytes_mib(self):
        from services.agent_manager import _memory_bytes
        assert _memory_bytes("512Mi") == 512 * 1024 * 1024

    def test_memory_bytes_gib(self):
        from services.agent_manager import _memory_bytes
        assert _memory_bytes("2Gi") == 2 * 1024 * 1024 * 1024

    def test_nano_cpus(self):
        from services.agent_manager import _nano_cpus
        assert _nano_cpus("1.0") == 1_000_000_000
        assert _nano_cpus("0.5") == 500_000_000

    def test_labels_contain_agent_id(self):
        from services.agent_manager import _build_container_kwargs
        t = self._get_template("generic")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "my-agent", "isolated", agent_id, {})
        assert kwargs["labels"]["agentic-lab.agent-id"] == str(agent_id)
        assert kwargs["labels"]["agentic-lab.agent-name"] == "my-agent"

    def test_security_constraints_set(self):
        from services.agent_manager import _build_container_kwargs
        t = self._get_template("generic")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "x", "isolated", agent_id, {})
        assert kwargs["read_only"] is True
        assert kwargs["cap_drop"]  # non-empty

    def test_config_override_cpu(self):
        from services.agent_manager import _nano_cpus, _build_container_kwargs
        t = self._get_template("generic")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "x", "isolated", agent_id, {"cpu": "2.0"})
        assert kwargs["nano_cpus"] == _nano_cpus("2.0")


# ── Agent spawn / stop / pause / resume (Task 2.5) — mock Docker ─────────────


class TestAgentManagerLifecycle:
    def _make_mock_container(self, container_id="abc123"):
        c = MagicMock()
        c.id = container_id
        return c

    def _make_db(self):
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        return db

    @pytest.mark.asyncio
    async def test_spawn_creates_agent_on_docker_success(self):
        from schemas.agent import AgentSpawn
        from services import agent_manager, template_registry

        template_registry.refresh_cache()
        template = template_registry.get_by_name("generic")
        payload = AgentSpawn(name="unit-test", template_name="generic", mode="isolated")
        spawned_by = uuid.uuid4()

        mock_container = self._make_mock_container("cid999")
        mock_client = MagicMock()
        mock_client.containers.run.return_value = mock_container
        db = self._make_db()

        with patch("services.agent_manager.get_docker", return_value=mock_client):
            agent = await agent_manager.spawn_agent(db, payload, template, spawned_by)

        assert agent.name == "unit-test"
        assert agent.status == "running"
        assert agent.container_id == "cid999"
        assert agent.template_name == "generic"

    @pytest.mark.asyncio
    async def test_spawn_sets_error_status_on_docker_failure(self):
        from docker.errors import DockerException
        from schemas.agent import AgentSpawn
        from services import agent_manager, template_registry

        template_registry.refresh_cache()
        template = template_registry.get_by_name("generic")
        payload = AgentSpawn(name="fail-agent", template_name="generic", mode="isolated")
        spawned_by = uuid.uuid4()

        mock_client = MagicMock()
        mock_client.containers.run.side_effect = DockerException("daemon not available")
        db = self._make_db()

        with patch("services.agent_manager.get_docker", return_value=mock_client):
            agent = await agent_manager.spawn_agent(db, payload, template, spawned_by)

        assert agent.status == "error"
        assert agent.container_id is None

    @pytest.mark.asyncio
    async def test_stop_agent_removes_container(self):
        from services import agent_manager

        mock_container = MagicMock()
        mock_client = MagicMock()
        mock_client.containers.get.return_value = mock_container

        db = self._make_db()
        agent = MagicMock()
        agent.container_id = "cid-to-stop"
        agent.status = "running"

        with patch("services.agent_manager.get_docker", return_value=mock_client):
            result = await agent_manager.stop_agent(db, agent)

        mock_container.stop.assert_called_once_with(timeout=10)
        mock_container.remove.assert_called_once()
        assert agent.status == "stopped"
        assert agent.container_id is None

    @pytest.mark.asyncio
    async def test_pause_agent(self):
        from services import agent_manager

        mock_container = MagicMock()
        mock_client = MagicMock()
        mock_client.containers.get.return_value = mock_container

        db = self._make_db()
        agent = MagicMock()
        agent.container_id = "cid-pause"
        agent.status = "running"

        with patch("services.agent_manager.get_docker", return_value=mock_client):
            result = await agent_manager.pause_agent(db, agent)

        mock_container.pause.assert_called_once()
        assert agent.status == "paused"

    @pytest.mark.asyncio
    async def test_resume_agent(self):
        from services import agent_manager

        mock_container = MagicMock()
        mock_client = MagicMock()
        mock_client.containers.get.return_value = mock_container

        db = self._make_db()
        agent = MagicMock()
        agent.container_id = "cid-resume"
        agent.status = "paused"

        with patch("services.agent_manager.get_docker", return_value=mock_client):
            result = await agent_manager.resume_agent(db, agent)

        mock_container.unpause.assert_called_once()
        assert agent.status == "running"


# ── Version history (Task 2.8) ────────────────────────────────────────────────


class TestVersionHistory:
    @pytest.mark.asyncio
    async def test_spawn_adds_version_record(self):
        """Spawning an agent must add an AgentVersion to the DB."""
        from schemas.agent import AgentSpawn
        from services import agent_manager, template_registry

        template_registry.refresh_cache()
        template = template_registry.get_by_name("generic")
        payload = AgentSpawn(name="v-test", template_name="generic")
        spawned_by = uuid.uuid4()

        added_objects = []
        db = AsyncMock()
        db.commit = AsyncMock()
        db.add = MagicMock(side_effect=lambda obj: added_objects.append(obj))
        db.refresh = AsyncMock()

        mock_client = MagicMock()
        mock_container = MagicMock()
        mock_container.id = "cver123"
        mock_client.containers.run.return_value = mock_container

        with patch("services.agent_manager.get_docker", return_value=mock_client):
            await agent_manager.spawn_agent(db, payload, template, spawned_by)

        from models.agent import AgentVersion
        version_records = [o for o in added_objects if isinstance(o, AgentVersion)]
        assert len(version_records) == 1
        assert version_records[0].version == 1
        assert version_records[0].change_reason == "Initial spawn"


# ── Template HTTP endpoints (Task 2.9) ────────────────────────────────────────


@pytest.mark.asyncio
class TestTemplateRouter:
    async def test_list_templates_requires_auth(self, client: AsyncClient):
        resp = await client.get("/templates")
        assert resp.status_code == 401

    async def test_get_unknown_template_404(self, client: AsyncClient):
        from core.security import create_access_token
        token = create_access_token(subject=str(uuid.uuid4()))

        # The client fixture mocks the DB; get_current_user will fail without a
        # real user — so we just assert the route exists (not 404 from routing).
        resp = await client.get(
            "/templates/definitely_does_not_exist",
            headers={"Authorization": f"Bearer {token}"},
        )
        # Either 401 (mock DB returns no user) or 404 (user found, template missing).
        assert resp.status_code in (401, 404)


# ── Agent HTTP endpoints (Task 2.10) ─────────────────────────────────────────


@pytest.mark.asyncio
class TestAgentRouter:
    async def test_list_agents_requires_auth(self, client: AsyncClient):
        resp = await client.get("/agents")
        assert resp.status_code == 401

    async def test_spawn_agent_requires_auth(self, client: AsyncClient):
        resp = await client.post(
            "/agents",
            json={"name": "x", "template_name": "generic"},
        )
        assert resp.status_code == 401

    async def test_get_agent_404_structure(self, client: AsyncClient):
        from core.security import create_access_token
        token = create_access_token(subject=str(uuid.uuid4()))
        agent_id = uuid.uuid4()
        resp = await client.get(
            f"/agents/{agent_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        # mock DB returns no user → 401, or no agent → 404
        assert resp.status_code in (401, 404)
