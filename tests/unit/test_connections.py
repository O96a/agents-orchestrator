"""
tests/unit/test_connections.py — Unit tests for Redis, Docker SDK, and DB connections.
Task 1.16
"""

import pytest


class TestRedisClient:
    """Test Redis client module structure (no live connection needed)."""

    def test_redis_module_importable(self):
        from core import redis_client
        assert hasattr(redis_client, "get_redis")
        assert hasattr(redis_client, "ping")
        assert hasattr(redis_client, "publish")

    def test_ping_function_is_async(self):
        import asyncio
        from core.redis_client import ping
        assert asyncio.iscoroutinefunction(ping)


class TestDockerClient:
    """Test Docker client module structure (no live daemon needed)."""

    def test_docker_module_importable(self):
        from core import docker_client
        assert hasattr(docker_client, "get_docker")
        assert hasattr(docker_client, "ping")
        assert hasattr(docker_client, "list_containers")

    def test_ping_returns_bool_on_failure(self):
        """When Docker isn't available, ping() should return False not raise."""
        from unittest.mock import patch
        from docker.errors import DockerException
        from core.docker_client import ping

        with patch("core.docker_client.get_docker") as mock_get:
            mock_get.return_value.ping.side_effect = DockerException("not available")
            result = ping()
        assert result is False


class TestDatabaseModule:
    """Test database module structure."""

    def test_database_module_importable(self):
        from core import database
        assert hasattr(database, "engine")
        assert hasattr(database, "AsyncSessionLocal")
        assert hasattr(database, "Base")
        assert hasattr(database, "get_db")

    def test_base_has_metadata(self):
        from core.database import Base
        assert Base.metadata is not None


class TestModelsRegistered:
    """All 14+ tables should be registered on Base.metadata after import."""

    def test_all_tables_registered(self):
        import models  # noqa: F401 — triggers all model imports
        from core.database import Base

        table_names = set(Base.metadata.tables.keys())
        expected = {
            "users",
            "api_keys",
            "agents",
            "agent_versions",
            "pipelines",
            "pipeline_templates",
            "tasks",
            "events",
            "agent_metrics",
            "schedules",
            "messages",
            "orchestrator_sessions",
            "webhooks",
            "tool_plugins",
            "system_settings",
        }
        assert expected.issubset(table_names), (
            f"Missing tables: {expected - table_names}"
        )
