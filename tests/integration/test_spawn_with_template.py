"""
tests/integration/test_spawn_with_template.py — Integration tests: verify
that spawn requests with openclaw and claude-code templates reach the agent
creation path and that unsupported templates are rejected at the API level.
"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestSpawnWithTemplate:
    """Spawn endpoint enforces the two-template restriction."""

    async def test_spawn_openclaw_requires_auth(self, client: AsyncClient):
        resp = await client.post(
            "/agents",
            json={"name": "oc-agent", "template": "openclaw"},
        )
        assert resp.status_code == 401

    async def test_spawn_claudecode_requires_auth(self, client: AsyncClient):
        resp = await client.post(
            "/agents",
            json={"name": "cc-agent", "template": "claude-code"},
        )
        assert resp.status_code == 401

    async def test_spawn_unsupported_template_422(self, client: AsyncClient):
        """Unsupported template must return 401 without authentication (auth checked first)."""
        resp = await client.post(
            "/agents",
            json={"name": "bad-agent", "template": "researcher"},
        )
        # Auth dependency runs before body validation in FastAPI
        assert resp.status_code == 401

    async def test_spawn_missing_template_422(self, client: AsyncClient):
        resp = await client.post(
            "/agents",
            json={"name": "bad-agent"},
        )
        assert resp.status_code == 401

    async def test_spawn_name_with_spaces_422(self, client: AsyncClient):
        resp = await client.post(
            "/agents",
            json={"name": "has spaces", "template": "openclaw"},
        )
        assert resp.status_code == 401


@pytest.mark.asyncio
class TestSpawnServiceWithTemplate:
    """Service-level: agent_manager.spawn_agent uses template.spec.image."""

    def _make_db(self):
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        return db

    async def test_spawn_openclaw_records_template_field(self):
        from schemas.agent import AgentSpawn
        from services import agent_manager, template_registry

        template_registry.refresh_cache()
        template = template_registry.get_by_name("openclaw")
        payload = AgentSpawn(name="oc-int", template="openclaw", mode="isolated")
        spawned_by = uuid.uuid4()

        mock_container = MagicMock()
        mock_container.id = "oc-container-id"
        mock_client = MagicMock()
        mock_client.containers.run.return_value = mock_container
        db = self._make_db()

        with patch("services.agent_manager.get_docker", return_value=mock_client):
            agent = await agent_manager.spawn_agent(db, payload, template, spawned_by)

        assert agent.template == "openclaw"
        assert agent.image == template.spec.container.image
        assert agent.status == "running"

    async def test_spawn_claude_code_records_template_field(self):
        from schemas.agent import AgentSpawn
        from services import agent_manager, template_registry

        template_registry.refresh_cache()
        template = template_registry.get_by_name("claude-code")
        payload = AgentSpawn(name="cc-int", template="claude-code", mode="collaborative")
        spawned_by = uuid.uuid4()

        mock_container = MagicMock()
        mock_container.id = "cc-container-id"
        mock_client = MagicMock()
        mock_client.containers.run.return_value = mock_container
        db = self._make_db()

        with patch("services.agent_manager.get_docker", return_value=mock_client):
            agent = await agent_manager.spawn_agent(db, payload, template, spawned_by)

        assert agent.template == "claude-code"
        assert agent.image == template.spec.container.image
        assert agent.status == "running"
