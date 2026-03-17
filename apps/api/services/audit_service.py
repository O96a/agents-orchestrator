"""
services/audit_service.py — Write audit log entries (issue #9).

Provides a simple async helper that other routers and services can call to
record auditable events without coupling to the HTTP request lifecycle.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from models.audit_log import AuditLog

logger = logging.getLogger(__name__)


async def log_event(
    db: AsyncSession,
    action: str,
    *,
    user_id: uuid.UUID | str | None = None,
    actor_type: str = "user",
    resource_type: str | None = None,
    resource_id: uuid.UUID | str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> None:
    """Persist one audit-log record.

    Errors are swallowed so a logging failure never breaks the calling
    request — the audit log is best-effort for availability, not for
    integrity.
    """
    try:
        if isinstance(user_id, str):
            user_id = uuid.UUID(user_id) if user_id else None
        if isinstance(resource_id, str):
            resource_id = uuid.UUID(resource_id) if resource_id else None

        entry = AuditLog(
            action=action,
            user_id=user_id,
            actor_type=actor_type,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.add(entry)
        await db.commit()
    except Exception as exc:
        logger.error("audit_service.log_event failed: %s", exc)
        try:
            await db.rollback()
        except Exception:
            pass
