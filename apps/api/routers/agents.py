"""
routers/agents.py — Agent CRUD, spawn, stop, pause, resume, clone, upgrade, rollback, history.
Task 2.10
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.dependencies import get_current_user
from models.agent import Agent, AgentVersion
from models.user import User
from schemas.agent import (
    AgentCloneRequest,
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
    status_filter: str | None = None,
) -> list[Agent]:
    """List all agents, optionally filtered by status."""
    query = select(Agent).order_by(Agent.created_at.desc())
    if status_filter:
        query = query.where(Agent.status == status_filter)
    result = await db.execute(query)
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
