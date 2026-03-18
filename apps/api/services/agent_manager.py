"""
services/agent_manager.py — Spawn and stop Docker containers for agents.

Issue #86: Simplified to container orchestration only.
- spawn_agent: pull template config, run Docker container, persist Agent record
- stop_agent: stop + remove container, mark agent stopped
- delete_agent: stop container and delete DB record

All agent intelligence (memory, state, sessions) lives inside the container.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from docker.errors import DockerException, NotFound
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.docker_client import get_docker
from models.agent import Agent
from schemas.agent import AgentSpawn
from schemas.template import AgentTemplate

logger = logging.getLogger(__name__)


# ── Sync Docker helpers (called via asyncio.to_thread) ────────────────────────


def _sync_ensure_collab_network() -> None:
    client = get_docker()
    net_name = settings.agent_network_collab
    existing = [n.name for n in client.networks.list()]
    if net_name not in existing:
        client.networks.create(net_name, driver="bridge")
        logger.info("Created Docker network '%s'", net_name)


def _sync_run_container(kwargs: dict) -> str:
    return get_docker().containers.run(**kwargs).id


def _sync_stop_remove(container_id: str, timeout: int = 10) -> None:
    try:
        container = get_docker().containers.get(container_id)
        if container.status == "paused":
            container.unpause()
        container.stop(timeout=timeout)
        container.remove()
    except NotFound:
        pass


def _sync_pause(container_id: str) -> None:
    get_docker().containers.get(container_id).pause()


def _sync_resume(container_id: str) -> None:
    get_docker().containers.get(container_id).unpause()


def _sync_write_config(container_id: str, config_json: str) -> None:
    import base64
    encoded = base64.b64encode(config_json.encode()).decode()
    try:
        container = get_docker().containers.get(container_id)
        container.exec_run(
            cmd=["sh", "-c", f"echo {encoded} | base64 -d > /agent/workspace/config.json"],
            stdout=False,
            stderr=False,
        )
    except Exception as exc:
        logger.warning("Failed to write config to container %s: %s", container_id, exc)


# ── Resource helpers ──────────────────────────────────────────────────────────


def _memory_bytes(memory_str: str) -> int:
    v = memory_str.strip()
    if v.endswith("Mi"):
        return int(v[:-2]) * 1024 * 1024
    if v.endswith("Gi"):
        return int(v[:-2]) * 1024 * 1024 * 1024
    if v.endswith("M"):
        return int(v[:-1]) * 1024 * 1024
    if v.endswith("G"):
        return int(v[:-1]) * 1024 * 1024 * 1024
    return int(v)


def _nano_cpus(cpu_str: str) -> int:
    return int(float(cpu_str) * 1_000_000_000)


def _build_container_kwargs(
    template: AgentTemplate,
    agent_name: str,
    mode: str,
    agent_id: uuid.UUID,
    resources: dict,
) -> dict:
    spec = template.spec
    c = spec.container

    network_mode = "none" if mode == "isolated" else settings.agent_network_collab

    memory = resources.get("memory", spec.resources.memory)
    cpu = resources.get("cpu", spec.resources.cpu)

    kwargs: dict = {
        "name": f"agent-{agent_id}",
        "image": c.image,
        "detach": True,
        "network_mode": network_mode,
        "labels": {
            "agents-orchestrator.agent-id": str(agent_id),
            "agents-orchestrator.agent-name": agent_name,
            "agents-orchestrator.template": template.metadata.name,
            "agents-orchestrator.mode": mode,
        },
        "mem_limit": _memory_bytes(memory),
        "nano_cpus": _nano_cpus(cpu),
        "user": str(spec.security.runAsUser),
        "read_only": spec.security.readOnlyRootfs,
        "cap_drop": spec.security.dropCapabilities,
        "security_opt": ["no-new-privileges"] if spec.security.noNewPrivileges else [],
    }

    if c.entrypoint:
        kwargs["entrypoint"] = c.entrypoint
    if c.command:
        kwargs["command"] = c.command

    if c.healthCheck:
        hc = c.healthCheck
        kwargs["healthcheck"] = {
            "test": hc.command,
            "interval": 10_000_000_000,
            "timeout": 5_000_000_000,
            "retries": hc.retries,
        }

    return kwargs


# ── Spawn ─────────────────────────────────────────────────────────────────────


async def spawn_agent(
    db: AsyncSession,
    payload: AgentSpawn,
    template: AgentTemplate,
    spawned_by: uuid.UUID | None,
) -> Agent:
    """Create and start a Docker container; persist Agent record."""
    agent_id = uuid.uuid4()
    container_id: str | None = None
    status = "running"
    error_message: str | None = None

    try:
        if payload.mode == "collaborative":
            await asyncio.to_thread(_sync_ensure_collab_network)
        kwargs = _build_container_kwargs(
            template, payload.name, payload.mode, agent_id, payload.resources
        )
        container_id = await asyncio.to_thread(_sync_run_container, kwargs)
    except DockerException as exc:
        logger.warning("Docker spawn failed for agent %s: %s", agent_id, exc)
        status = "error"
        error_message = str(exc)

    agent = Agent(
        id=agent_id,
        name=payload.name,
        template=template.metadata.name,
        image=template.spec.container.image,
        status=status,
        mode=payload.mode,
        container_id=container_id,
        resources=payload.resources,
        spawned_by=spawned_by,
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)

    if error_message:
        logger.warning("Agent %s spawned with error: %s", agent_id, error_message)

    return agent


# ── Stop ──────────────────────────────────────────────────────────────────────


async def stop_agent(db: AsyncSession, agent: Agent) -> Agent:
    """Stop + remove the Docker container; mark agent stopped."""
    if agent.container_id:
        try:
            await asyncio.to_thread(_sync_stop_remove, agent.container_id)
        except DockerException as exc:
            logger.warning("Error stopping container %s: %s", agent.container_id, exc)

    agent.status = "stopped"
    agent.container_id = None
    await db.commit()
    await db.refresh(agent)
    return agent


async def pause_agent(db: AsyncSession, agent: Agent) -> Agent:
    """Pause the running Docker container (cgroups freezer — stays in memory)."""
    try:
        await asyncio.to_thread(_sync_pause, agent.container_id)
    except DockerException as exc:
        logger.warning("Error pausing container %s: %s", agent.container_id, exc)
    agent.status = "paused"
    await db.commit()
    await db.refresh(agent)
    return agent


async def resume_agent(db: AsyncSession, agent: Agent) -> Agent:
    """Unpause a paused Docker container."""
    try:
        await asyncio.to_thread(_sync_resume, agent.container_id)
    except DockerException as exc:
        logger.warning("Error resuming container %s: %s", agent.container_id, exc)
    agent.status = "running"
    await db.commit()
    await db.refresh(agent)
    return agent


async def restart_agent(db: AsyncSession, agent: Agent, template) -> Agent:
    """Re-create the Docker container for a stopped / errored agent with original settings."""
    try:
        if agent.mode == "collaborative":
            await asyncio.to_thread(_sync_ensure_collab_network)
        kwargs = _build_container_kwargs(
            template, agent.name, agent.mode, agent.id, agent.resources
        )
        container_id = await asyncio.to_thread(_sync_run_container, kwargs)
        agent.container_id = container_id
        agent.status = "running"
    except DockerException as exc:
        logger.warning("Docker restart failed for agent %s: %s", agent.id, exc)
        agent.status = "error"
    await db.commit()
    await db.refresh(agent)
    return agent


async def write_agent_config(container_id: str, config_json: str) -> None:
    """Write /agent/workspace/config.json inside the container (best-effort)."""
    await asyncio.to_thread(_sync_write_config, container_id, config_json)
