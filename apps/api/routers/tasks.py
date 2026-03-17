"""
routers/tasks.py — Task list, detail, retry, and priority endpoints.

Task 6.11:
  GET   /tasks               — list tasks (filter by pipeline_id, status)
  GET   /tasks/{id}          — task detail
  POST  /tasks/{id}/retry    — retry a failed task
Issue #43:
  PATCH /tasks/{id}/priority — update task priority (1=highest, 10=lowest)
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.dependencies import get_current_user
from models.pipeline import Pipeline
from models.task import Task
from models.user import User
from schemas.pipeline import TaskResponse, TaskRetryRequest
from services import pipeline_engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tasks", tags=["tasks"])


# ── Helper ─────────────────────────────────────────────────────────────────────


async def _get_task_or_404(task_id: uuid.UUID, db: AsyncSession) -> Task:
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


# ── Task endpoints (Task 6.11) ────────────────────────────────────────────────


@router.get("", response_model=list[TaskResponse])
async def list_tasks(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    response: Response,
    pipeline_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Task]:
    """List tasks with optional pipeline_id and status filters.

    Returns ``X-Total-Count`` header for pagination. (Issue #25)
    """
    count_q = select(func.count()).select_from(Task)
    query = (
        select(Task)
        .order_by(Task.pipeline_id, Task.priority, Task.created_at)
        .limit(limit)
        .offset(offset)
    )
    if pipeline_id is not None:
        count_q = count_q.where(Task.pipeline_id == pipeline_id)
        query = query.where(Task.pipeline_id == pipeline_id)
    if status_filter:
        count_q = count_q.where(Task.status == status_filter)
        query = query.where(Task.status == status_filter)

    total = (await db.execute(count_q)).scalar_one()
    response.headers["X-Total-Count"] = str(total)
    result = await db.execute(query)
    return list(result.scalars().all())


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Task:
    """Get task detail including result and timing stats."""
    return await _get_task_or_404(task_id, db)


@router.post("/{task_id}/retry", response_model=TaskResponse)
async def retry_task(
    task_id: uuid.UUID,
    payload: TaskRetryRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Task:
    """
    Retry a failed task. Resets status to pending and re-queues execution.
    The parent pipeline must not be in a terminal state.
    """
    task = await _get_task_or_404(task_id, db)

    if task.status not in ("failed", "cancelled"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot retry task with status '{task.status}'",
        )
    if task.attempts >= task.max_attempts:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task has reached max attempts ({task.max_attempts})",
        )

    # Ensure the parent pipeline is not terminal
    pipe_result = await db.execute(
        select(Pipeline).where(Pipeline.id == task.pipeline_id)
    )
    pipeline = pipe_result.scalar_one_or_none()
    if pipeline and pipeline.status in ("completed", "cancelled"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot retry task — pipeline is '{pipeline.status}'",
        )

    if payload.reset_result:
        task.result = None
    task.status = "pending"
    task.started_at = None
    task.completed_at = None
    await db.commit()

    # Execute asynchronously in background
    asyncio.create_task(
        pipeline_engine._execute_task_with_feedback(task, db),
        name=f"task-retry-{task_id}",
    )

    await db.refresh(task)
    return task


# ── Priority update (Issue #43) ────────────────────────────────────────────────


class TaskPriorityUpdate(BaseModel):
    priority: int = Field(..., ge=1, le=10, description="Priority: 1=highest, 10=lowest")


@router.patch("/{task_id}/priority", response_model=TaskResponse)
async def update_task_priority(
    task_id: uuid.UUID,
    payload: TaskPriorityUpdate,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Task:
    """Update the execution priority of a pending task.

    Priority range: 1 (highest) to 10 (lowest). Only pending tasks can be
    reprioritised — running or completed tasks are rejected with 409.
    """
    task = await _get_task_or_404(task_id, db)
    if task.status not in ("pending",):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reprioritise a task with status '{task.status}'",
        )
    task.priority = payload.priority
    await db.commit()
    await db.refresh(task)
    logger.info("Task %s priority updated → %d", task_id, payload.priority)
    return task

