"""
services/agent_manager.py — Spawn, stop, pause, resume, clone, upgrade, rollback.
Tasks 2.5, 2.6, 2.7, 2.8
"""

import asyncio
import logging
import uuid
from typing import Callable

from docker.errors import DockerException, NotFound
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.docker_client import get_docker
from models.agent import Agent, AgentVersion
from schemas.agent import AgentSpawn, AgentUpdate
from schemas.template import AgentTemplate

logger = logging.getLogger(__name__)


def _ensure_collab_network() -> None:
    """Create the collaborative Docker network if it doesn't already exist."""
    _sync_ensure_collab_network()


# ── Sync Docker helpers (run via asyncio.to_thread) ─────────────────────────────────────────────────────────────


def _sync_ensure_collab_network() -> None:
    """Synchronous — call via asyncio.to_thread."""
    client = get_docker()
    net_name = settings.agent_network_collab
    existing = [n.name for n in client.networks.list()]
    if net_name not in existing:
        client.networks.create(net_name, driver="bridge")
        logger.info("Created Docker network '%s'", net_name)


def _sync_run_container(kwargs: dict) -> str:
    """Start a container and return its ID. Synchronous — call via asyncio.to_thread."""
    return get_docker().containers.run(**kwargs).id


def _sync_stop_remove(container_id: str, timeout: int = 10) -> None:
    """Stop and remove a container. Synchronous — call via asyncio.to_thread."""
    try:
        container = get_docker().containers.get(container_id)
        container.stop(timeout=timeout)
        container.remove()
    except NotFound:
        pass


def _sync_pause(container_id: str) -> None:
    """Pause a container. Synchronous — call via asyncio.to_thread."""
    get_docker().containers.get(container_id).pause()


def _sync_unpause(container_id: str) -> None:
    """Unpause a container. Synchronous — call via asyncio.to_thread."""
    get_docker().containers.get(container_id).unpause()


# ── Docker helpers ────────────────────────────────────────────────────────────


def _memory_bytes(memory_str: str) -> int:
    """Convert '512Mi' / '2Gi' / '1024M' → bytes."""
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
    """Convert '0.5' / '1.0' (cores) → Docker nano-CPUs (1e9 per core)."""
    return int(float(cpu_str) * 1_000_000_000)


def _build_container_kwargs(
    template: AgentTemplate,
    agent_name: str,
    mode: str,
    agent_id: uuid.UUID,
    config_override: dict,
) -> dict:
    """
    Task 2.6 — Translate YAML template → Docker container config.
    Task 2.7 — Network mode: isolated (none) vs collaborative (shared bridge).
    """
    spec = template.spec
    c = spec.container

    # ── Network policy (Task 2.7) ──────────────────────────────────────────
    network_mode = "none" if mode == "isolated" else settings.agent_network_collab

    # ── Resource overrides ─────────────────────────────────────────────────
    memory = config_override.get("memory", spec.resources.memory)
    cpu = config_override.get("cpu", spec.resources.cpu)

    kwargs: dict = {
        "name": f"agent-{agent_id}",
        "image": c.image,
        "detach": True,
        "network_mode": network_mode,
        "labels": {
            "agentic-lab.agent-id": str(agent_id),
            "agentic-lab.agent-name": agent_name,
            "agentic-lab.template": template.metadata.name,
            "agentic-lab.mode": mode,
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
            "interval": 10_000_000_000,   # 10 s in nanoseconds
            "timeout": 5_000_000_000,      # 5 s
            "retries": hc.retries,
        }

    return kwargs


# ── Spawn (Task 2.5) ──────────────────────────────────────────────────────────


async def spawn_agent(
    db: AsyncSession,
    payload: AgentSpawn,
    template: AgentTemplate,
    spawned_by: uuid.UUID,
) -> Agent:
    """Create and start a Docker container; persist Agent + initial AgentVersion."""
    agent_id = uuid.uuid4()
    container_id: str | None = None
    status = "running"

    error_message: str | None = None
    try:
        if payload.mode == "collaborative":
            await asyncio.to_thread(_sync_ensure_collab_network)
        kwargs = _build_container_kwargs(
            template, payload.name, payload.mode, agent_id, payload.config_override
        )
        container_id = await asyncio.to_thread(_sync_run_container, kwargs)
    except DockerException as exc:
        logger.warning("Docker spawn failed for agent %s: %s", agent_id, exc)
        status = "error"
        error_message = str(exc)

    agent = Agent(
        id=agent_id,
        name=payload.name,
        template_name=template.metadata.name,
        template_version=template.metadata.version,
        status=status,
        mode=payload.mode,
        container_id=container_id,
        config_override=payload.config_override,
        spawned_by=spawned_by,
        metadata_={"error_message": error_message} if error_message else {},
    )
    db.add(agent)

    # Initial version history record (Task 2.8)
    db.add(
        AgentVersion(
            agent_id=agent_id,
            version=1,
            template_name=template.metadata.name,
            template_version=template.metadata.version,
            config_override=payload.config_override,
            change_reason="Initial spawn",
        )
    )

    await db.commit()
    await db.refresh(agent)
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


# ── Pause / Resume ────────────────────────────────────────────────────────────


async def pause_agent(db: AsyncSession, agent: Agent) -> Agent:
    """SIGSTOP / cgroup-freeze the running container."""
    if agent.container_id:
        try:
            await asyncio.to_thread(_sync_pause, agent.container_id)
        except DockerException as exc:
            logger.warning("Error pausing container %s: %s", agent.container_id, exc)
            raise
    agent.status = "paused"
    await db.commit()
    await db.refresh(agent)
    return agent


async def resume_agent(db: AsyncSession, agent: Agent) -> Agent:
    """Unfreeze a paused container."""
    if agent.container_id:
        try:
            await asyncio.to_thread(_sync_unpause, agent.container_id)
        except DockerException as exc:
            logger.warning("Error resuming container %s: %s", agent.container_id, exc)
            raise
    agent.status = "running"
    await db.commit()
    await db.refresh(agent)
    return agent


# ── Clone ─────────────────────────────────────────────────────────────────────


async def clone_agent(
    db: AsyncSession,
    source: Agent,
    template: AgentTemplate,
    new_name: str,
    spawned_by: uuid.UUID,
) -> Agent:
    """Clone an existing agent's config into a brand-new agent."""
    payload = AgentSpawn(
        name=new_name,
        template_name=source.template_name,
        mode=source.mode,
        config_override=dict(source.config_override),
    )
    return await spawn_agent(db, payload, template, spawned_by)


# ── Upgrade ───────────────────────────────────────────────────────────────────


async def upgrade_agent(
    db: AsyncSession,
    agent: Agent,
    template: AgentTemplate,
    update: AgentUpdate,
) -> Agent:
    """
    Apply config changes, snapshot current version, restart container.
    Task 2.8 — save previous version to agent_versions before changing.
    """
    # Snapshot current state (Task 2.8)
    db.add(
        AgentVersion(
            agent_id=agent.id,
            version=agent.version,
            template_name=agent.template_name,
            template_version=agent.template_version,
            config_override=dict(agent.config_override),
            change_reason=update.change_reason or "Pre-upgrade snapshot",
        )
    )

    # Tear down old container
    if agent.container_id:
        try:
            await asyncio.to_thread(_sync_stop_remove, agent.container_id)
        except DockerException as exc:
            logger.warning("Could not remove old container on upgrade: %s", exc)

    # Apply updates
    if update.name:
        agent.name = update.name
    if update.config_override is not None:
        agent.config_override = update.config_override
    agent.template_name = template.metadata.name
    agent.template_version = template.metadata.version
    agent.version += 1

    # Re-spawn container with new config
    try:
        kwargs = _build_container_kwargs(
            template, agent.name, agent.mode, agent.id, agent.config_override
        )
        agent.container_id = await asyncio.to_thread(_sync_run_container, kwargs)
        agent.status = "running"
    except DockerException as exc:
        logger.warning("Container re-spawn failed on upgrade: %s", exc)
        agent.container_id = None
        agent.status = "error"

    await db.commit()
    await db.refresh(agent)
    return agent


# ── Rollback ──────────────────────────────────────────────────────────────────


async def rollback_agent(
    db: AsyncSession,
    agent: Agent,
    target_version: int,
    template_lookup: Callable[[str], AgentTemplate | None],
) -> Agent:
    """Rollback agent to a previous AgentVersion record."""
    result = await db.execute(
        select(AgentVersion).where(
            AgentVersion.agent_id == agent.id,
            AgentVersion.version == target_version,
        )
    )
    history = result.scalar_one_or_none()
    if not history:
        raise ValueError(
            f"Version {target_version} not found for agent {agent.id}"
        )

    template = template_lookup(history.template_name)
    if template is None:
        raise ValueError(f"Template '{history.template_name}' no longer available")

    return await upgrade_agent(
        db,
        agent,
        template,
        AgentUpdate(
            config_override=history.config_override,
            change_reason=f"Rollback to version {target_version}",
        ),
    )
