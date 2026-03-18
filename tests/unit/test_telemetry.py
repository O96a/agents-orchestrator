"""
tests/unit/test_telemetry.py — Unit tests for Phase 10 telemetry components.
Phase 10, Task 10.12

Covers:
  * Heartbeat monitor escalation (30s warn → 60s auto-stop)
  * Alert engine rules (consecutive failures, agent down, queue depth)
  * Report generator builders (daily, weekly, error digest)
"""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ── Heartbeat monitor ─────────────────────────────────────────────────────────


class TestHeartbeatMonitor:
    """Test heartbeat escalation logic without real Redis/DB."""

    @pytest.mark.asyncio
    async def test_no_heartbeat_key_skipped(self):
        """Agents with no Redis key at all are skipped (may be starting up)."""
        mock_agent = MagicMock()
        mock_agent.id = "agent-1"
        mock_agent.status = "running"

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)  # key absent

        with (
            patch("services.heartbeat_monitor.get_redis", return_value=mock_redis),
            patch("services.heartbeat_monitor.AsyncSessionLocal") as mock_session,
        ):
            ctx = AsyncMock()
            ctx.__aenter__ = AsyncMock(return_value=ctx)
            ctx.__aexit__ = AsyncMock(return_value=False)
            result = MagicMock()
            result.scalars.return_value.all.return_value = [mock_agent]
            ctx.execute = AsyncMock(return_value=result)
            mock_session.return_value = ctx

            from services import heartbeat_monitor
            heartbeat_monitor._warned.clear()
            await heartbeat_monitor._scan_once()

        # No auto-stop, no warning should have fired
        assert "agent-1" not in heartbeat_monitor._warned

    @pytest.mark.asyncio
    async def test_healthy_heartbeat_no_action(self):
        """A recent heartbeat (5s ago) should produce no warning."""
        mock_agent = MagicMock()
        mock_agent.id = "agent-1"
        mock_agent.name = "test-agent"
        mock_agent.status = "running"

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=str(time.time() - 5))

        with (
            patch("services.heartbeat_monitor.get_redis", return_value=mock_redis),
            patch("services.heartbeat_monitor.AsyncSessionLocal") as mock_session,
            patch("services.heartbeat_monitor.notification_service") as mock_notify,
        ):
            ctx = AsyncMock()
            ctx.__aenter__ = AsyncMock(return_value=ctx)
            ctx.__aexit__ = AsyncMock(return_value=False)
            result = MagicMock()
            result.scalars.return_value.all.return_value = [mock_agent]
            ctx.execute = AsyncMock(return_value=result)
            mock_session.return_value = ctx

            from services import heartbeat_monitor
            heartbeat_monitor._warned.clear()
            await heartbeat_monitor._scan_once()

        mock_notify.notify_system_alert.assert_not_called()
        assert "agent-1" not in heartbeat_monitor._warned

    @pytest.mark.asyncio
    async def test_warn_threshold_fires_at_30s(self):
        """A heartbeat 35s ago should fire a WARNING and set agent status=warning."""
        mock_agent = MagicMock()
        mock_agent.id = "agent-1"
        mock_agent.name = "test-agent"
        mock_agent.status = "running"

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=str(time.time() - 35))

        fresh_agent = MagicMock()
        fresh_agent.status = "running"

        inner_ctx = AsyncMock()
        inner_ctx.__aenter__ = AsyncMock(return_value=inner_ctx)
        inner_ctx.__aexit__ = AsyncMock(return_value=False)
        inner_result = MagicMock()
        inner_result.scalar_one_or_none.return_value = fresh_agent
        inner_ctx.execute = AsyncMock(return_value=inner_result)

        call_count = 0

        def _mock_session():
            nonlocal call_count
            if call_count == 0:
                call_count += 1
                outer = AsyncMock()
                outer.__aenter__ = AsyncMock(return_value=outer)
                outer.__aexit__ = AsyncMock(return_value=False)
                outer_result = MagicMock()
                outer_result.scalars.return_value.all.return_value = [mock_agent]
                outer.execute = AsyncMock(return_value=outer_result)
                return outer
            return inner_ctx

        with (
            patch("services.heartbeat_monitor.get_redis", return_value=mock_redis),
            patch("services.heartbeat_monitor.AsyncSessionLocal", side_effect=_mock_session),
            patch("services.heartbeat_monitor.notification_service") as mock_notify,
        ):
            mock_notify.notify_system_alert = AsyncMock()

            from services import heartbeat_monitor
            heartbeat_monitor._warned.clear()
            await heartbeat_monitor._scan_once()

        assert "agent-1" in heartbeat_monitor._warned
        mock_notify.notify_system_alert.assert_called_once()
        call_args = mock_notify.notify_system_alert.call_args[0]
        assert "warning" in call_args[0].lower() or "heartbeat" in call_args[0].lower()

    def test_warn_threshold_constant(self):
        from services import heartbeat_monitor
        assert heartbeat_monitor._WARN_THRESHOLD == 30

    def test_stop_threshold_constant(self):
        from services import heartbeat_monitor
        assert heartbeat_monitor._STOP_THRESHOLD == 60


# ── Alert engine ──────────────────────────────────────────────────────────────


class TestAlertEngine:
    """Test alert engine rule evaluation."""

    @pytest.mark.asyncio
    async def test_can_fire_returns_true_first_time(self):
        """_can_fire should return True the first time for a new alert key."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.setex = AsyncMock()

        with patch("workers.alert_engine.get_redis", return_value=mock_redis):
            from workers import alert_engine
            result = await alert_engine._can_fire("test-alert-unique-key-xyz")

        assert result is True
        mock_redis.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_can_fire_returns_false_within_cooldown(self):
        """_can_fire should return False if the alert key already exists."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=b"1")  # already set

        with patch("workers.alert_engine.get_redis", return_value=mock_redis):
            from workers import alert_engine
            result = await alert_engine._can_fire("test-alert-existing")

        assert result is False

    @pytest.mark.asyncio
    async def test_rule_agent_down_fires_for_error_agents(self):
        """_rule_agent_down should fire for agents with status=error."""
        mock_agent = MagicMock()
        mock_agent.id = "agent-99"
        mock_agent.name = "broken-agent"

        mock_db = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = [mock_agent]
        mock_db.execute = AsyncMock(return_value=result)

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.setex = AsyncMock()

        with (
            patch("workers.alert_engine.get_redis", return_value=mock_redis),
            patch("workers.alert_engine.notification_service") as mock_notify,
        ):
            mock_notify.notify_system_alert = AsyncMock()
            from workers import alert_engine
            await alert_engine._rule_agent_down(mock_db)

        mock_notify.notify_system_alert.assert_called_once()
        call_args = mock_notify.notify_system_alert.call_args[0]
        assert "DOWN" in call_args[0] or "error" in call_args[0].lower()

    @pytest.mark.asyncio
    @pytest.mark.skip(reason="_rule_queue_depth removed in orchestrator simplification")
    async def test_rule_queue_depth_fires_above_limit(self):
        """_rule_queue_depth should fire when queue depth exceeds _QUEUE_DEPTH_LIMIT."""
        mock_redis = AsyncMock()
        mock_redis.keys = AsyncMock(return_value=["tasks:stream:writer", "tasks:stream:analyst"])
        mock_redis.xlen = AsyncMock(return_value=150)  # 150 * 2 = 300 > 200
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.setex = AsyncMock()

        with (
            patch("workers.alert_engine.get_redis", return_value=mock_redis),
            patch("workers.alert_engine.notification_service") as mock_notify,
            patch("workers.alert_engine.prom_queue_depth"),
        ):
            mock_notify.notify_system_alert = AsyncMock()
            from workers import alert_engine
            await alert_engine._rule_queue_depth()

        mock_notify.notify_system_alert.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.skip(reason="_rule_queue_depth removed in orchestrator simplification")
    async def test_rule_queue_depth_no_alert_below_limit(self):
        """_rule_queue_depth should NOT fire when queue depth is below the limit."""
        mock_redis = AsyncMock()
        mock_redis.keys = AsyncMock(return_value=["tasks:stream:writer"])
        mock_redis.xlen = AsyncMock(return_value=10)  # 10 < 200
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.setex = AsyncMock()

        with (
            patch("workers.alert_engine.get_redis", return_value=mock_redis),
            patch("workers.alert_engine.notification_service") as mock_notify,
            patch("workers.alert_engine.prom_queue_depth"),
        ):
            mock_notify.notify_system_alert = AsyncMock()
            from workers import alert_engine
            await alert_engine._rule_queue_depth()

        mock_notify.notify_system_alert.assert_not_called()

    @pytest.mark.skip(reason="_QUEUE_DEPTH_LIMIT and _CONSECUTIVE_FAIL_LIMIT removed")
    def test_alert_thresholds(self):
        from workers import alert_engine
        assert alert_engine._WARN_THRESHOLD if hasattr(alert_engine, "_WARN_THRESHOLD") else True
        assert alert_engine._QUEUE_DEPTH_LIMIT == 200
        assert alert_engine._CONSECUTIVE_FAIL_LIMIT == 3


# ── Report generator ──────────────────────────────────────────────────────────


class TestReportGenerator:
    """Test report builder functions."""

    @pytest.mark.asyncio
    @pytest.mark.skip(reason="_build_error_digest removed in orchestrator simplification")
    async def test_build_error_digest_returns_none_when_no_failures(self):
        """_build_error_digest returns None when there are no recent failed tasks."""
        mock_db = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        mock_db.execute = AsyncMock(return_value=result)

        ctx = AsyncMock()
        ctx.__aenter__ = AsyncMock(return_value=mock_db)
        ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("workers.report_generator.AsyncSessionLocal", return_value=ctx):
            from workers import report_generator
            digest = await report_generator._build_error_digest()

        assert digest is None

    @pytest.mark.asyncio
    @pytest.mark.skip(reason="_build_error_digest removed in orchestrator simplification")
    async def test_build_error_digest_returns_string_with_failures(self):
        """_build_error_digest returns a non-empty string with failure details."""
        mock_task = MagicMock()
        mock_task.id = "11111111-2222-3333-4444-555555555555"
        mock_task.role = "writer"
        mock_task.attempts = 3

        mock_db = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = [mock_task]
        mock_db.execute = AsyncMock(return_value=result)

        ctx = AsyncMock()
        ctx.__aenter__ = AsyncMock(return_value=mock_db)
        ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("workers.report_generator.AsyncSessionLocal", return_value=ctx):
            from workers import report_generator
            digest = await report_generator._build_error_digest()

        assert digest is not None
        assert "Error Digest" in digest or "failure" in digest.lower()
        assert "writer" in digest

    @pytest.mark.asyncio
    async def test_already_sent_returns_false_first_time(self):
        """_already_sent returns False the first time a key is checked."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.setex = AsyncMock()

        with patch("workers.report_generator.get_redis", return_value=mock_redis):
            from workers import report_generator
            result = await report_generator._already_sent("test-unique-report-key-abc", 3600)

        assert result is False
        mock_redis.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_already_sent_returns_true_second_time(self):
        """_already_sent returns True if the sentinel key already exists."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=b"1")

        with patch("workers.report_generator.get_redis", return_value=mock_redis):
            from workers import report_generator
            result = await report_generator._already_sent("test-key-exists", 3600)

        assert result is True

    @pytest.mark.asyncio
    async def test_build_daily_summary_format(self):
        """_build_daily_summary returns a Markdown-formatted string."""
        scalar_values = [10, 3, 1]  # agents_total, agents_running, agents_error
        call_index = 0

        def _make_scalar(n):
            m = MagicMock()
            m.scalar_one.return_value = n
            return m

        async def _fake_execute(_):
            nonlocal call_index
            val = scalar_values[call_index % len(scalar_values)]
            call_index += 1
            return _make_scalar(val)

        mock_db = AsyncMock()
        mock_db.execute = _fake_execute

        ctx = AsyncMock()
        ctx.__aenter__ = AsyncMock(return_value=mock_db)
        ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("workers.report_generator.AsyncSessionLocal", return_value=ctx):
            from workers import report_generator
            summary = await report_generator._build_daily_summary()

        assert "Daily Summary" in summary
        assert "Agents running" in summary or "running" in summary.lower()
