"""
tests/unit/test_metrics.py — Unit tests for Phase 3: metric collection, resource guard,
capacity calculations, Prometheus endpoint, and WebSocket authentication.
Task 3.16
"""

from __future__ import annotations

import time
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ── 3.4 Metric Frame Schema ────────────────────────────────────────────────────


class TestMetricFrameSchema:
    """Validate MetricFrame and sub-schema Pydantic models."""

    def _make_frame(self) -> dict:
        return {
            "type": "metric_frame",
            "ts": time.time(),
            "server": {
                "cpu": {"total": 34.2, "cores": [28.1, 40.3, 30.0, 38.5]},
                "memory": {
                    "total_gb": 32.0,
                    "used_gb": 18.4,
                    "free_gb": 13.6,
                    "swap_pct": 2.1,
                },
                "disk": {
                    "total_gb": 500.0,
                    "used_gb": 210.0,
                    "free_gb": 290.0,
                    "read_mbs": 12.4,
                    "write_mbs": 8.1,
                },
                "network": {
                    "sent_mbs": 5.2,
                    "recv_mbs": 11.8,
                    "errors": 0,
                },
                "agents_running": 3,
                "agents_max": 20,
            },
            "agents": [],
        }

    def test_valid_frame_parses(self):
        from schemas.metrics import MetricFrame

        frame = MetricFrame(**self._make_frame())
        assert frame.type == "metric_frame"
        assert frame.server.cpu.total == 34.2
        assert len(frame.server.cpu.cores) == 4

    def test_agent_metric_frame_defaults(self):
        from schemas.metrics import AgentMetricFrame

        a = AgentMetricFrame(
            id="abc",
            name="test-agent",
            template="generic",
            status="running",
            mode="isolated",
            cpu_pct=12.3,
            mem_mb=512.0,
            mem_limit_mb=2048.0,
            net_in_kbs=10.0,
            net_out_kbs=5.0,
            last_heartbeat=None,
            uptime_seconds=300,
            task_count=2,
        )
        assert a.current_task is None

    def test_frame_serializes_to_json(self):
        from schemas.metrics import MetricFrame

        frame = MetricFrame(**self._make_frame())
        payload = frame.model_dump_json()
        assert "metric_frame" in payload
        assert "server" in payload

    def test_capacity_response_schema(self):
        from schemas.metrics import CapacityResponse, TemplateCapacity

        cr = CapacityResponse(
            server={"free_ram_gb": 12.0, "cpu_load_pct": 30.0},
            running_agents=2,
            max_agents=20,
            recommendations={
                "generic": TemplateCapacity(max_spawnable=8, recommended=5, reason="30% headroom"),
            },
        )
        assert cr.max_agents == 20
        assert cr.recommendations["generic"].recommended == 5

    def test_server_resources_response_schema(self):
        from schemas.metrics import ServerResourcesResponse

        r = ServerResourcesResponse(
            cpu_total_pct=35.0,
            cpu_per_core=[30.0, 40.0],
            ram_total_gb=16.0,
            ram_used_gb=8.0,
            ram_free_gb=8.0,
            swap_pct=0.0,
            disk_total_gb=500.0,
            disk_used_gb=100.0,
            disk_free_gb=400.0,
            disk_read_mbs=0.0,
            disk_write_mbs=0.0,
            net_sent_mbs=0.0,
            net_recv_mbs=0.0,
            agents_running=0,
            agents_max=20,
        )
        assert r.ram_free_gb == 8.0


# ── 3.1 Metrics Collector ─────────────────────────────────────────────────────


class TestMetricsCollector:
    """Test server-side metric collection logic."""

    def test_collect_server_metrics_returns_valid(self):
        """_collect_server_metrics should return a valid ServerMetric."""
        import psutil
        from services.metrics_collector import _collect_server_metrics

        # Prime psutil CPU counters
        psutil.cpu_percent(interval=None)

        metric = _collect_server_metrics(agents_running=2)
        assert 0.0 <= metric.cpu.total <= 100.0
        assert metric.memory.total_gb > 0
        assert metric.memory.free_gb >= 0
        assert metric.disk.free_gb >= 0
        assert metric.agents_running == 2
        assert len(metric.cpu.cores) > 0

    def test_collect_server_metrics_network_rates_non_negative(self):
        import psutil
        from services.metrics_collector import _collect_server_metrics

        psutil.cpu_percent(interval=None)
        metric = _collect_server_metrics(agents_running=0)
        assert metric.network.sent_mbs >= 0
        assert metric.network.recv_mbs >= 0
        assert metric.disk.read_mbs >= 0
        assert metric.disk.write_mbs >= 0

    def test_parse_docker_stats_cpu_percent(self):
        """Docker stats parser extracts correct CPU %."""
        from services.metrics_collector import _parse_docker_stats

        mock_container = MagicMock()
        mock_container.labels = {
            "agents-orchestrator.agent-id": "abc123",
            "agents-orchestrator.agent-name": "test",
            "agents-orchestrator.template": "generic",
            "agents-orchestrator.mode": "isolated",
        }
        mock_container.id = "abc123def"
        mock_container.name = "agent-abc"
        mock_container.attrs = {"State": {"StartedAt": "2026-03-15T10:00:00Z"}}

        # 1 CPU at 50%
        stats: dict[str, Any] = {
            "cpu_stats": {
                "cpu_usage": {"total_usage": 200_000_000},
                "system_cpu_usage": 2_000_000_000,
                "online_cpus": 1,
            },
            "precpu_stats": {
                "cpu_usage": {"total_usage": 100_000_000},
                "system_cpu_usage": 1_000_000_000,
            },
            "memory_stats": {"usage": 256 * 1024 * 1024, "limit": 2048 * 1024 * 1024},
            "networks": {"eth0": {"rx_bytes": 1024, "tx_bytes": 512}},
        }

        result = _parse_docker_stats(mock_container, stats)
        assert result.id == "abc123"
        assert abs(result.cpu_pct - 10.0) < 1.0  # (100M/1000M) * 1 * 100 = 10%
        assert result.mem_mb == pytest.approx(256.0, abs=1)
        assert result.mem_limit_mb == pytest.approx(2048.0, abs=1)

    def test_parse_docker_stats_zero_system_delta(self):
        """CPU % should be 0 when system delta is 0 (no division by zero)."""
        from services.metrics_collector import _parse_docker_stats

        mock_container = MagicMock()
        mock_container.labels = {}
        mock_container.id = "deadbeef1234"
        mock_container.name = "container"
        mock_container.attrs = {"State": {}}

        stats: dict[str, Any] = {
            "cpu_stats": {
                "cpu_usage": {"total_usage": 100},
                "system_cpu_usage": 500,
                "online_cpus": 1,
            },
            "precpu_stats": {
                "cpu_usage": {"total_usage": 100},
                "system_cpu_usage": 500,
            },
            "memory_stats": {"usage": 0, "limit": 0},
            "networks": {},
        }

        result = _parse_docker_stats(mock_container, stats)
        assert result.cpu_pct == 0.0

    @pytest.mark.asyncio
    async def test_collect_docker_agent_metrics_no_docker(self):
        """Should gracefully return empty list when Docker is unavailable."""
        from services import metrics_collector
        from docker.errors import DockerException

        with patch.object(
            metrics_collector,
            "get_docker",
            side_effect=DockerException("no docker"),
        ):
            result = await metrics_collector._collect_docker_agent_metrics()
        assert result == []


# ── 3.5 Resource Guard ────────────────────────────────────────────────────────


class TestResourceGuard:
    """Test pre-flight checks and spawn guard blocking logic."""

    def _make_template(self, memory: str = "512Mi") -> MagicMock:
        tpl = MagicMock()
        tpl.spec.resources.memory = memory
        return tpl

    @pytest.mark.asyncio
    async def test_guard_blocks_low_ram(self):
        from core.config import settings
        from services.resource_guard import pre_flight_check

        template = self._make_template("512Mi")
        vm = MagicMock()
        vm.available = (settings.guard_min_free_ram_mb - 100) * 1_048_576  # below threshold

        with patch("services.resource_guard.psutil.virtual_memory", return_value=vm):
            result = await pre_flight_check(template, count=1)

        assert not result.allowed
        assert "RAM" in result.reason

    @pytest.mark.asyncio
    async def test_guard_blocks_high_cpu(self):
        from core.config import settings
        from services.resource_guard import pre_flight_check

        template = self._make_template("128Mi")
        vm = MagicMock()
        vm.available = 8 * 1_073_741_824  # 8 GB — plenty

        with (
            patch("services.resource_guard.psutil.virtual_memory", return_value=vm),
            patch("services.resource_guard.psutil.cpu_percent", return_value=settings.guard_max_cpu_load_pct + 5),
        ):
            result = await pre_flight_check(template, count=1)

        assert not result.allowed
        assert "CPU" in result.reason

    @pytest.mark.asyncio
    async def test_guard_blocks_max_agents(self):
        from core.config import settings
        from services.resource_guard import pre_flight_check

        template = self._make_template("128Mi")
        vm = MagicMock()
        vm.available = 16 * 1_073_741_824  # 16 GB

        mock_client = MagicMock()
        mock_client.containers.list.return_value = [MagicMock()] * settings.guard_max_agents

        with (
            patch("services.resource_guard.psutil.virtual_memory", return_value=vm),
            patch("services.resource_guard.psutil.cpu_percent", return_value=10.0),
            patch("services.resource_guard.psutil.disk_usage", return_value=MagicMock(free=100 * 1_073_741_824)),
            patch("services.resource_guard.get_docker", return_value=mock_client),
        ):
            result = await pre_flight_check(template, count=1)

        assert not result.allowed
        assert "Maximum agent count" in result.reason

    @pytest.mark.asyncio
    async def test_guard_blocks_low_disk(self):
        from core.config import settings
        from services.resource_guard import pre_flight_check

        template = self._make_template("128Mi")
        vm = MagicMock()
        vm.available = 16 * 1_073_741_824

        disk = MagicMock()
        disk.free = (settings.guard_min_free_disk_gb - 1) * 1_073_741_824  # below threshold

        with (
            patch("services.resource_guard.psutil.virtual_memory", return_value=vm),
            patch("services.resource_guard.psutil.cpu_percent", return_value=10.0),
            patch("services.resource_guard.psutil.disk_usage", return_value=disk),
        ):
            result = await pre_flight_check(template, count=1)

        assert not result.allowed
        assert "disk" in result.reason.lower()

    def test_template_ram_mb_parsing(self):
        from services.resource_guard import _template_ram_mb

        tpl512mi = MagicMock()
        tpl512mi.spec.resources.memory = "512Mi"
        assert _template_ram_mb(tpl512mi) == 512.0

        tpl2gi = MagicMock()
        tpl2gi.spec.resources.memory = "2Gi"
        assert _template_ram_mb(tpl2gi) == 2048.0

        tpl1g = MagicMock()
        tpl1g.spec.resources.memory = "1G"
        assert _template_ram_mb(tpl1g) == 1024.0


# ── 3.6 Capacity Analyzer ────────────────────────────────────────────────────


class TestCapacityAnalyzer:
    """Test compute_capacity headroom and max-agent cap logic."""

    def _make_templates(self, specs: list[tuple[str, str]]) -> list[MagicMock]:
        templates = []
        for name, mem in specs:
            tpl = MagicMock()
            tpl.metadata.name = name
            tpl.spec.resources.memory = mem
            templates.append(tpl)
        return templates

    def test_capacity_calculates_headroom(self):
        from services.resource_guard import compute_capacity

        templates = self._make_templates([("generic", "512Mi")])
        vm = MagicMock()
        vm.total = 32 * 1_073_741_824
        vm.used = 8 * 1_073_741_824
        vm.available = 8 * 1_073_741_824  # 8 GB free

        mock_client = MagicMock()
        mock_client.containers.list.return_value = []

        with (
            patch("services.resource_guard.psutil.virtual_memory", return_value=vm),
            patch("services.resource_guard.psutil.cpu_percent", return_value=20.0),
            patch("services.resource_guard.psutil.disk_usage", return_value=MagicMock(free=200 * 1_073_741_824)),
            patch("services.resource_guard.psutil.cpu_count", return_value=8),
            patch("services.resource_guard.get_docker", return_value=mock_client),
        ):
            result = compute_capacity(templates)

        assert "generic" in result.recommendations
        cap = result.recommendations["generic"]
        # 8GB * 0.70 / 512MB = 11 agents max, recommended = 11 * 0.70 = 7
        assert cap.max_spawnable >= 10
        assert cap.recommended <= cap.max_spawnable
        assert result.running_agents == 0

    def test_capacity_respects_agent_limit(self):
        from core.config import settings
        from services.resource_guard import compute_capacity

        templates = self._make_templates([("tiny", "64Mi")])
        vm = MagicMock()
        vm.total = 64 * 1_073_741_824
        vm.used = 0
        vm.available = 64 * 1_073_741_824  # massive RAM

        mock_client = MagicMock()
        mock_client.containers.list.return_value = []

        with (
            patch("services.resource_guard.psutil.virtual_memory", return_value=vm),
            patch("services.resource_guard.psutil.cpu_percent", return_value=5.0),
            patch("services.resource_guard.psutil.disk_usage", return_value=MagicMock(free=1000 * 1_073_741_824)),
            patch("services.resource_guard.psutil.cpu_count", return_value=16),
            patch("services.resource_guard.get_docker", return_value=mock_client),
        ):
            result = compute_capacity(templates)

        cap = result.recommendations["tiny"]
        # max_spawnable capped at MAX_AGENTS (default 20)
        assert cap.max_spawnable <= settings.guard_max_agents

    def test_capacity_accounts_for_running_agents(self):
        from core.config import settings
        from services.resource_guard import compute_capacity

        templates = self._make_templates([("small", "256Mi")])
        vm = MagicMock()
        vm.total = 16 * 1_073_741_824
        vm.used = 4 * 1_073_741_824
        vm.available = 12 * 1_073_741_824

        running_count = 5
        mock_client = MagicMock()
        mock_client.containers.list.return_value = [MagicMock()] * running_count

        with (
            patch("services.resource_guard.psutil.virtual_memory", return_value=vm),
            patch("services.resource_guard.psutil.cpu_percent", return_value=15.0),
            patch("services.resource_guard.psutil.disk_usage", return_value=MagicMock(free=200 * 1_073_741_824)),
            patch("services.resource_guard.psutil.cpu_count", return_value=8),
            patch("services.resource_guard.get_docker", return_value=mock_client),
        ):
            result = compute_capacity(templates)

        assert result.running_agents == running_count
        cap = result.recommendations["small"]
        # max cannot exceed (guard_max_agents - running_count)
        assert cap.max_spawnable <= settings.guard_max_agents - running_count


# ── 3.9 Server Endpoints ─────────────────────────────────────────────────────


class TestServerEndpoints:
    """HTTP integration tests for /server/resources, /server/capacity, /server/health."""

    @pytest.mark.asyncio
    async def test_server_health_public(self, client):
        resp = await client.get("/server/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "status" in data

    @pytest.mark.asyncio
    async def test_server_resources_requires_auth(self, client):
        resp = await client.get("/server/resources")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_server_capacity_requires_auth(self, client):
        resp = await client.get("/server/capacity")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_metrics_history_requires_auth(self, client):
        resp = await client.get("/metrics/history")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_prometheus_endpoint_returns_text(self, client):
        resp = await client.get("/metrics/prometheus")
        assert resp.status_code == 200
        assert "agentic_lab_cpu_pct" in resp.text


# ── 3.5 Spawn Guard Integration (via /agents endpoint) ───────────────────────


class TestSpawnGuardIntegration:
    """Verify that POST /agents runs pre-flight checks and returns 409 when blocked."""

    @pytest.mark.asyncio
    async def test_spawn_blocked_by_guard_returns_409(self, client):
        """Mock guard to block → expect 409 Conflict."""
        from services import resource_guard

        mock_guard = MagicMock()
        mock_guard.allowed = False
        mock_guard.reason = "Insufficient RAM"
        mock_guard.detail = {"free_ram_mb": 100, "required_ram_mb": 600}

        mock_template = MagicMock()
        mock_template.metadata.name = "openclaw"
        mock_template.metadata.version = "1.0"
        mock_template.spec.resources.memory = "512Mi"
        mock_template.spec.resources.cpu = "0.5"
        mock_template.spec.resources.disk = "1Gi"
        mock_template.spec.network.defaultMode = "isolated"
        mock_template.spec.container.image = "openclaw:latest"
        mock_template.spec.container.entrypoint = None
        mock_template.spec.container.command = None
        mock_template.spec.container.healthCheck = None
        mock_template.spec.security.runAsUser = 1000
        mock_template.spec.security.readOnlyRootfs = False
        mock_template.spec.security.dropCapabilities = []
        mock_template.spec.security.noNewPrivileges = True

        with (
            patch.object(resource_guard, "pre_flight_check", new=AsyncMock(return_value=mock_guard)),
            patch(
                "services.template_registry.get_by_name",
                return_value=mock_template,
            ),
            patch("core.security.decode_access_token", return_value={"sub": "00000000-0000-0000-0000-000000000001"}),
        ):
            # Mock authenticated user
            from core.dependencies import get_current_user
            from main import app
            from models.user import User

            mock_user = MagicMock(spec=User)
            mock_user.id = "00000000-0000-0000-0000-000000000001"
            mock_user.status = "active"
            mock_user.role = "admin"

            app.dependency_overrides[get_current_user] = lambda: mock_user

            resp = await client.post(
                "/agents",
                json={
                    "name": "test-agent",
                    "template": "openclaw",
                    "mode": "isolated",
                    "resources": {},
                },
                headers={"Authorization": "Bearer faketoken"},
            )

            app.dependency_overrides.pop(get_current_user, None)

        assert resp.status_code == 409
        body = resp.json()
        # Custom error handler returns {"error": ..., "status_code": ...}
        error = body.get("error") or body.get("detail", {})
        assert "reason" in error
        assert error["reason"] == "Insufficient RAM"
