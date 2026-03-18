"""
routers/agents.py — Agent CRUD and lifecycle (container orchestrator only).

Issue #86: Simplified to 5 endpoints:
  GET    /agents         — list agents
  POST   /agents         — spawn agent from template
  GET    /agents/{id}    — get agent
  POST   /agents/{id}/stop — stop container
  DELETE /agents/{id}    — stop + delete record
"""

import json
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.dependencies import get_current_user
from models.agent import Agent
from models.user import User
from schemas.agent import AgentConfigResponse, AgentConfigUpdate, AgentResponse, AgentSpawn
from services import agent_manager, resource_guard, template_registry

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agents", tags=["agents"])


# ── Helpers ───────────────────────────────────────────────────────────────────


async def _get_agent_or_404(agent_id: uuid.UUID, db: AsyncSession) -> Agent:
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    return agent


def _require_template(name: str):
    template = template_registry.get_by_name(name)
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Template '{name}' not found",
        )
    return template


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.get("", response_model=list[AgentResponse])
async def list_agents(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    response: Response,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Agent]:
    """List all agents, optionally filtered by status."""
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

    Runs a resource pre-flight check before creating the container.
    Returns 409 Conflict with details when the guard blocks the request.
    """
    template = _require_template(payload.template)

    # Merge template defaults into resources if not overridden
    default_resources = template.spec.resources
    merged_resources = {
        "memory": default_resources.memory,
        "cpu": default_resources.cpu,
        **payload.resources,
    }
    payload.resources = merged_resources

    guard = await resource_guard.pre_flight_check(template)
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


@router.post("/{agent_id}/stop", response_model=AgentResponse)
async def stop_agent(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Stop the container without deleting the agent record."""
    agent = await _get_agent_or_404(agent_id, db)
    return await agent_manager.stop_agent(db, agent)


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


# ── Lifecycle endpoints ────────────────────────────────────────────────────────


@router.post("/{agent_id}/pause", response_model=AgentResponse)
async def pause_agent(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Pause a running container (cgroups freezer — container stays in memory)."""
    agent = await _get_agent_or_404(agent_id, db)
    if agent.status != "running":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Agent is not running")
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
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Agent is not paused")
    return await agent_manager.resume_agent(db, agent)


@router.post("/{agent_id}/restart", response_model=AgentResponse)
async def restart_agent(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Agent:
    """Re-spawn the Docker container for a stopped / errored agent."""
    agent = await _get_agent_or_404(agent_id, db)
    if agent.status not in ("stopped", "error"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent must be stopped or in error state to restart",
        )
    template = _require_template(agent.template)
    return await agent_manager.restart_agent(db, agent, template)


# ── Configuration endpoints ────────────────────────────────────────────────────

_STANDARD_TOOLS = [
    "file_read", "file_write", "bash", "web_search", "api_call",
    "http_request", "json_transform", "send_email", "shell_exec", "file_ops",
]


def _build_config_response(template, agent: Agent) -> AgentConfigResponse:
    """Merge template defaults with agent.resources overrides into a config response."""
    spec = template.spec
    resources = agent.resources or {}
    llm = spec.llm
    caps = spec.capabilities

    template_tools: list[str] = caps.get("tools", [])
    available_tools = sorted(set(_STANDARD_TOOLS) | set(template_tools))

    return AgentConfigResponse(
        llm_provider=llm.provider if llm else "ollama",
        llm_model=resources.get("llm_model", llm.defaultModel if llm else "llama3.2"),
        llm_context_window=llm.contextWindow if llm else 4096,
        available_models=["llama3.2", "mistral", "llama3.1", "codellama", "phi3", "gemma2"],
        tools=resources.get("tools", template_tools),
        available_tools=available_tools,
        plugins=caps.get("plugins", []),
        max_concurrent_tasks=resources.get("max_concurrent_tasks", caps.get("maxConcurrentTasks", 1)),
        system_prompt=resources.get("system_prompt", spec.systemPrompt),
        memory=resources.get("memory", spec.resources.memory),
        cpu=resources.get("cpu", spec.resources.cpu),
        network_mode=agent.mode,
    )


@router.get("/{agent_id}/config", response_model=AgentConfigResponse)
async def get_agent_config(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentConfigResponse:
    """Return the merged configuration for a deployed agent."""
    agent = await _get_agent_or_404(agent_id, db)
    template = _require_template(agent.template)
    return _build_config_response(template, agent)


@router.patch("/{agent_id}/config", response_model=AgentConfigResponse)
async def update_agent_config(
    agent_id: uuid.UUID,
    payload: AgentConfigUpdate,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentConfigResponse:
    """Update mutable configuration (model, system prompt, tools, concurrency).

    Changes are persisted in the agent record and written as
    /agent/workspace/config.json inside the running container so they can
    take effect on the next task cycle.
    """
    agent = await _get_agent_or_404(agent_id, db)
    template = _require_template(agent.template)

    # Merge non-None payload fields into a fresh copy of agent.resources
    resources = dict(agent.resources or {})
    if payload.llm_model is not None:
        resources["llm_model"] = payload.llm_model
    if payload.system_prompt is not None:
        resources["system_prompt"] = payload.system_prompt
    if payload.tools is not None:
        resources["tools"] = payload.tools
    if payload.max_concurrent_tasks is not None:
        resources["max_concurrent_tasks"] = payload.max_concurrent_tasks

    agent.resources = resources
    await db.commit()
    await db.refresh(agent)

    # Best-effort: write config.json inside the running container
    if agent.container_id and agent.status in ("running", "paused"):
        config_data = {k: v for k, v in {
            "llm_model": resources.get("llm_model"),
            "system_prompt": resources.get("system_prompt"),
            "tools": resources.get("tools"),
            "max_concurrent_tasks": resources.get("max_concurrent_tasks"),
        }.items() if v is not None}
        await agent_manager.write_agent_config(
            agent.container_id, json.dumps(config_data, indent=2)
        )
        logger.info("Wrote config.json to container %s for agent %s", agent.container_id, agent.id)

    return _build_config_response(template, agent)
