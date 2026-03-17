"""
routers/pipelines.py — Pipeline CRUD, DAG creation, rerun, result, and WebSocket.

Task 6.10:
  GET    /pipelines              — list pipelines (filterable by status)
  POST   /pipelines              — create from natural language (auto-decompose)
  POST   /pipelines/from-dag     — create from explicit DAG
  GET    /pipelines/{id}         — get pipeline detail with tasks
  DELETE /pipelines/{id}         — cancel a pipeline
  POST   /pipelines/{id}/rerun   — rerun a pipeline
  GET    /pipelines/{id}/result  — get assembled result
  WS     /ws/pipelines/{id}      — real-time status updates
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.database import get_db
from core.dependencies import get_current_user
from core.redis_client import get_redis, pubsub_context
from models.pipeline import Pipeline, PipelineTemplate
from models.task import Task
from models.user import User
from schemas.pipeline import (
    PipelineCreate,
    PipelineFromDagRequest,
    PipelineResponse,
    PipelineRerunRequest,
    PipelineSummaryResponse,
    PipelineTemplateCreate,
    PipelineTemplateResponse,
)
from services import pipeline_engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/pipelines", tags=["pipelines"])


# ── Helper ─────────────────────────────────────────────────────────────────────


async def _get_pipeline_or_404(pipeline_id: uuid.UUID, db: AsyncSession) -> Pipeline:
    result = await db.execute(
        select(Pipeline)
        .where(Pipeline.id == pipeline_id)
        .options(selectinload(Pipeline.tasks))
    )
    pipeline = result.scalar_one_or_none()
    if not pipeline:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline not found")
    return pipeline


# ── Pipeline CRUD (Task 6.10) ─────────────────────────────────────────────────


@router.get("", response_model=list[PipelineSummaryResponse])
async def list_pipelines(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    response: Response,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[PipelineSummaryResponse]:
    """List pipelines newest-first. Optionally filter by status tab.

    Returns ``X-Total-Count`` header with the total count for pagination. (Issue #25)
    """
    count_q = select(func.count()).select_from(Pipeline)
    if status_filter:
        count_q = count_q.where(Pipeline.status == status_filter)
    total = (await db.execute(count_q)).scalar_one()
    response.headers["X-Total-Count"] = str(total)

    query = select(
        Pipeline,
        func.count(Task.id).label("task_count"),
    ).outerjoin(Task, Task.pipeline_id == Pipeline.id).group_by(Pipeline.id).order_by(
        Pipeline.created_at.desc()
    ).limit(limit).offset(offset)
    if status_filter:
        query = query.where(Pipeline.status == status_filter)
    result = await db.execute(query)
    rows = result.all()

    return [
        PipelineSummaryResponse(
            id=p.id,
            name=p.name,
            user_input=p.user_input,
            status=p.status,
            channel=p.channel,
            task_count=task_count,
            created_at=p.created_at,
            started_at=p.started_at,
            completed_at=p.completed_at,
        )
        for p, task_count in rows
    ]


@router.post("", response_model=PipelineResponse, status_code=status.HTTP_201_CREATED)
async def create_pipeline(
    payload: PipelineCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PipelineResponse:
    """
    Create a pipeline from a natural language prompt.
    The engine automatically decomposes it into a multi-step DAG plan.
    """
    plan = await pipeline_engine.decompose(payload.user_input)

    pipeline = await pipeline_engine.dispatch_pipeline(
        db=db,
        user_input=payload.user_input,
        user_id=current_user.id,
        plan=plan,
        channel=payload.channel,
        channel_user_id=payload.channel_user_id,
        template_id=payload.template_id,
    )

    pipeline_engine.start_pipeline(pipeline.id)

    # Reload with tasks for response
    return await _get_pipeline_or_404(pipeline.id, db)


@router.post("/from-dag", response_model=PipelineResponse, status_code=status.HTTP_201_CREATED)
async def create_pipeline_from_dag(
    payload: PipelineFromDagRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PipelineResponse:
    """Create a pipeline from an explicitly provided DAG of steps."""
    # Validate for circular dependencies
    from schemas.orchestrator import PipelineStep

    steps_for_check = [
        PipelineStep(
            id=s.id,
            role=s.role,
            description=s.description,
            inputs=s.depends_on,
        )
        for s in payload.steps
    ]
    if pipeline_engine.detect_circular_deps(steps_for_check):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Circular dependency detected in step definitions",
        )

    pipeline = await pipeline_engine.dispatch_pipeline_from_dag(
        db=db,
        user_input=payload.user_input,
        user_id=current_user.id,
        name=payload.name,
        steps=payload.steps,
        channel=payload.channel,
        channel_user_id=payload.channel_user_id,
    )

    pipeline_engine.start_pipeline(pipeline.id)
    return await _get_pipeline_or_404(pipeline.id, db)


@router.get("/{pipeline_id}", response_model=PipelineResponse)
async def get_pipeline(
    pipeline_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PipelineResponse:
    """Get pipeline detail including all tasks."""
    return await _get_pipeline_or_404(pipeline_id, db)


class PipelineUpdate(BaseModel):
    name: str | None = None
    user_input: str | None = None


@router.patch("/{pipeline_id}", response_model=PipelineSummaryResponse)
async def update_pipeline(
    pipeline_id: uuid.UUID,
    payload: PipelineUpdate,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PipelineSummaryResponse:
    """Update a pipeline's name or description. Only allowed when not running/pending."""
    pipeline = await _get_pipeline_or_404(pipeline_id, db)
    if pipeline.status in ("running", "pending"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot edit a pipeline with status '{pipeline.status}'",
        )
    if payload.name is not None:
        pipeline.name = payload.name
    if payload.user_input is not None:
        pipeline.user_input = payload.user_input
    await db.commit()
    await db.refresh(pipeline)
    count_result = await db.execute(select(func.count()).where(Task.pipeline_id == pipeline.id))
    task_count = count_result.scalar_one() or 0
    return PipelineSummaryResponse(
        id=pipeline.id,
        name=pipeline.name,
        user_input=pipeline.user_input,
        status=pipeline.status,
        channel=pipeline.channel,
        task_count=task_count,
        created_at=pipeline.created_at,
        started_at=pipeline.started_at,
        completed_at=pipeline.completed_at,
    )


@router.delete("/{pipeline_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def cancel_pipeline(
    pipeline_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    """Cancel a running or pending pipeline."""
    pipeline = await _get_pipeline_or_404(pipeline_id, db)
    if pipeline.status in ("completed", "cancelled", "failed"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel a pipeline with status '{pipeline.status}'",
        )
    await pipeline_engine.cancel_pipeline(pipeline, db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{pipeline_id}/rerun", response_model=PipelineResponse)
async def rerun_pipeline(
    pipeline_id: uuid.UUID,
    payload: PipelineRerunRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PipelineResponse:
    """Rerun a completed, failed, or cancelled pipeline."""
    pipeline = await _get_pipeline_or_404(pipeline_id, db)
    if pipeline.status in ("pending", "running"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pipeline is already running or pending",
        )
    await pipeline_engine.rerun_pipeline(pipeline, db, reset_tasks=payload.reset_tasks)
    return await _get_pipeline_or_404(pipeline_id, db)


@router.get("/{pipeline_id}/result")
async def get_pipeline_result(
    pipeline_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Get the assembled final result of a completed pipeline."""
    pipeline = await _get_pipeline_or_404(pipeline_id, db)
    if pipeline.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Pipeline is not completed (status: '{pipeline.status}')",
        )
    return {"pipeline_id": str(pipeline.id), "result": pipeline.result}


# ── Pipeline templates ────────────────────────────────────────────────────────


templates_router = APIRouter(prefix="/pipeline-templates", tags=["pipeline-templates"])


@templates_router.get("", response_model=list[PipelineTemplateResponse])
async def list_pipeline_templates(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[PipelineTemplate]:
    result = await db.execute(
        select(PipelineTemplate).order_by(PipelineTemplate.name)
    )
    return list(result.scalars().all())


@templates_router.post(
    "",
    response_model=PipelineTemplateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_pipeline_template(
    payload: PipelineTemplateCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PipelineTemplate:
    existing = await db.execute(
        select(PipelineTemplate).where(PipelineTemplate.name == payload.name)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Template '{payload.name}' already exists",
        )
    template = PipelineTemplate(
        name=payload.name,
        description=payload.description,
        category=payload.category,
        plan=payload.plan,
        variables=payload.variables,
        created_by=current_user.id,
    )
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return template


@templates_router.get("/{template_id}", response_model=PipelineTemplateResponse)
async def get_pipeline_template(
    template_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PipelineTemplate:
    result = await db.execute(
        select(PipelineTemplate).where(PipelineTemplate.id == template_id)
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return template


@templates_router.post("/{template_id}/run", response_model=PipelineResponse, status_code=status.HTTP_201_CREATED)
async def run_pipeline_from_template(
    template_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    variables: dict[str, str] | None = None,
) -> PipelineResponse:
    """Instantiate and run a pipeline from a stored template with variable substitution."""
    result = await db.execute(
        select(PipelineTemplate).where(PipelineTemplate.id == template_id)
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    plan_data = pipeline_engine.substitute_variables(template.plan, variables or {})
    from schemas.orchestrator import TaskPlan
    plan = TaskPlan(**plan_data)

    pipeline = await pipeline_engine.dispatch_pipeline(
        db=db,
        user_input=plan.description,
        user_id=current_user.id,
        plan=plan,
        template_id=template_id,
    )

    # Increment use count
    template.use_count = (template.use_count or 0) + 1
    await db.commit()

    pipeline_engine.start_pipeline(pipeline.id)
    return await _get_pipeline_or_404(pipeline.id, db)


# ── WebSocket: real-time pipeline updates ─────────────────────────────────────


ws_router = APIRouter(tags=["pipelines-ws"])


@ws_router.websocket("/ws/pipelines/{pipeline_id}")
async def pipeline_ws(pipeline_id: uuid.UUID, websocket: WebSocket) -> None:
    """
    WebSocket endpoint — subscribe to real-time status updates for a pipeline.
    Requires a valid JWT ``token`` query parameter for authentication. (Issue #2)
    Broadcasts pipeline_update events published by the pipeline engine and monitor.
    """
    from core.security import decode_access_token
    from jose import JWTError

    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=4001, reason="Missing authentication token")
        return
    try:
        decode_access_token(token)
    except JWTError:
        await websocket.close(code=4003, reason="Invalid or expired token")
        return

    await websocket.accept()
    channel = f"pipeline:{pipeline_id}:updates"

    try:
        async with pubsub_context() as ps:
            await ps.subscribe(channel)
            async for message in ps.listen():
                if message["type"] != "message":
                    continue
                try:
                    data = json.loads(message["data"])
                    await websocket.send_json(data)
                    # Stop sending on terminal states
                    if data.get("status") in ("completed", "failed", "cancelled"):
                        break
                except (json.JSONDecodeError, Exception):
                    continue
    except WebSocketDisconnect:
        logger.debug("WebSocket disconnected for pipeline %s", pipeline_id)
    except Exception as exc:
        logger.error("Pipeline WebSocket error: %s", exc)
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
