"""
tests/unit/test_channels.py — Unit tests for Phase 8 channel integrations.
Task 8.12

Coverage:
    - ChannelRouter: user resolution, routing, message logging, unlinked user
    - Webhook HMAC: verify_hmac_signature, compute_hmac_signature
    - Webhook dispatcher: success, retry on failure, fan-out
    - Notification service: quiet hours, channel selection, convenience wrappers
    - Telegram adapter: role checks, command handlers (mocked PTB)
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from datetime import datetime, time
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures
# ══════════════════════════════════════════════════════════════════════════════


def _mock_user(role: str = "user") -> MagicMock:
    u = MagicMock()
    u.id = "aaaaaaaa-0000-0000-0000-000000000001"
    u.display_name = "Test User"
    u.role = role
    u.status = "active"
    return u


def _mock_db() -> AsyncMock:
    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.execute = AsyncMock()
    return db


# ══════════════════════════════════════════════════════════════════════════════
# 1. HMAC signature tests (Task 8.8)
# ══════════════════════════════════════════════════════════════════════════════


class TestHMACSignature:
    """Tests for webhook_adapter HMAC helpers."""

    def _sign(self, payload: bytes, secret: str) -> str:
        digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        return f"sha256={digest}"

    def test_verify_valid_signature(self) -> None:
        from channels.webhook_adapter import verify_hmac_signature

        payload = b'{"event":"test"}'
        secret = "my-secret"
        sig = self._sign(payload, secret)

        assert verify_hmac_signature(payload, sig, secret) is True

    def test_verify_invalid_signature(self) -> None:
        from channels.webhook_adapter import verify_hmac_signature

        payload = b'{"event":"test"}'
        assert verify_hmac_signature(payload, "sha256=badhex", "secret") is False

    def test_verify_missing_prefix(self) -> None:
        from channels.webhook_adapter import verify_hmac_signature

        payload = b'{"event":"test"}'
        sig = hmac.new(b"secret", payload, hashlib.sha256).hexdigest()
        # No "sha256=" prefix
        assert verify_hmac_signature(payload, sig, "secret") is False

    def test_verify_empty_header(self) -> None:
        from channels.webhook_adapter import verify_hmac_signature

        assert verify_hmac_signature(b"data", "", "secret") is False

    def test_compute_signature_format(self) -> None:
        from channels.webhook_adapter import compute_hmac_signature

        sig = compute_hmac_signature(b"hello", "secret")
        assert sig.startswith("sha256=")
        assert len(sig) == 7 + 64  # 'sha256=' + 64 hex chars

    def test_compute_and_verify_round_trip(self) -> None:
        from channels.webhook_adapter import compute_hmac_signature, verify_hmac_signature

        payload = b"round-trip test payload"
        secret = "round-trip-secret"
        sig = compute_hmac_signature(payload, secret)
        assert verify_hmac_signature(payload, sig, secret) is True


# ══════════════════════════════════════════════════════════════════════════════
# 2. Webhook dispatcher tests (Task 8.8)
# ══════════════════════════════════════════════════════════════════════════════


class TestWebhookDispatcher:
    """Tests for dispatch_webhook outgoing delivery with retry logic."""

    @pytest.mark.asyncio
    async def test_dispatch_success_on_first_attempt(self) -> None:
        from channels.webhook_adapter import dispatch_webhook

        mock_resp = MagicMock()
        mock_resp.status_code = 200

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)

        with patch("channels.webhook_adapter.httpx.AsyncClient", return_value=mock_client):
            result = await dispatch_webhook(
                url="https://example.com/hook",
                event="test",
                payload={"key": "val"},
                secret="secret",
                retry_delays=[],  # no retries needed
            )

        assert result is True

    @pytest.mark.asyncio
    async def test_dispatch_retries_on_5xx(self) -> None:
        from channels.webhook_adapter import dispatch_webhook

        mock_resp_fail = MagicMock(status_code=500)
        mock_resp_ok = MagicMock(status_code=200)

        call_count = 0

        async def fake_post(*a, **kw):
            nonlocal call_count
            call_count += 1
            return mock_resp_ok if call_count >= 2 else mock_resp_fail

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = fake_post

        with (
            patch("channels.webhook_adapter.httpx.AsyncClient", return_value=mock_client),
            patch("asyncio.sleep", new=AsyncMock()),
        ):
            result = await dispatch_webhook(
                url="https://example.com/hook",
                event="test",
                payload={},
                secret="s",
                retry_delays=[0],  # one retry with 0s delay
            )

        assert result is True
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_dispatch_fails_after_all_retries(self) -> None:
        import httpx as _httpx

        from channels.webhook_adapter import dispatch_webhook

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(side_effect=_httpx.ConnectError("refused"))

        with (
            patch("channels.webhook_adapter.httpx.AsyncClient", return_value=mock_client),
            patch("asyncio.sleep", new=AsyncMock()),
        ):
            result = await dispatch_webhook(
                url="https://bad.example.com/hook",
                event="test",
                payload={},
                secret="s",
                retry_delays=[0, 0],  # 3 total attempts
            )

        assert result is False

    @pytest.mark.asyncio
    async def test_dispatch_to_all_skips_disabled(self) -> None:
        from channels.webhook_adapter import dispatch_to_all_webhooks

        wh_on = MagicMock(enabled=True, events=["pipeline.complete"], url="https://a.com", secret="s")
        wh_off = MagicMock(enabled=False, events=["pipeline.complete"], url="https://b.com", secret="s")
        wh_wrong = MagicMock(enabled=True, events=["other.event"], url="https://c.com", secret="s")

        dispatched_urls: list[str] = []

        async def fake_dispatch(url, event, payload, secret, **_kw):
            dispatched_urls.append(url)
            return True

        with patch("channels.webhook_adapter.dispatch_webhook", side_effect=fake_dispatch):
            await dispatch_to_all_webhooks(
                [wh_on, wh_off, wh_wrong], "pipeline.complete", {}
            )

        assert dispatched_urls == ["https://a.com"]


# ══════════════════════════════════════════════════════════════════════════════
# 3. Notification service tests (Task 8.10)
# ══════════════════════════════════════════════════════════════════════════════


class TestQuietHours:
    """Tests for quiet-hours suppression logic."""

    def _patch_now(self, t: time):
        """Patch datetime.now() inside notification_service."""
        mock_dt = MagicMock()
        mock_dt.now.return_value.time.return_value.replace.return_value = t
        return patch("services.notification_service.datetime", mock_dt)

    def test_in_quiet_hours_overnight_range(self) -> None:
        from services.notification_service import _is_quiet_hours

        # 22:00-07:00 quiet window; 23:30 is inside
        with (
            patch("services.notification_service.settings") as s,
            patch("services.notification_service.datetime") as dt,
        ):
            s.quiet_hours_start = "22:00"
            s.quiet_hours_end = "07:00"
            dt.now.return_value.time.return_value.replace.return_value = time(23, 30)
            assert _is_quiet_hours() is True

    def test_outside_quiet_hours(self) -> None:
        from services.notification_service import _is_quiet_hours

        with (
            patch("services.notification_service.settings") as s,
            patch("services.notification_service.datetime") as dt,
        ):
            s.quiet_hours_start = "22:00"
            s.quiet_hours_end = "07:00"
            dt.now.return_value.time.return_value.replace.return_value = time(12, 0)
            assert _is_quiet_hours() is False

    def test_quiet_hours_suppresses_pipeline_event(self) -> None:
        """During quiet hours, pipeline.complete should be suppressed."""
        from services.notification_service import notify

        with (
            patch("services.notification_service._is_quiet_hours", return_value=True),
            patch("services.notification_service._send_dashboard") as mock_dash,
            patch("services.notification_service._send_telegram") as mock_tg,
        ):
            asyncio.get_event_loop().run_until_complete(
                notify("pipeline.complete", "done")
            )
            mock_dash.assert_not_called()
            mock_tg.assert_not_called()

    def test_system_alert_not_suppressed_by_quiet_hours(self) -> None:
        """system.alert bypasses quiet hours when force=True."""
        from services.notification_service import notify

        mock_dash = AsyncMock()
        with (
            patch("services.notification_service._is_quiet_hours", return_value=True),
            patch(
                "services.notification_service._EVENT_CHANNEL_MAP",
                {"system.alert": "dashboard"},
            ),
            patch.dict(
                "services.notification_service._CHANNEL_DISPATCHERS",
                {"dashboard": mock_dash},
            ),
        ):
            asyncio.get_event_loop().run_until_complete(
                notify("system.alert", "alert!", force=True)
            )
            mock_dash.assert_awaited_once()


# ══════════════════════════════════════════════════════════════════════════════
# 4. Channel router tests (Task 8.1 & 8.11)
# ══════════════════════════════════════════════════════════════════════════════


class TestChannelRouter:
    """Tests for ChannelRouter message routing and user resolution."""

    @pytest.mark.asyncio
    async def test_unlinked_user_returns_error_reply(self) -> None:
        from services.channel_router import ChannelRouter, InboundMessage

        router = ChannelRouter()

        with (
            patch("services.channel_router._resolve_user", return_value=None),
            patch.object(router, "_log_message", new=AsyncMock()),
        ):
            msg = InboundMessage(
                channel="telegram",
                channel_user_id="999",
                content="hello",
            )
            result = await router.route(msg, _mock_db())

        assert "not linked" in result.reply.lower()
        assert result.user_id is None

    @pytest.mark.asyncio
    async def test_known_user_routes_to_orchestrator(self) -> None:
        import services.orchestrator as orch
        from services.channel_router import ChannelRouter, InboundMessage

        router = ChannelRouter()
        user = _mock_user()

        mock_response = MagicMock()
        mock_response.message.content = "Hello!"
        mock_response.session_id = "session-1"
        mock_response.context = {}

        mock_session = MagicMock()
        mock_session.id = "sess-uuid"

        with (
            patch("services.channel_router._resolve_user", return_value=user),
            patch.object(router, "_log_message", new=AsyncMock()),
            patch.object(router, "_get_or_create_session", new=AsyncMock(return_value=mock_session)),
            patch("services.orchestrator.chat", new=AsyncMock(return_value=mock_response)),
        ):
            msg = InboundMessage(
                channel="telegram",
                channel_user_id="123",
                content="do something",
            )
            result = await router.route(msg, _mock_db())

        assert result.reply == "Hello!"
        assert result.user_id == str(user.id)

    @pytest.mark.asyncio
    async def test_orchestrator_exception_returns_error_reply(self) -> None:
        from services.channel_router import ChannelRouter, InboundMessage

        router = ChannelRouter()
        user = _mock_user()

        mock_session = MagicMock()
        mock_session.id = "sess-uuid"

        with (
            patch("services.channel_router._resolve_user", return_value=user),
            patch.object(router, "_log_message", new=AsyncMock()),
            patch.object(router, "_get_or_create_session", new=AsyncMock(return_value=mock_session)),
            patch("services.orchestrator.chat", new=AsyncMock(side_effect=RuntimeError("boom"))),
        ):
            msg = InboundMessage(
                channel="whatsapp",
                channel_user_id="555@s.whatsapp.net",
                content="trigger error",
            )
            result = await router.route(msg, _mock_db())

        assert "error" in result.reply.lower()

    @pytest.mark.asyncio
    async def test_message_logged_for_unknown_user(self) -> None:
        from services.channel_router import ChannelRouter, InboundMessage

        router = ChannelRouter()
        logged: list[dict] = []

        async def capture_log(**kwargs):
            logged.append(kwargs)

        with (
            patch("services.channel_router._resolve_user", return_value=None),
            patch.object(router, "_log_message", side_effect=capture_log),
        ):
            msg = InboundMessage(
                channel="webhook",
                channel_user_id="hook-1",
                content="ping",
            )
            await router.route(msg, _mock_db())

        assert len(logged) == 1
        assert logged[0]["direction"] == "inbound"

    @pytest.mark.asyncio
    async def test_message_logged_both_directions_for_known_user(self) -> None:
        from services.channel_router import ChannelRouter, InboundMessage

        router = ChannelRouter()
        user = _mock_user()
        logged: list[dict] = []

        async def capture_log(**kwargs):
            logged.append(kwargs)

        mock_response = MagicMock()
        mock_response.message.content = "ok"
        mock_response.session_id = "sid"
        mock_response.context = {}

        mock_session = MagicMock()
        mock_session.id = "sess-uuid"

        with (
            patch("services.channel_router._resolve_user", return_value=user),
            patch.object(router, "_log_message", side_effect=capture_log),
            patch.object(router, "_get_or_create_session", new=AsyncMock(return_value=mock_session)),
            patch("services.orchestrator.chat", new=AsyncMock(return_value=mock_response)),
        ):
            msg = InboundMessage(channel="telegram", channel_user_id="42", content="hi")
            await router.route(msg, _mock_db())

        directions = [l["direction"] for l in logged]
        assert "inbound" in directions
        assert "outbound" in directions


# ══════════════════════════════════════════════════════════════════════════════
# 5. Telegram adapter role checks (Task 8.2, 8.3)
# ══════════════════════════════════════════════════════════════════════════════


class TestTelegramAdapter:
    """Unit tests for TelegramAdapter role-based access control."""

    def _make_update(self, chat_id: str, text: str = "") -> MagicMock:
        update = MagicMock()
        update.effective_chat.id = chat_id
        update.message.text = text
        update.message.reply_text = AsyncMock()
        return update

    @pytest.mark.asyncio
    async def test_require_role_denies_unlinked_user(self) -> None:
        from channels.telegram_adapter import TelegramAdapter

        adapter = TelegramAdapter()
        update = self._make_update("999")

        with patch.object(adapter, "_get_db_user", return_value=None):
            result = await adapter._require_role(update, {"admin"})

        assert result is False
        update.message.reply_text.assert_awaited_once()
        assert "not linked" in update.message.reply_text.call_args.args[0].lower()

    @pytest.mark.asyncio
    async def test_require_role_denies_wrong_role(self) -> None:
        from channels.telegram_adapter import TelegramAdapter

        adapter = TelegramAdapter()
        update = self._make_update("123")
        user = _mock_user(role="user")

        with patch.object(adapter, "_get_db_user", return_value=user):
            result = await adapter._require_role(update, {"admin"})

        assert result is False
        update.message.reply_text.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_require_role_grants_correct_role(self) -> None:
        from channels.telegram_adapter import TelegramAdapter

        adapter = TelegramAdapter()
        update = self._make_update("123")
        user = _mock_user(role="admin")

        with patch.object(adapter, "_get_db_user", return_value=user):
            result = await adapter._require_role(update, {"admin", "operator"})

        assert result is True
        update.message.reply_text.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_cmd_agents_denied_for_regular_user(self) -> None:
        from channels.telegram_adapter import TelegramAdapter

        adapter = TelegramAdapter()
        update = self._make_update("123")
        user = _mock_user(role="user")

        with patch.object(adapter, "_get_db_user", return_value=user):
            await adapter._cmd_agents(update, MagicMock())

        # Role check should have sent a denial reply
        update.message.reply_text.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_cmd_start_shows_welcome_for_linked_user(self) -> None:
        from channels.telegram_adapter import TelegramAdapter

        adapter = TelegramAdapter()
        update = self._make_update("42")
        user = _mock_user(role="operator")

        with patch.object(adapter, "_get_db_user", return_value=user):
            await adapter._cmd_start(update, MagicMock())

        update.message.reply_text.assert_awaited_once()
        call_text = update.message.reply_text.call_args.args[0]
        assert "Welcome back" in call_text

    @pytest.mark.asyncio
    async def test_cmd_start_shows_link_prompt_for_unlinked(self) -> None:
        from channels.telegram_adapter import TelegramAdapter

        adapter = TelegramAdapter()
        update = self._make_update("99")

        with patch.object(adapter, "_get_db_user", return_value=None):
            await adapter._cmd_start(update, MagicMock())

        call_text = update.message.reply_text.call_args.args[0]
        assert "not linked" in call_text.lower() or "chat ID" in call_text


# ══════════════════════════════════════════════════════════════════════════════
# 6. Notification convenience wrappers (Task 8.10)
# ══════════════════════════════════════════════════════════════════════════════


class TestNotificationWrappers:
    """Tests for notify_pipeline_complete, _failed, notify_system_alert."""

    @pytest.mark.asyncio
    async def test_notify_pipeline_complete_calls_notify(self) -> None:
        from services import notification_service

        with patch.object(
            notification_service, "notify", new=AsyncMock()
        ) as mock_notify:
            await notification_service.notify_pipeline_complete("pipe-1", "My Pipeline")

        mock_notify.assert_awaited_once()
        args = mock_notify.call_args
        assert args.args[0] == "pipeline.complete"
        assert "My Pipeline" in args.args[1]

    @pytest.mark.asyncio
    async def test_notify_pipeline_failed_includes_reason(self) -> None:
        from services import notification_service

        with patch.object(
            notification_service, "notify", new=AsyncMock()
        ) as mock_notify:
            await notification_service.notify_pipeline_failed(
                "pipe-2", "Bad Pipeline", "OOM"
            )

        args = mock_notify.call_args
        assert "OOM" in args.args[1]

    @pytest.mark.asyncio
    async def test_notify_system_alert_uses_force(self) -> None:
        from services import notification_service

        with patch.object(
            notification_service, "notify", new=AsyncMock()
        ) as mock_notify:
            await notification_service.notify_system_alert("disk full", "95% used")

        _, kwargs = mock_notify.call_args
        assert kwargs.get("force") is True
