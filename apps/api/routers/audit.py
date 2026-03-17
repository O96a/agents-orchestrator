"""
routers/audit.py — Audit log query endpoints (issue #9).

GET /audit/logs                    — paginated log with filters
GET /audit/agents/{id}             — agent activity timeline
GET /audit/pipelines/{id}          — pipeline activity timeline
GET /audit/users/{id}              — user activity timeline
GET /audit/export                  — CSV or JSON export
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.dependencies import get_current_user, require_operator
from models.audit_log import AuditLog
from models.user import User
from schemas.audit import AuditLogPage, AuditLogResponse

router = APIRouter(prefix="/audit", tags=["audit"])


def _base_query(
    user_id: uuid.UUID | None = None,
    actor_type: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
):
    q = select(AuditLog)
    if user_id is not None:
        q = q.where(AuditLog.user_id == user_id)
    if actor_type is not None:
        q = q.where(AuditLog.actor_type == actor_type)
    if action is not None:
        q = q.where(AuditLog.action == action)
    if resource_type is not None:
        q = q.where(AuditLog.resource_type == resource_type)
    if resource_id is not None:
        q = q.where(AuditLog.resource_id == resource_id)
    if since is not None:
        q = q.where(AuditLog.timestamp >= since)
    if until is not None:
        q = q.where(AuditLog.timestamp <= until)
    return q


@router.get("/logs", response_model=AuditLogPage)
async def list_audit_logs(
    _: Annotated[User, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: uuid.UUID | None = None,
    actor_type: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> AuditLogPage:
    """List audit logs with optional filters (operator/admin only)."""
    base = _base_query(user_id, actor_type, action, resource_type, resource_id, since, until)

    total_result = await db.execute(select(func.count()).select_from(base.subquery()))
    total = total_result.scalar_one()

    items_result = await db.execute(
        base.order_by(AuditLog.timestamp.desc()).limit(limit).offset(offset)
    )
    items = list(items_result.scalars().all())

    return AuditLogPage(
        items=[AuditLogResponse.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/agents/{agent_id}", response_model=list[AuditLogResponse])
async def agent_timeline(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(50, ge=1, le=200),
) -> list[AuditLogResponse]:
    """Activity timeline for a specific agent."""
    result = await db.execute(
        select(AuditLog)
        .where(AuditLog.resource_type == "agent", AuditLog.resource_id == agent_id)
        .order_by(AuditLog.timestamp.desc())
        .limit(limit)
    )
    return [AuditLogResponse.model_validate(r) for r in result.scalars().all()]


@router.get("/pipelines/{pipeline_id}", response_model=list[AuditLogResponse])
async def pipeline_timeline(
    pipeline_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(50, ge=1, le=200),
) -> list[AuditLogResponse]:
    """Activity timeline for a specific pipeline."""
    result = await db.execute(
        select(AuditLog)
        .where(AuditLog.resource_type == "pipeline", AuditLog.resource_id == pipeline_id)
        .order_by(AuditLog.timestamp.desc())
        .limit(limit)
    )
    return [AuditLogResponse.model_validate(r) for r in result.scalars().all()]


@router.get("/users/{user_id_path}", response_model=list[AuditLogResponse])
async def user_timeline(
    user_id_path: uuid.UUID,
    _: Annotated[User, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(50, ge=1, le=200),
) -> list[AuditLogResponse]:
    """Activity timeline for a specific user (operator/admin only)."""
    result = await db.execute(
        select(AuditLog)
        .where(AuditLog.user_id == user_id_path)
        .order_by(AuditLog.timestamp.desc())
        .limit(limit)
    )
    return [AuditLogResponse.model_validate(r) for r in result.scalars().all()]


@router.get("/export")
async def export_logs(
    _: Annotated[User, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    fmt: str = Query("json", pattern="^(json|csv)$"),
    user_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    action: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(10_000, ge=1, le=100_000),
) -> Response:
    """Export audit logs as JSON or CSV (operator/admin only)."""
    base = _base_query(user_id, None, action, resource_type, None, since, until)
    result = await db.execute(
        base.order_by(AuditLog.timestamp.desc()).limit(limit)
    )
    rows = [AuditLogResponse.model_validate(r) for r in result.scalars().all()]

    if fmt == "csv":
        buf = io.StringIO()
        fields = list(AuditLogResponse.model_fields.keys())
        writer = csv.DictWriter(buf, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: (str(v) if v is not None else "") for k, v in row.model_dump().items()}
            )
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=audit_logs.csv"},
        )

    # JSON
    return Response(
        content=json.dumps([r.model_dump(mode="json") for r in rows], default=str),
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=audit_logs.json"},
    )
