"""
routers/agents.py — Agent CRUD, spawn, stop, pause, resume, clone, upgrade, rollback, history.
Task 2.10
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.dependencies import get_current_user
from models.agent import Agent, AgentVersion
from models.user import User
from schemas.agent import (
    AgentBulkRequest,
    AgentBulkResponse,
    AgentCloneRequest,
    AgentHealthResponse,
    AgentResponse,
    AgentRollbackRequest,
    AgentSpawn,
    AgentUpdate,
    AgentVersionResponse,
)
from services import agent_manager, resource_guard, template_registry

router = APIRouter(prefix="/agents", tags=["agents"])


# ── Helpers ───────────────────────────────────────────────────────────────────


async def _get_agent_or_404(agent_id: uuid.UUID, db: AsyncSession) -> Agent:
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found"
        )
    return agent


def _require_template(name: str):
    template = template_registry.get_by_name(name)
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template '{name}' not found",
        )
    return template


# ── CRUD ──────────────────────────────────────────────────────────────────────


@router.get("", response_model=list[AgentResponse])
async def list_agents(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    response: Response,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Agent]:
    """List all agents, optionally filtered by status.

    Returns ``X-Total-Count`` header with the unfiltered/filtered total so
    clients can implement pagination controls. (Issue #25)
    """
    count_q = select(func.count()).select_from(Agent)
    data_q = select(Agent).order_by(Agent.created_at.desc()).limit(limit).offset(offset)
    if status_filter:
        count_q = count_q.where(Agent.status == status_filter)
        data_q = data_q.where(Agent.status == status_filter)
    total = (await db.execute(count_q)).scalar_one()
    response.headers["X-Total-Count"] = str(total)
    result = await db.execute(data_q)
    return list(result.scalars().all())


@router.post("", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
async def spawn_agent(
    payload: AgentSpawn,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Spawn an agent from a template (Docker container provisioning).

    Runs a full resource pre-flight check before creating the container.
    Returns 409 Conflict with details when the guard blocks the request.
    """
    template = _require_template(payload.template_name)

    # Resource guard pre-flight (Task 3.5)
    guard = await resource_guard.pre_flight_check(template, count=payload.count)
    if not guard.allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"reason": guard.reason, "detail": guard.detail},
        )

    return await agent_manager.spawn_agent(db, payload, template, current_user.id)


@router.get("/{agent_id}", response_model=AgentResponse)
async def get_agent(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    return await _get_agent_or_404(agent_id, db)


@router.patch("/{agent_id}", response_model=AgentResponse)
async def update_agent(
    agent_id: uuid.UUID,
    payload: AgentUpdate,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Partial update — triggers version snapshot + container restart."""
    agent = await _get_agent_or_404(agent_id, db)
    template = _require_template(agent.template_name)
    return await agent_manager.upgrade_agent(db, agent, template, payload)


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_agent(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    """Stop container and permanently delete the agent record."""
    agent = await _get_agent_or_404(agent_id, db)
    await agent_manager.stop_agent(db, agent)
    await db.delete(agent)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Container lifecycle actions ───────────────────────────────────────────────


@router.post("/{agent_id}/stop", response_model=AgentResponse)
async def stop_agent(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Stop the container without deleting the agent record."""
    agent = await _get_agent_or_404(agent_id, db)
    return await agent_manager.stop_agent(db, agent)


@router.post("/{agent_id}/pause", response_model=AgentResponse)
async def pause_agent(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Pause (cgroup-freeze) the running container."""
    agent = await _get_agent_or_404(agent_id, db)
    if agent.status != "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot pause agent with status '{agent.status}'",
        )
    return await agent_manager.pause_agent(db, agent)


@router.post("/{agent_id}/resume", response_model=AgentResponse)
async def resume_agent(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Resume a paused container."""
    agent = await _get_agent_or_404(agent_id, db)
    if agent.status != "paused":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot resume agent with status '{agent.status}'",
        )
    return await agent_manager.resume_agent(db, agent)


# ── Clone / Rollback ──────────────────────────────────────────────────────────


@router.post(
    "/{agent_id}/clone", response_model=AgentResponse, status_code=status.HTTP_201_CREATED
)
async def clone_agent(
    agent_id: uuid.UUID,
    body: AgentCloneRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Clone agent config into a new agent with a different name."""
    source = await _get_agent_or_404(agent_id, db)
    template = _require_template(source.template_name)
    return await agent_manager.clone_agent(
        db, source, template, body.new_name, current_user.id
    )


@router.post("/{agent_id}/rollback", response_model=AgentResponse)
async def rollback_agent(
    agent_id: uuid.UUID,
    body: AgentRollbackRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Rollback agent to a previously recorded version."""
    agent = await _get_agent_or_404(agent_id, db)
    try:
        return await agent_manager.rollback_agent(
            db, agent, body.target_version, template_registry.get_by_name
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


# ── Version history ───────────────────────────────────────────────────────────


@router.get("/{agent_id}/history", response_model=list[AgentVersionResponse])
async def get_agent_history(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[AgentVersion]:
    """Return all version snapshots for an agent, newest first."""
    await _get_agent_or_404(agent_id, db)
    result = await db.execute(
        select(AgentVersion)
        .where(AgentVersion.agent_id == agent_id)
        .order_by(AgentVersion.version.desc())
    )
    return list(result.scalars().all())


# ── Agent memory endpoints (Phase 9, Task 9.13) ───────────────────────────────


from datetime import datetime, timezone
from pydantic import BaseModel


class AgentMemoryResponse(BaseModel):
    agent_id: str
    content: str
    updated_at: str | None


class AgentMemoryUpdate(BaseModel):
    content: str


@router.get("/{agent_id}/memory", response_model=AgentMemoryResponse)
async def get_agent_memory(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentMemoryResponse:
    """Retrieve the MEMORY.md content stored for an agent."""
    agent = await _get_agent_or_404(agent_id, db)
    meta = agent.metadata_ or {}
    return AgentMemoryResponse(
        agent_id=str(agent_id),
        content=meta.get("memory_content", "# Agent Memory\n\nNo memory recorded yet.\n"),
        updated_at=meta.get("memory_updated_at"),
    )


@router.put("/{agent_id}/memory", response_model=AgentMemoryResponse)
async def update_agent_memory(
    agent_id: uuid.UUID,
    payload: AgentMemoryUpdate,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentMemoryResponse:
    """Update the MEMORY.md content for an agent (stored in metadata_)."""
    agent = await _get_agent_or_404(agent_id, db)
    meta = dict(agent.metadata_ or {})
    meta["memory_content"] = payload.content
    meta["memory_updated_at"] = datetime.now(timezone.utc).isoformat()
    agent.metadata_ = meta
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    return AgentMemoryResponse(
        agent_id=str(agent_id),
        content=meta["memory_content"],
        updated_at=meta["memory_updated_at"],
    )


# ── Available Ollama models (Phase 9, Task 9.9) ───────────────────────────────


@router.get("/models/available", response_model=list[str], tags=["agents"])
async def list_available_models(
    _: Annotated[User, Depends(get_current_user)],
) -> list[str]:
    """Return the list of Ollama models available on the server."""
    from services import ollama_client
    return await ollama_client.list_models()


# ── Status sync: reconcile container reality with DB ──────────────────────────


@router.post("/{agent_id}/sync", response_model=AgentResponse)
async def sync_agent_status(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Reconcile the agent's DB status with the actual Docker container state."""
    from core.docker_client import get_docker
    from docker.errors import DockerException, NotFound

    agent = await _get_agent_or_404(agent_id, db)
    if not agent.container_id:
        if agent.status not in ("stopped", "error"):
            agent.status = "stopped"
            await db.commit()
            await db.refresh(agent)
        return agent

    try:
        client = get_docker()
        container = client.containers.get(agent.container_id)
        state = container.status  # "running", "exited", "paused", etc.
        if state == "running":
            agent.status = "running"
        elif state == "paused":
            agent.status = "paused"
        else:
            agent.status = "stopped"
            agent.container_id = None
    except NotFound:
        agent.status = "stopped"
        agent.container_id = None
    except DockerException:
        pass  # leave status as-is if Docker unreachable

    await db.commit()
    await db.refresh(agent)
    return agent


# ── Agent Health Check (Issue #3) ─────────────────────────────────────────────

@router.get("/{agent_id}/health", response_model=AgentHealthResponse, tags=["agents"])
async def get_agent_health(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentHealthResponse:
    """Return a detailed health snapshot for a single agent.

    Checks the Docker container status in real-time and cross-references with the
    agent record so callers can detect drift between DB state and container reality.
    (Issue #3)
    """
    from core.docker_client import get_docker
    from docker.errors import DockerException, NotFound

    agent = await _get_agent_or_404(agent_id, db)
    container_running: bool = False
    container_status: str = "unknown"

    if agent.container_id:
        try:
            container = get_docker().containers.get(agent.container_id)
            container_status = container.status  # "running", "exited", etc.
            container_running = container_status == "running"
        except NotFound:
            container_status = "not_found"
        except DockerException:
            container_status = "unreachable"

    db_status = agent.status
    is_healthy = db_status == "running" and container_running

    return AgentHealthResponse(
        agent_id=agent.id,
        db_status=db_status,
        container_status=container_status,
        is_healthy=is_healthy,
        last_heartbeat=agent.last_heartbeat,
        task_count=agent.task_count,
    )


# ── Bulk Operations (Issue #33) ────────────────────────────────────────────────

@router.post("/bulk", response_model=AgentBulkResponse, tags=["agents"])
async def bulk_agent_operation(
    body: AgentBulkRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentBulkResponse:
    """Perform a bulk operation on multiple agents in a single request.

    Supported operations: ``stop``, ``pause``, ``resume``, ``delete``.
    Returns lists of succeeded and failed agent IDs so callers can handle
    partial failures gracefully. (Issue #33)
    """
    success: list[uuid.UUID] = []
    failed: list[dict] = []

    for agent_id in body.agent_ids:
        try:
            result = await db.execute(select(Agent).where(Agent.id == agent_id))
            agent = result.scalar_one_or_none()
            if not agent:
                failed.append({"agent_id": str(agent_id), "reason": "not found"})
                continue

            if body.operation == "stop":
                await agent_manager.stop_agent(db, agent)
            elif body.operation == "pause":
                if agent.status != "running":
                    failed.append({"agent_id": str(agent_id), "reason": f"cannot pause agent with status '{agent.status}'"})
                    continue
                await agent_manager.pause_agent(db, agent)
            elif body.operation == "resume":
                if agent.status != "paused":
                    failed.append({"agent_id": str(agent_id), "reason": f"cannot resume agent with status '{agent.status}'"})
                    continue
                await agent_manager.resume_agent(db, agent)
            elif body.operation == "delete":
                await agent_manager.stop_agent(db, agent)
                await db.delete(agent)
                await db.commit()

            success.append(agent_id)
        except Exception as exc:
            failed.append({"agent_id": str(agent_id), "reason": str(exc)})

    return AgentBulkResponse(success=success, failed=failed)

