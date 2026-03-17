"""
routers/agents.py — Agent CRUD, lifecycle, memory, state, versions, diff, quotas, hot-reload.
Issues: #1 #5 #8 #15 #18 #21 #23 #34 #35
"""

import uuid
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.dependencies import get_current_user
from models.agent import Agent, AgentMemory, AgentState, AgentStatusHistory, AgentVersion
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
from services import agent_manager, agent_memory as mem_svc, resource_guard, template_registry
from services.template_validator import validate_template_safe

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
    body: dict[str, Any] | None = None,
) -> Agent:
    """Pause (cgroup-freeze) the running container. Optionally persist task state (Issue #21)."""
    agent = await _get_agent_or_404(agent_id, db)
    if agent.status != "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot pause agent with status '{agent.status}'",
        )
    state = body.get("state") if body else None
    return await agent_manager.pause_agent(db, agent, state=state)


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


# ── Clone / Rollback (Issue #23) ─────────────────────────────────────────────


class AgentCloneExtRequest(BaseModel):
    new_name: str
    include_memory: bool = False


@router.post(
    "/{agent_id}/clone", response_model=AgentResponse, status_code=status.HTTP_201_CREATED
)
async def clone_agent(
    agent_id: uuid.UUID,
    body: AgentCloneExtRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Clone agent config into a new agent. Optionally copy memory (issue #23)."""
    source = await _get_agent_or_404(agent_id, db)
    template = _require_template(source.template_name)
    return await agent_manager.clone_agent(
        db, source, template, body.new_name, current_user.id,
        include_memory=body.include_memory,
    )


@router.post("/{agent_id}/rollback", response_model=AgentResponse)
async def rollback_agent(
    agent_id: uuid.UUID,
    body: AgentRollbackRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Rollback agent to a previously recorded version."""
    agent = await _get_agent_or_404(agent_id, db)
    try:
        return await agent_manager.rollback_agent(
            db, agent, body.target_version, template_registry.get_by_name,
            created_by=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


# ── Version history (Issue #1) ────────────────────────────────────────────────


class AgentVersionDetailResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    version: int
    template_name: str
    template_version: str
    config_override: dict[str, Any]
    config_snapshot: dict[str, Any]
    changelog: str | None
    change_reason: str | None
    created_by: uuid.UUID | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/{agent_id}/history", response_model=list[AgentVersionDetailResponse])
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


@router.get("/{agent_id}/versions/{version_num}", response_model=AgentVersionDetailResponse)
async def get_agent_version(
    agent_id: uuid.UUID,
    version_num: int,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentVersion:
    """Get a specific version snapshot."""
    await _get_agent_or_404(agent_id, db)
    result = await db.execute(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent_id,
            AgentVersion.version == version_num,
        )
    )
    ver = result.scalar_one_or_none()
    if not ver:
        raise HTTPException(status_code=404, detail=f"Version {version_num} not found")
    return ver


@router.post("/{agent_id}/versions/{version_num}/restore", response_model=AgentResponse)
async def restore_agent_version(
    agent_id: uuid.UUID,
    version_num: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Restore agent to a specific version (alias for rollback with version in path)."""
    agent = await _get_agent_or_404(agent_id, db)
    try:
        return await agent_manager.rollback_agent(
            db, agent, version_num, template_registry.get_by_name,
            created_by=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ── Config diff viewer (Issue #35) ───────────────────────────────────────────


@router.get("/{agent_id}/versions/{v1}/{v2}/diff")
async def get_version_diff(
    agent_id: uuid.UUID,
    v1: int,
    v2: int,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Compare two agent versions and return a structured diff (Issue #35)."""
    from deepdiff import DeepDiff

    await _get_agent_or_404(agent_id, db)
    r1, r2 = await db.execute(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent_id,
            AgentVersion.version == v1,
        )
    ), await db.execute(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent_id,
            AgentVersion.version == v2,
        )
    )
    ver1 = r1.scalar_one_or_none()
    ver2 = r2.scalar_one_or_none()
    if not ver1:
        raise HTTPException(404, f"Version {v1} not found")
    if not ver2:
        raise HTTPException(404, f"Version {v2} not found")

    diff = DeepDiff(ver1.config_override, ver2.config_override, ignore_order=True)
    import json as _json
    return {
        "v1": {"version": v1, "template_name": ver1.template_name, "config": ver1.config_override},
        "v2": {"version": v2, "template_name": ver2.template_name, "config": ver2.config_override},
        "diff": _json.loads(diff.to_json()) if diff else {},
    }


# ── Agent memory endpoints (Issue #5) ────────────────────────────────────────


class MemoryKeyValueRequest(BaseModel):
    key: str
    value: dict[str, Any]
    ttl_days: int | None = None


class MemoryKeyValueResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    key: str
    value: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None

    model_config = {"from_attributes": True}


@router.get("/{agent_id}/memories", response_model=list[MemoryKeyValueResponse])
async def list_agent_memories(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[AgentMemory]:
    """List all non-expired memory entries for an agent (Issue #5)."""
    await _get_agent_or_404(agent_id, db)
    return await mem_svc.list_memories(db, agent_id)


@router.put("/{agent_id}/memories/{key}", response_model=MemoryKeyValueResponse, status_code=status.HTTP_200_OK)
async def save_agent_memory(
    agent_id: uuid.UUID,
    key: str,
    payload: MemoryKeyValueRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentMemory:
    """Create or update a memory entry for an agent (Issue #5)."""
    await _get_agent_or_404(agent_id, db)
    return await mem_svc.save_memory(db, agent_id, key, payload.value, payload.ttl_days)


@router.get("/{agent_id}/memories/{key}", response_model=MemoryKeyValueResponse)
async def get_agent_memory_key(
    agent_id: uuid.UUID,
    key: str,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentMemory:
    """Get a specific memory entry by key (Issue #5)."""
    await _get_agent_or_404(agent_id, db)
    memory = await mem_svc.load_memory(db, agent_id, key)
    if not memory:
        raise HTTPException(404, f"Memory key '{key}' not found or expired")
    return memory


@router.delete("/{agent_id}/memories/{key}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_agent_memory_key(
    agent_id: uuid.UUID,
    key: str,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    """Delete a specific memory entry (Issue #5)."""
    await _get_agent_or_404(agent_id, db)
    deleted = await mem_svc.delete_memory(db, agent_id, key)
    if not deleted:
        raise HTTPException(404, f"Memory key '{key}' not found")
    return Response(status_code=204)


@router.delete("/{agent_id}/memories", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def clear_agent_memories(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    """Clear all memory entries for an agent (Issue #5)."""
    await _get_agent_or_404(agent_id, db)
    await mem_svc.clear_all_memories(db, agent_id)
    return Response(status_code=204)


# ── Pause with state / Resume (Issue #21) ────────────────────────────────────


class PauseWithStateRequest(BaseModel):
    state: dict[str, Any] | None = None


class AgentStateResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    task_id: uuid.UUID | None
    state: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/{agent_id}/state", response_model=AgentStateResponse | None)
async def get_agent_state(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentState | None:
    """Retrieve the most recent persisted pause state (Issue #21)."""
    await _get_agent_or_404(agent_id, db)
    return await agent_manager.get_latest_state(db, agent_id)


# ── Resource quotas (Issue #8) ───────────────────────────────────────────────


class AgentQuotasRequest(BaseModel):
    max_cpu_percent: int | None = None
    max_memory_mb: int | None = None
    max_concurrent_tasks: int | None = None
    max_tokens_per_hour: int | None = None


class AgentQuotasResponse(BaseModel):
    agent_id: uuid.UUID
    quotas: dict[str, Any]


@router.get("/{agent_id}/quotas", response_model=AgentQuotasResponse)
async def get_agent_quotas(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentQuotasResponse:
    """Get current resource quotas for an agent (Issue #8)."""
    agent = await _get_agent_or_404(agent_id, db)
    return AgentQuotasResponse(agent_id=agent_id, quotas=agent.quotas or {})


@router.put("/{agent_id}/quotas", response_model=AgentQuotasResponse)
async def update_agent_quotas(
    agent_id: uuid.UUID,
    payload: AgentQuotasRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentQuotasResponse:
    """Set per-agent resource quotas (Issue #8)."""
    agent = await _get_agent_or_404(agent_id, db)
    quotas = {k: v for k, v in payload.model_dump().items() if v is not None}
    updated = await agent_manager.update_quotas(db, agent, quotas)
    return AgentQuotasResponse(agent_id=agent_id, quotas=updated.quotas)


# ── Hot-reload config (Issue #18) ────────────────────────────────────────────


class HotReloadRequest(BaseModel):
    patch: dict[str, Any]


class HotReloadResponse(BaseModel):
    agent_id: uuid.UUID
    reloaded: bool
    requires_restart: bool
    restart_reason: str | None


@router.patch("/{agent_id}/config", response_model=HotReloadResponse)
async def hot_reload_config(
    agent_id: uuid.UUID,
    payload: HotReloadRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HotReloadResponse:
    """Apply partial config changes without container restart (Issue #18)."""
    agent = await _get_agent_or_404(agent_id, db)
    _, reloaded, restart_reason = await agent_manager.hot_reload_config(db, agent, payload.patch)
    return HotReloadResponse(
        agent_id=agent_id,
        reloaded=reloaded,
        requires_restart=not reloaded,
        restart_reason=restart_reason,
    )


# ── Status history (Issue #34) ───────────────────────────────────────────────


class StatusHistoryResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    from_status: str | None
    to_status: str
    reason: str | None
    container_id: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/{agent_id}/status-history", response_model=list[StatusHistoryResponse])
async def get_status_history(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = 100,
) -> list[AgentStatusHistory]:
    """Return the status transition history for an agent (Issue #34)."""
    await _get_agent_or_404(agent_id, db)
    result = await db.execute(
        select(AgentStatusHistory)
        .where(AgentStatusHistory.agent_id == agent_id)
        .order_by(AgentStatusHistory.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


# ── Template validation (Issue #15) ──────────────────────────────────────────


class TemplateValidationRequest(BaseModel):
    raw: dict[str, Any]


class TemplateValidationResponse(BaseModel):
    valid: bool
    errors: list[str]


@router.post("/validate-template", response_model=TemplateValidationResponse, tags=["agents"])
async def validate_agent_template(
    payload: TemplateValidationRequest,
    _: Annotated[User, Depends(get_current_user)],
) -> TemplateValidationResponse:
    """Validate a raw agent template dict against the JSON Schema (Issue #15)."""
    errors = validate_template_safe(payload.raw)
    return TemplateValidationResponse(valid=len(errors) == 0, errors=errors)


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

