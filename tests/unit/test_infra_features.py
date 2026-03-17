"""
tests/unit/test_infra_features.py
Covers Issues #16, #22, #26, #27, #28, #30:
  #16  Database connection pool optimisation
  #22  Email notifications for alerts
  #26  Caching layer (Redis-backed CacheService)
  #27  Circuit breaker for external services
  #28  Graceful shutdown with drain mode
  #30  Structured JSON logging with per-module log levels
"""
from __future__ import annotations

import asyncio
import json
import logging
import smtplib
import sys
from io import StringIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ═══════════════════════════════════════════════════════════════════════════════
# Issue #27 — Circuit Breaker
# ═══════════════════════════════════════════════════════════════════════════════


class TestCircuitBreaker:
    """Tests for core/circuit_breaker.py"""

    def _make_cb(self, name: str = "test", failure_threshold: int = 3, timeout: int = 5):
        """Return a fresh CircuitBreaker (bypasses the global registry)."""
        from core.circuit_breaker import CircuitBreaker
        return CircuitBreaker(name, failure_threshold=failure_threshold, timeout=timeout)

    @pytest.mark.asyncio
    async def test_initial_state_is_closed(self):
        cb = self._make_cb("cb-init")
        assert cb.state == "closed"

    @pytest.mark.asyncio
    async def test_successful_call_passes_through(self):
        cb = self._make_cb("cb-pass")
        result = await cb.call(AsyncMock(return_value=42))
        assert result == 42

    @pytest.mark.asyncio
    async def test_failures_trip_circuit_to_open(self):
        from core.circuit_breaker import CircuitBreakerOpenError
        cb = self._make_cb("cb-trip", failure_threshold=2)

        async def failing():
            raise ValueError("boom")

        with pytest.raises(ValueError):
            await cb.call(failing)
        with pytest.raises(ValueError):
            await cb.call(failing)

        assert cb.state == "open"

        # Next call is rejected immediately without calling the function
        with pytest.raises(CircuitBreakerOpenError):
            await cb.call(failing)

    @pytest.mark.asyncio
    async def test_open_circuit_transitions_to_half_open_after_timeout(self):
        import time
        from core.circuit_breaker import CircuitBreakerOpenError
        cb = self._make_cb("cb-half", failure_threshold=1, timeout=0)

        async def failing():
            raise ValueError("oops")

        with pytest.raises(ValueError):
            await cb.call(failing)

        assert cb.state == "open"

        # Simulate timeout elapsed
        cb._last_failure_time = time.monotonic() - 10

        # Next call should transition to half_open and execute
        result = await cb.call(AsyncMock(return_value="recovered"))
        assert result == "recovered"

    @pytest.mark.asyncio
    async def test_reset_clears_failures_and_closes_circuit(self):
        from core.circuit_breaker import CircuitBreakerOpenError
        cb = self._make_cb("cb-reset", failure_threshold=1)

        async def fail():
            raise RuntimeError("fail")

        with pytest.raises(RuntimeError):
            await cb.call(fail)

        assert cb.state == "open"
        await cb.reset()
        assert cb.state == "closed"

        # Should now pass through again
        result = await cb.call(AsyncMock(return_value="ok"))
        assert result == "ok"

    def test_status_returns_serialisable_dict(self):
        cb = self._make_cb("cb-status")
        s = cb.status()
        assert s["name"] == "cb-status"
        assert s["state"] == "closed"
        assert isinstance(s["failure_count"], int)
        # Should be JSON-serialisable
        json.dumps(s)

    def test_get_circuit_breaker_returns_singleton(self):
        from core.circuit_breaker import _registry, get_circuit_breaker
        unique = f"singleton-{id(self)}"
        cb1 = get_circuit_breaker(unique)
        cb2 = get_circuit_breaker(unique)
        assert cb1 is cb2
        # Cleanup
        _registry.pop(unique, None)

    def test_all_circuit_breakers_returns_dict(self):
        from core.circuit_breaker import all_circuit_breakers
        breakers = all_circuit_breakers()
        assert isinstance(breakers, dict)

    @pytest.mark.asyncio
    async def test_half_open_closes_after_success_threshold(self):
        import time
        cb = self._make_cb("cb-hclose", failure_threshold=1, timeout=0)

        async def fail():
            raise RuntimeError("err")

        with pytest.raises(RuntimeError):
            await cb.call(fail)

        # Expire timeout
        cb._last_failure_time = time.monotonic() - 100
        cb._success_count = 0

        # Force half_open state
        cb._state = "half_open"
        cb._success_count = cb.success_threshold - 1

        # One more success should close it
        await cb.call(AsyncMock(return_value="done"))
        assert cb.state == "closed"


# ═══════════════════════════════════════════════════════════════════════════════
# Issue #26 — Caching Layer
# ═══════════════════════════════════════════════════════════════════════════════


class TestCacheService:
    """Tests for services/cache.py"""

    def _make_mock_redis(self, stored: dict | None = None):
        """Return a mock Redis supporting get/set/delete/exists/ttl/scan_iter."""
        r = AsyncMock()
        _store: dict[str, bytes] = {}

        async def _get(key):
            return _store.get(key)

        async def _set(key, value, ex=None):
            _store[key] = value.encode() if isinstance(value, str) else value

        async def _delete(*keys):
            for k in keys:
                _store.pop(k, None)
            return len(keys)

        async def _exists(key):
            return key in _store

        async def _ttl(key):
            return 300 if key in _store else -2

        async def _scan(*_, **__):
            # empty async generator
            return
            yield  # make it an async generator

        r.get = _get
        r.set = _set
        r.delete = _delete
        r.exists = _exists
        r.ttl = _ttl
        r.scan_iter = _scan
        return r

    @pytest.mark.asyncio
    async def test_get_returns_none_on_miss(self):
        from services.cache import CacheService
        svc = CacheService()
        mock_redis = self._make_mock_redis()
        with patch("services.cache.get_redis", AsyncMock(return_value=mock_redis)):
            result = await svc.get("missing-key")
        assert result is None

    @pytest.mark.asyncio
    async def test_set_then_get_roundtrip(self):
        from services.cache import CacheService
        svc = CacheService()
        store: dict = {}
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(side_effect=lambda k: store.get(k))
        mock_redis.set = AsyncMock(
            side_effect=lambda k, v, ex=None: store.update({k: v.encode() if isinstance(v, str) else v})
        )

        with patch("services.cache.get_redis", AsyncMock(return_value=mock_redis)):
            await svc.set("template:researcher", {"name": "researcher"}, ttl=300)
            result = await svc.get("template:researcher")

        assert result == {"name": "researcher"}

    @pytest.mark.asyncio
    async def test_delete_removes_key(self):
        from services.cache import CacheService
        svc = CacheService()
        deleted = []
        mock_redis = AsyncMock()
        mock_redis.delete = AsyncMock(side_effect=lambda *args: deleted.extend(args))

        with patch("services.cache.get_redis", AsyncMock(return_value=mock_redis)):
            await svc.delete("template:old")

        assert any("template:old" in k for k in deleted)

    @pytest.mark.asyncio
    async def test_exists_returns_false_on_miss(self):
        from services.cache import CacheService
        svc = CacheService()
        mock_redis = AsyncMock()
        mock_redis.exists = AsyncMock(return_value=0)

        with patch("services.cache.get_redis", AsyncMock(return_value=mock_redis)):
            result = await svc.exists("nope")

        assert result is False

    @pytest.mark.asyncio
    async def test_exists_returns_true_on_hit(self):
        from services.cache import CacheService
        svc = CacheService()
        mock_redis = AsyncMock()
        mock_redis.exists = AsyncMock(return_value=1)

        with patch("services.cache.get_redis", AsyncMock(return_value=mock_redis)):
            result = await svc.exists("found")

        assert result is True

    @pytest.mark.asyncio
    async def test_ttl_returns_minus_two_on_miss(self):
        from services.cache import CacheService
        svc = CacheService()
        mock_redis = AsyncMock()
        mock_redis.ttl = AsyncMock(return_value=-2)

        with patch("services.cache.get_redis", AsyncMock(return_value=mock_redis)):
            result = await svc.ttl("missing")

        assert result == -2

    @pytest.mark.asyncio
    async def test_get_handles_redis_error_gracefully(self):
        from services.cache import CacheService
        svc = CacheService()
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(side_effect=ConnectionError("redis down"))

        with patch("services.cache.get_redis", AsyncMock(return_value=mock_redis)):
            result = await svc.get("key")

        assert result is None  # error swallowed, not raised

    @pytest.mark.asyncio
    async def test_delete_pattern_calls_scan_iter(self):
        from services.cache import CacheService
        svc = CacheService()
        mock_redis = AsyncMock()
        found_keys = [b"cache:template:a", b"cache:template:b"]

        async def _scan(pattern):
            for k in found_keys:
                yield k  # async generator is fine, yield from is not

        mock_redis.scan_iter = _scan
        mock_redis.delete = AsyncMock(return_value=2)

        with patch("services.cache.get_redis", AsyncMock(return_value=mock_redis)):
            count = await svc.delete_pattern("template:*")

        assert count == 2

    def test_ttl_constants_are_sane(self):
        from services.cache import CAPACITY_TTL, SETTINGS_TTL, TEMPLATE_TTL
        assert TEMPLATE_TTL == 300
        assert SETTINGS_TTL == 60
        assert CAPACITY_TTL == 30

    def test_module_singleton_exists(self):
        from services.cache import CacheService, cache
        assert isinstance(cache, CacheService)


# ═══════════════════════════════════════════════════════════════════════════════
# Issue #22 — Email Notifications
# ═══════════════════════════════════════════════════════════════════════════════


class TestEmailService:
    """Tests for services/email_service.py"""

    def _smtp_cfg(self):
        return {
            "smtp_host": "smtp.example.com",
            "smtp_port": 587,
            "smtp_user": "user",
            "smtp_password": "pass",
            "smtp_from": "alerts@test.com",
            "smtp_use_tls": True,
            "alert_emails": "admin@test.com,ops@test.com",
        }

    @pytest.mark.asyncio
    async def test_send_alert_returns_false_when_no_recipients(self):
        from services.email_service import send_alert
        with patch("services.email_service._get_smtp_settings", return_value={
            "host": "smtp.example.com",
            "port": 587,
            "user": "u",
            "password": "p",
            "from_addr": "noreply@test.com",
            "use_tls": True,
            "recipients": [],
        }):
            result = await send_alert("Test", "body")
        assert result is False

    @pytest.mark.asyncio
    async def test_send_alert_returns_false_when_smtp_not_configured(self):
        from services.email_service import send_alert
        with patch("services.email_service._get_smtp_settings", return_value={
            "host": "localhost",
            "port": 587,
            "user": "",
            "password": "",
            "from_addr": "noreply@test.com",
            "use_tls": True,
            "recipients": [],
        }):
            result = await send_alert("Test", "body")
        assert result is False

    @pytest.mark.asyncio
    async def test_send_alert_calls_smtp_when_configured(self):
        from services.email_service import send_alert
        with patch("services.email_service._get_smtp_settings", return_value={
            "host": "smtp.example.com",
            "port": 587,
            "user": "user",
            "password": "pass",
            "from_addr": "alerts@test.com",
            "use_tls": True,
            "recipients": ["admin@test.com"],
        }), patch("services.email_service._send_sync") as mock_send:
            result = await send_alert("Alert", "Something broke")
        assert result is True
        mock_send.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_alert_returns_false_on_smtp_error(self):
        from services.email_service import send_alert
        with patch("services.email_service._get_smtp_settings", return_value={
            "host": "smtp.example.com",
            "port": 587,
            "user": "user",
            "password": "pass",
            "from_addr": "alerts@test.com",
            "use_tls": True,
            "recipients": ["admin@test.com"],
        }), patch("services.email_service._send_sync", side_effect=smtplib.SMTPException("conn failed")):
            result = await send_alert("Alert", "Something broke")
        assert result is False  # error handled gracefully

    @pytest.mark.asyncio
    async def test_send_test_email_delegates_to_send_alert(self):
        from services.email_service import send_test_email
        with patch("services.email_service.send_alert", new=AsyncMock(return_value=True)) as mock_sa:
            result = await send_test_email("admin@test.com")
        assert result is True
        mock_sa.assert_called_once()
        args, kwargs = mock_sa.call_args
        assert kwargs.get("recipients") == ["admin@test.com"] or \
               (args and "admin@test.com" in str(args))

    @pytest.mark.asyncio
    async def test_alert_agent_down_formats_message(self):
        from services.email_service import alert_agent_down
        with patch("services.email_service.send_alert", new=AsyncMock(return_value=False)) as mock_sa:
            await alert_agent_down("my-agent", "abc-123", "OOMKilled")
        subject = mock_sa.call_args[1].get("subject", mock_sa.call_args[0][0] if mock_sa.call_args[0] else "")
        assert "my-agent" in subject

    @pytest.mark.asyncio
    async def test_alert_pipeline_failed_formats_message(self):
        from services.email_service import alert_pipeline_failed
        with patch("services.email_service.send_alert", new=AsyncMock(return_value=False)) as mock_sa:
            await alert_pipeline_failed("research-pipe", "run-456", "timeout")
        subject = mock_sa.call_args[1].get("subject", "")
        assert "research-pipe" in subject

    def test_build_message_produces_multipart(self):
        from services.email_service import _build_message
        msg = _build_message(
            "Test subject", "Plain text", "<b>HTML</b>",
            "from@test.com", ["to@test.com"]
        )
        assert msg["Subject"] == "Test subject"
        assert msg["From"] == "from@test.com"
        # Should have 2 parts: text and html
        parts = list(msg.walk())
        content_types = [p.get_content_type() for p in parts]
        assert "text/plain" in content_types
        assert "text/html" in content_types

    @pytest.mark.asyncio
    async def test_alert_resource_threshold_sends_metric_info(self):
        from services.email_service import alert_resource_threshold
        with patch("services.email_service.send_alert", new=AsyncMock(return_value=False)) as mock_sa:
            await alert_resource_threshold("cpu_percent", 95.5, 80.0)
        body = mock_sa.call_args[1].get("body_text", "")
        assert "cpu_percent" in body
        assert "95.5" in body


# ═══════════════════════════════════════════════════════════════════════════════
# Issue #28 — Graceful Shutdown
# ═══════════════════════════════════════════════════════════════════════════════


class TestGracefulShutdown:
    """Tests for core/shutdown.py"""

    def setup_method(self):
        """Reset shutdown state before each test."""
        import core.shutdown as _sh
        _sh._shutdown_event = None

    def test_get_shutdown_event_returns_asyncio_event(self):
        from core.shutdown import get_shutdown_event
        evt = get_shutdown_event()
        assert isinstance(evt, asyncio.Event)

    def test_get_shutdown_event_is_idempotent(self):
        from core.shutdown import get_shutdown_event
        evt1 = get_shutdown_event()
        evt2 = get_shutdown_event()
        assert evt1 is evt2

    def test_is_shutting_down_returns_false_initially(self):
        from core.shutdown import is_shutting_down
        assert is_shutting_down() is False

    def test_is_shutting_down_returns_true_after_event_set(self):
        from core.shutdown import get_shutdown_event, is_shutting_down
        get_shutdown_event().set()
        assert is_shutting_down() is True

    @pytest.mark.asyncio
    async def test_install_shutdown_handler_registers_sigterm(self):
        """install_shutdown_handler should add signal handlers without error."""
        import core.shutdown as _sh
        _sh._shutdown_event = asyncio.Event()

        loop = asyncio.get_event_loop()
        call_log = []

        original_add = loop.add_signal_handler

        def fake_add(sig, cb, *args):
            call_log.append((sig, cb))

        with patch.object(loop, "add_signal_handler", side_effect=fake_add):
            from core.shutdown import install_shutdown_handler
            install_shutdown_handler()

        import signal
        sigs = [s for s, _ in call_log]
        assert signal.SIGTERM in sigs
        assert signal.SIGINT in sigs


# ═══════════════════════════════════════════════════════════════════════════════
# Issue #30 — Structured JSON Logging
# ═══════════════════════════════════════════════════════════════════════════════


class TestStructuredLogging:
    """Tests for core/logging_config.py"""

    def _capture_root_output(self):
        """Return a StringIO and a StreamHandler attached to root logger."""
        buf = StringIO()
        h = logging.StreamHandler(buf)
        return buf, h

    def test_json_formatter_produces_valid_json(self):
        from core.logging_config import _JSONFormatter
        formatter = _JSONFormatter()
        record = logging.LogRecord(
            name="test.module",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="hello world",
            args=(),
            exc_info=None,
        )
        output = formatter.format(record)
        parsed = json.loads(output)
        assert parsed["level"] == "INFO"
        assert parsed["logger"] == "test.module"
        assert parsed["msg"] == "hello world"
        assert "ts" in parsed

    def test_json_formatter_includes_exception(self):
        from core.logging_config import _JSONFormatter
        formatter = _JSONFormatter()
        try:
            raise ValueError("test error")
        except ValueError:
            record = logging.LogRecord(
                name="test", level=logging.ERROR,
                pathname="t.py", lineno=1,
                msg="caught", args=(), exc_info=sys.exc_info(),
            )
        output = formatter.format(record)
        parsed = json.loads(output)
        assert "exc" in parsed
        assert "ValueError" in parsed["exc"]

    def test_json_formatter_includes_extra_fields(self):
        from core.logging_config import _JSONFormatter
        formatter = _JSONFormatter()
        record = logging.LogRecord(
            name="test", level=logging.DEBUG,
            pathname="t.py", lineno=1,
            msg="with extra", args=(), exc_info=None,
        )
        record.agent_id = "uuid-123"
        record.trace_id = "abc"
        output = formatter.format(record)
        parsed = json.loads(output)
        assert parsed.get("agent_id") == "uuid-123"
        assert parsed.get("trace_id") == "abc"

    def test_configure_logging_sets_root_level(self):
        from core.logging_config import configure_logging

        root = logging.getLogger()
        original_level = root.level
        original_handlers = root.handlers[:]

        try:
            configure_logging(log_level="warning", log_dir="/tmp/agentic-test")
            assert root.level == logging.WARNING
        finally:
            root.setLevel(original_level)
            root.handlers = original_handlers

    def test_configure_logging_sets_per_module_levels(self):
        from core.logging_config import configure_logging

        root = logging.getLogger()
        original_level = root.level
        original_handlers = root.handlers[:]

        unique_module = f"test_module_{id(self)}"
        try:
            configure_logging(
                log_level="info",
                log_dir="/tmp/agentic-test",
                module_levels=f"{unique_module}:DEBUG",
            )
            assert logging.getLogger(unique_module).level == logging.DEBUG
        finally:
            root.setLevel(original_level)
            root.handlers = original_handlers

    def test_configure_logging_ignores_invalid_module_level_entries(self):
        from core.logging_config import configure_logging

        root = logging.getLogger()
        original_level = root.level
        original_handlers = root.handlers[:]

        try:
            # Should not raise
            configure_logging(
                log_level="info",
                log_dir="/tmp/agentic-test",
                module_levels="invalid_no_colon,bad:NOTAREALLEVEL,good.module:WARNING",
            )
            # "good.module" should be set
            assert logging.getLogger("good.module").level == logging.WARNING
        finally:
            root.setLevel(original_level)
            root.handlers = original_handlers


# ═══════════════════════════════════════════════════════════════════════════════
# Issue #16 — Database Connection Pool Optimisation
# ═══════════════════════════════════════════════════════════════════════════════


class TestDatabasePoolConfig:
    """Tests for core/database.py and related config settings."""

    def test_engine_has_correct_pool_size(self):
        from core.config import settings
        from core.database import engine

        # pool size should match settings
        pool = engine.sync_engine.pool
        assert pool.size() == settings.db_pool_size

    def test_settings_pool_defaults_are_sane(self):
        from core.config import settings
        assert settings.db_pool_size >= 5
        assert settings.db_max_overflow >= 0
        assert settings.db_pool_timeout > 0
        assert settings.db_pool_recycle > 0
        assert settings.db_pool_pre_ping is True

    def test_pool_size_gauge_metric_initialised(self):
        # After import, gauge should be ≥ 1
        from core.telemetry import prom_db_pool_size
        from core.config import settings
        # Use the gauge's internal value
        sample_value = prom_db_pool_size._value.get()
        assert sample_value == settings.db_pool_size

    def test_config_pool_timeout_field_exists(self):
        from core.config import Settings
        # Ensure the field is declared
        assert "db_pool_timeout" in Settings.model_fields
        assert "db_pool_recycle" in Settings.model_fields
        assert "db_pool_pre_ping" in Settings.model_fields

    def test_prometheus_pool_gauges_registered(self):
        from core.telemetry import (
            prom_db_pool_checked_in,
            prom_db_pool_checked_out,
            prom_db_pool_overflow,
            prom_db_pool_size,
        )
        # Just ensure the objects exist and are Prometheus Gauge instances
        from prometheus_client import Gauge
        for g in (prom_db_pool_size, prom_db_pool_checked_out, prom_db_pool_overflow, prom_db_pool_checked_in):
            assert isinstance(g, Gauge)


# ═══════════════════════════════════════════════════════════════════════════════
# Issue #22 — Email integration in notification_service
# ═══════════════════════════════════════════════════════════════════════════════


class TestNotificationEmailIntegration:
    """Verify the email channel is registered in notification_service."""

    @pytest.mark.asyncio
    async def test_email_channel_registered(self):
        from services.notification_service import _CHANNEL_DISPATCHERS
        assert "email" in _CHANNEL_DISPATCHERS

    @pytest.mark.asyncio
    async def test_email_dispatcher_calls_send_alert(self):
        """The _send_email dispatcher invokes send_alert."""
        from services.notification_service import _CHANNEL_DISPATCHERS
        with patch("services.email_service.send_alert", new=AsyncMock(return_value=True)) as mock_sa:
            await _CHANNEL_DISPATCHERS["email"]("Test notification message")
        mock_sa.assert_called_once()
