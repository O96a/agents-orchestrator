"""
services/channel_router.py — Unified channel message router.
Task 8.1

Authenticates inbound messages from any channel (Telegram, WhatsApp, webhook),
resolves the platform user to a DB User record using channel_ids JSON, determines
their role, and dispatches to the orchestrator or a specific agent.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from models.message import Message
from models.user import User

logger = logging.getLogger(__name__)

# ── Channel identifiers ───────────────────────────────────────────────────────

CHANNEL_TELEGRAM = "telegram"
CHANNEL_WHATSAPP = "whatsapp"
CHANNEL_WEBHOOK = "webhook"
CHANNEL_CLI = "cli"

# ── Data classes ──────────────────────────────────────────────────────────────


@dataclass
class InboundMessage:
    """Normalised inbound message arriving from any channel."""

    channel: str                    # e.g. "telegram", "whatsapp"
    channel_user_id: str            # platform-specific ID (chat_id, JID…)
    content: str                    # raw text content
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RouteResult:
    """Result returned to the channel adapter after routing."""

    reply: str
    user_id: str | None = None
    pipeline_id: str | None = None
    session_id: str | None = None


# ── Resolver ──────────────────────────────────────────────────────────────────


async def _resolve_user(
    db: AsyncSession,
    channel: str,
    channel_user_id: str,
) -> User | None:
    """Look up DB User whose channel_ids[channel] == channel_user_id."""
    stmt = select(User).where(
        User.channel_ids[channel].astext == channel_user_id,
        User.status == "active",
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


# ── Main router ───────────────────────────────────────────────────────────────


class ChannelRouter:
    """Routes normalised inbound messages to the orchestrator."""

    def __init__(self) -> None:
        pass  # orchestrator is called via module-level functions

    async def _get_or_create_session(
        self,
        db: AsyncSession,
        user_id: str,
        channel: str,
    ):
        """
        Return the active OrchestratorSession for this user+channel pair.

        Session IDs are cached in Redis under key
        ``channel:session:{channel}:{user_id}`` (TTL: 24 h).
        """
        import uuid

        import services.orchestrator as orch
        from core.redis_client import get_redis

        redis = await get_redis()
        redis_key = f"channel:session:{channel}:{user_id}"

        raw = await redis.get(redis_key)
        if raw:
            try:
                session_id = uuid.UUID(raw.decode())
                session = await orch.get_session(db, session_id, uuid.UUID(user_id))
                if session:
                    return session
            except Exception:  # noqa: BLE001
                pass  # stale key — create a new session below

        # Create a new session
        session = await orch.create_session(
            db,
            uuid.UUID(user_id),
            title=f"Channel session ({channel})",
        )
        await redis.setex(redis_key, settings.redis_session_ttl, str(session.id))
        return session

    async def route(
        self,
        message: InboundMessage,
        db: AsyncSession,
    ) -> RouteResult:
        """
        1. Resolve channel user → DB User.
        2. Log message to `messages` table.
        3. Route to orchestrator (or return error if user unknown/suspended).
        """
        user = await _resolve_user(db, message.channel, message.channel_user_id)

        # Log inbound message regardless of auth outcome
        await self._log_message(
            db=db,
            channel=message.channel,
            channel_user_id=message.channel_user_id,
            user_id=str(user.id) if user else None,
            agent_id=None,
            direction="inbound",
            content=message.content,
            metadata=message.metadata,
        )

        if user is None:
            logger.warning(
                "Unlinked channel user %s on %s",
                message.channel_user_id,
                message.channel,
            )
            return RouteResult(
                reply=(
                    "Your account is not linked. "
                    "Ask an admin to link your platform ID."
                )
            )

        # Get or create orchestrator session
        try:
            session = await self._get_or_create_session(
                db, str(user.id), message.channel
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Session creation error for user %s: %s", user.id, exc)
            return RouteResult(
                reply="An internal error occurred. Please try again later.",
                user_id=str(user.id),
            )

        # Dispatch to orchestrator chat
        try:
            import services.orchestrator as orch

            response = await orch.chat(
                session_id=session.id,
                user_id=user.id,
                user_message=message.content,
                db=db,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Orchestrator error for user %s: %s", user.id, exc)
            return RouteResult(
                reply="An internal error occurred. Please try again later.",
                user_id=str(user.id),
            )

        reply_text = response.message.content if response.message else ""
        pipeline_id = response.context.get("pipeline_id") if hasattr(response, "context") else None

        # Log outbound reply
        await self._log_message(
            db=db,
            channel=message.channel,
            channel_user_id=message.channel_user_id,
            user_id=str(user.id),
            agent_id=None,
            direction="outbound",
            content=reply_text,
            metadata={},
        )

        return RouteResult(
            reply=reply_text,
            user_id=str(user.id),
            pipeline_id=pipeline_id,
            session_id=str(response.session_id),
        )

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _log_message(
        self,
        db: AsyncSession,
        channel: str,
        channel_user_id: str,
        user_id: str | None,
        agent_id: str | None,
        direction: str,
        content: str,
        metadata: dict[str, Any],
    ) -> None:
        """Persist channel message to `messages` table (Task 8.11)."""
        import uuid

        msg = Message(
            id=uuid.uuid4(),
            channel=channel[:20],
            channel_user_id=channel_user_id[:200],
            user_id=uuid.UUID(user_id) if user_id else None,
            agent_id=uuid.UUID(agent_id) if agent_id else None,
            direction=direction,
            content=content,
            metadata_=metadata,
        )
        db.add(msg)
        try:
            await db.commit()
        except Exception:  # noqa: BLE001
            await db.rollback()


# ── Module-level singleton ────────────────────────────────────────────────────

_router: ChannelRouter | None = None


def get_channel_router() -> ChannelRouter:
    global _router
    if _router is None:
        _router = ChannelRouter()
    return _router
