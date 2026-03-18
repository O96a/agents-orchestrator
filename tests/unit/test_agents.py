"""
tests/unit/test_agents.py — Unit tests for simplified orchestrator: template
parsing, agent service, Docker lifecycle.
"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


# ── Template parsing ──────────────────────────────────────────────────────────


class TestTemplateParsingAndRegistry:
    """Validate that YAML templates load and pass Pydantic schema validation."""

    def _registry(self):
        from services import template_registry
        return template_registry

    def test_all_templates_load(self):
        """YAML files must load without error."""
        registry = self._registry()
        registry.refresh_cache()
        templates = registry.get_all()
        assert len(templates) >= 2, f"Expected at least 2 templates, got {len(templates)}"

    def test_spawnable_templates_present(self):
        """openclaw and claude-code must be in the registry."""
        registry = self._registry()
        registry.refresh_cache()
        names = {t.metadata.name for t in registry.get_all()}
        assert "openclaw" in names
        assert "claude-code" in names

    def test_get_by_name(self):
        registry = self._registry()
        registry.refresh_cache()
        t = registry.get_by_name("openclaw")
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

    def test_to_response_shape(self):
        from services import template_registry
        template_registry.refresh_cache()
        t = template_registry.get_by_name("openclaw")
        resp = template_registry.to_response(t)
        assert resp.name == "openclaw"
        assert resp.network_mode in ("isolated", "collaborative")

    def test_to_detail_response_has_raw(self):
        from services import template_registry
        template_registry.refresh_cache()
        t = template_registry.get_by_name("openclaw")
        detail = template_registry.to_detail_response(t)
        assert isinstance(detail.raw, dict)
        assert "spec" in detail.raw


# ── Pydantic schema validation ────────────────────────────────────────────────


class TestAgentSchemas:
    def test_spawn_valid_openclaw(self):
        from schemas.agent import AgentSpawn
        s = AgentSpawn(name="test", template="openclaw", mode="isolated")
        assert s.mode == "isolated"
        assert s.template == "openclaw"

    def test_spawn_valid_claude_code(self):
        from schemas.agent import AgentSpawn
        s = AgentSpawn(name="test", template="claude-code")
        assert s.template == "claude-code"

    def test_spawn_unsupported_template_rejected(self):
        from pydantic import ValidationError
        from schemas.agent import AgentSpawn
        with pytest.raises(ValidationError):
            AgentSpawn(name="x", template="researcher")

    def test_spawn_invalid_mode(self):
        from pydantic import ValidationError
        from schemas.agent import AgentSpawn
        with pytest.raises(ValidationError):
            AgentSpawn(name="x", template="openclaw", mode="invalid")

    def test_spawn_name_with_spaces_rejected(self):
        from pydantic import ValidationError
        from schemas.agent import AgentSpawn
        with pytest.raises(ValidationError):
            AgentSpawn(name="has spaces", template="openclaw")


# ── Docker container config builder ──────────────────────────────────────────


class TestDockerContainerConfig:
    def _get_template(self, name="openclaw"):
        from services import template_registry
        template_registry.refresh_cache()
        return template_registry.get_by_name(name)

    def test_isolated_mode_sets_network_none(self):
        from services.agent_manager import _build_container_kwargs
        t = self._get_template("openclaw")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "test-agent", "isolated", agent_id, {})
        assert kwargs["network_mode"] == "none"

    def test_collaborative_mode_sets_network_name(self):
        from core.config import settings
        from services.agent_manager import _build_container_kwargs
        t = self._get_template("openclaw")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "test-agent", "collaborative", agent_id, {})
        assert kwargs["network_mode"] == settings.agent_network_collab

    def test_memory_limit_parsed(self):
        from services.agent_manager import _build_container_kwargs, _memory_bytes
        t = self._get_template("openclaw")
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
        t = self._get_template("openclaw")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "my-agent", "isolated", agent_id, {})
        assert kwargs["labels"]["agents-orchestrator.agent-id"] == str(agent_id)
        assert kwargs["labels"]["agents-orchestrator.agent-name"] == "my-agent"

    def test_security_constraints_set(self):
        from services.agent_manager import _build_container_kwargs
        t = self._get_template("openclaw")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "x", "isolated", agent_id, {})
        # cap_drop must be set (non-empty) regardless of readOnlyRootfs setting
        assert kwargs["cap_drop"]  # non-empty
        # read_only reflects the template's readOnlyRootfs setting
        assert isinstance(kwargs["read_only"], bool)

    def test_resource_override_cpu(self):
        from services.agent_manager import _nano_cpus, _build_container_kwargs
        t = self._get_template("openclaw")
        agent_id = uuid.uuid4()
        kwargs = _build_container_kwargs(t, "x", "isolated", agent_id, {"cpu": "2.0"})
        assert kwargs["nano_cpus"] == _nano_cpus("2.0")


# ── Agent spawn / stop (mock Docker) ─────────────────────────────────────────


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
        template = template_registry.get_by_name("openclaw")
        payload = AgentSpawn(name="unit-test", template="openclaw", mode="isolated")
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
        assert agent.template == "openclaw"

    @pytest.mark.asyncio
    async def test_spawn_sets_error_status_on_docker_failure(self):
        from docker.errors import DockerException
        from schemas.agent import AgentSpawn
        from services import agent_manager, template_registry

        template_registry.refresh_cache()
        template = template_registry.get_by_name("openclaw")
        payload = AgentSpawn(name="fail-agent", template="openclaw", mode="isolated")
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


# ── Template HTTP endpoints ───────────────────────────────────────────────────


@pytest.mark.asyncio
class TestTemplateRouter:
    async def test_list_templates_requires_auth(self, client: AsyncClient):
        resp = await client.get("/templates")
        assert resp.status_code == 401

    async def test_get_unknown_template_404(self, client: AsyncClient):
        from core.security import create_access_token
        token = create_access_token(subject=str(uuid.uuid4()))
        resp = await client.get(
            "/templates/definitely_does_not_exist",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code in (401, 404)


# ── Agent HTTP endpoints ──────────────────────────────────────────────────────


@pytest.mark.asyncio
class TestAgentRouter:
    async def test_list_agents_requires_auth(self, client: AsyncClient):
        resp = await client.get("/agents")
        assert resp.status_code == 401

    async def test_spawn_agent_requires_auth(self, client: AsyncClient):
        resp = await client.post(
            "/agents",
            json={"name": "xx", "template": "openclaw"},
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
        assert resp.status_code in (401, 404)
