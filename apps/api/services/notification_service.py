"""
services/notification_service.py — Multi-channel notification delivery.
Task 8.10

Dispatches event notifications across enabled channels (dashboard pub/sub,
Telegram, WhatsApp) while honouring quiet-hours configuration.

Event types:
    pipeline.complete   — notify_pipeline_complete channels
    pipeline.failed     — notify_pipeline_failed channels
    system.alert        — notify_system_alert channels

Quiet hours: notifications are suppressed (except system.alert on admin channels)
between quiet_hours_start and quiet_hours_end in local time.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time
from typing import Any

from core.config import settings

logger = logging.getLogger(__name__)

# ── Event → config key mapping ────────────────────────────────────────────────

_EVENT_CHANNEL_MAP: dict[str, str] = {
    "pipeline.complete": settings.notify_pipeline_complete,
    "pipeline.failed": settings.notify_pipeline_failed,
    "system.alert": settings.notify_system_alert,
}

# ── Quiet hours ───────────────────────────────────────────────────────────────


def _parse_hhmm(value: str) -> time:
    """Parse 'HH:MM' → datetime.time."""
    h, m = value.split(":")
    return time(int(h), int(m))


def _is_quiet_hours() -> bool:
    """Return True if the current local time falls within configured quiet hours."""
    try:
        start = _parse_hhmm(settings.quiet_hours_start)
        end = _parse_hhmm(settings.quiet_hours_end)
    except (ValueError, AttributeError):
        return False

    now = datetime.now().time().replace(second=0, microsecond=0)

    # Handles overnight ranges like 22:00 – 07:00
    if start <= end:
        return start <= now <= end
    return now >= start or now <= end


# ── Channel dispatchers ───────────────────────────────────────────────────────


async def _send_dashboard(event: str, message: str, payload: dict[str, Any]) -> None:
    """Publish notification to Redis channel `notifications:dashboard`."""
    import json

    from core.redis_client import get_redis

    redis = await get_redis()
    data = json.dumps({"event": event, "message": message, "payload": payload})
    await redis.publish("notifications:dashboard", data)
    logger.debug("Dashboard notification published: %s", event)


async def _send_telegram(message: str) -> None:
    """Send notification via Telegram to the configured admin chat ID."""
    if not settings.telegram_enabled or not settings.telegram_bot_token:
        return
    if not settings.telegram_admin_chat_id:
        logger.warning("telegram_admin_chat_id not configured — skipping Telegram notify.")
        return

    try:
        from telegram import Bot

        bot = Bot(token=settings.telegram_bot_token)
        await bot.send_message(
            chat_id=settings.telegram_admin_chat_id,
            text=message,
            parse_mode="Markdown",
        )
        logger.debug("Telegram notification sent.")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Telegram notification failed: %s", exc)


async def _send_whatsapp(message: str) -> None:
    """
    Send notification to WhatsApp admin JID via the sidecar's Redis channel.

    The sidecar subscribes to `wa:outgoing` and forwards messages to WhatsApp.
    """
    if not settings.whatsapp_enabled or not settings.whatsapp_admin_jid:
        return

    import json

    from core.redis_client import get_redis

    redis = await get_redis()
    payload = json.dumps({"jid": settings.whatsapp_admin_jid, "text": message})
    await redis.publish("wa:outgoing", payload)
    logger.debug("WhatsApp notification enqueued.")


async def _send_email(message: str, **_kwargs) -> None:
    """Send notification via email (Issue #22)."""
    from services.email_service import send_alert  # lazy import

    subject = "[Agents Orchestrator] System Notification"
    await send_alert(subject=subject, body_text=message)


# ── Main dispatcher ───────────────────────────────────────────────────────────

_CHANNEL_DISPATCHERS = {
    "dashboard": _send_dashboard,
    "telegram": _send_telegram,
    "whatsapp": _send_whatsapp,
    "email": _send_email,
}


async def notify(
    event: str,
    message: str,
    payload: dict[str, Any] | None = None,
    *,
    force: bool = False,
) -> None:
    """
    Send *message* to all channels registered for *event*.

    Parameters
    ----------
    event:   event type key, e.g. ``"pipeline.complete"``
    message: human-readable notification text
    payload: additional structured data attached to dashboard/webhook events
    force:   bypass quiet-hours check (use for critical system alerts)
    """
    if payload is None:
        payload = {}

    # System alerts are never suppressed by quiet hours
    if not force and event != "system.alert" and _is_quiet_hours():
        logger.info("Notification suppressed (quiet hours): %s", event)
        return

    channels_str = _EVENT_CHANNEL_MAP.get(event, "")
    channel_names = [c.strip() for c in channels_str.split(",") if c.strip()]

    tasks: list[asyncio.Task] = []
    for ch in channel_names:
        # Re-resolve dispatcher at call time to respect monkeypatching in tests
        dispatcher = _CHANNEL_DISPATCHERS.get(ch)
        if dispatcher is None:
            logger.warning("Unknown notification channel: %s", ch)
            continue

        if ch == "dashboard":
            tasks.append(
                asyncio.create_task(dispatcher(event, message, payload))  # type: ignore[arg-type]
            )
        else:
            tasks.append(asyncio.create_task(dispatcher(message)))  # type: ignore[arg-type]

    if tasks:
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for ch, result in zip(channel_names, results):
            if isinstance(result, Exception):
                logger.error("Notification channel %s failed: %s", ch, result)


# ── Convenience wrappers ──────────────────────────────────────────────────────


async def notify_pipeline_complete(pipeline_id: str, name: str) -> None:
    await notify(
        "pipeline.complete",
        f"✅ Pipeline *{name}* completed successfully.",
        {"pipeline_id": pipeline_id, "name": name},
    )


async def notify_pipeline_failed(pipeline_id: str, name: str, reason: str = "") -> None:
    reason_part = f"\nReason: {reason}" if reason else ""
    await notify(
        "pipeline.failed",
        f"❌ Pipeline *{name}* failed.{reason_part}",
        {"pipeline_id": pipeline_id, "name": name, "reason": reason},
    )


async def notify_system_alert(message: str, detail: str = "") -> None:
    await notify(
        "system.alert",
        f"🚨 *System Alert*\n{message}" + (f"\n{detail}" if detail else ""),
        {"detail": detail},
        force=True,
    )
