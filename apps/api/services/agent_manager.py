"""
services/agent_manager.py — Spawn, stop, pause, resume, clone, upgrade, rollback.
Tasks 2.5, 2.6, 2.7, 2.8 | Issues #1 #8 #18 #21 #23 #34
"""

import asyncio
import json
import logging
import uuid
from typing import Callable

from docker.errors import DockerException, NotFound
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.docker_client import get_docker
from models.agent import Agent, AgentMemory, AgentState, AgentStatusHistory, AgentVersion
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

    # Initial version history record (Task 2.8) with full snapshot (Issue #1)
    full_snapshot = {
        "template_name": template.metadata.name,
        "template_version": template.metadata.version,
        "config_override": payload.config_override,
        "quotas": {},
    }
    db.add(
        AgentVersion(
            agent_id=agent_id,
            version=1,
            template_name=template.metadata.name,
            template_version=template.metadata.version,
            config_override=payload.config_override,
            config_snapshot=full_snapshot,
            changelog="Initial spawn",
            created_by=spawned_by,
            change_reason="Initial spawn",
        )
    )

    # Initial status history entry (Issue #34)
    db.add(
        AgentStatusHistory(
            agent_id=agent_id,
            from_status=None,
            to_status=status,
            reason="spawn",
            container_id=container_id,
        )
    )

    await db.commit()
    await db.refresh(agent)
    return agent


# ── Status history helper (Issue #34) ────────────────────────────────────────


async def _record_status_change(
    db: AsyncSession,
    agent: Agent,
    new_status: str,
    reason: str | None = None,
) -> None:
    """Append an AgentStatusHistory row whenever an agent's status changes."""
    db.add(
        AgentStatusHistory(
            agent_id=agent.id,
            from_status=agent.status,
            to_status=new_status,
            reason=reason,
            container_id=agent.container_id,
        )
    )


# ── Stop ──────────────────────────────────────────────────────────────────────


async def stop_agent(db: AsyncSession, agent: Agent, reason: str = "user_stop") -> Agent:
    """Stop + remove the Docker container; mark agent stopped."""
    if agent.container_id:
        try:
            await asyncio.to_thread(_sync_stop_remove, agent.container_id)
        except DockerException as exc:
            logger.warning("Error stopping container %s: %s", agent.container_id, exc)

    await _record_status_change(db, agent, "stopped", reason)
    agent.status = "stopped"
    agent.container_id = None
    await db.commit()
    await db.refresh(agent)
    return agent


# ── Pause / Resume ────────────────────────────────────────────────────────────


async def pause_agent(db: AsyncSession, agent: Agent, state: dict | None = None) -> Agent:
    """SIGSTOP / cgroup-freeze the running container.

    Issue #21: optionally persist serialised task state so resume can
    restore from the exact point of pause.
    """
    if agent.container_id:
        try:
            await asyncio.to_thread(_sync_pause, agent.container_id)
        except DockerException as exc:
            logger.warning("Error pausing container %s: %s", agent.container_id, exc)
            raise

    # Persist supplied state snapshot (Issue #21)
    if state is not None:
        db.add(AgentState(agent_id=agent.id, state=state))

    await _record_status_change(db, agent, "paused", "user_pause")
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
    await _record_status_change(db, agent, "running", "user_resume")
    agent.status = "running"
    await db.commit()
    await db.refresh(agent)
    return agent


# ── Clone (Issue #23) ─────────────────────────────────────────────────────────


async def clone_agent(
    db: AsyncSession,
    source: Agent,
    template: AgentTemplate,
    new_name: str,
    spawned_by: uuid.UUID,
    include_memory: bool = False,
) -> Agent:
    """Clone an existing agent's config into a brand-new agent.

    Issue #23: optionally copy the source agent's memory entries to the clone.
    """
    payload = AgentSpawn(
        name=new_name,
        template_name=source.template_name,
        mode=source.mode,
        config_override=dict(source.config_override),
    )
    new_agent = await spawn_agent(db, payload, template, spawned_by)

    if include_memory:
        # Copy all non-expired memory entries to the new agent
        from services import agent_memory as mem_svc
        memories = await mem_svc.list_memories(db, source.id)
        for m in memories:
            await mem_svc.save_memory(
                db, new_agent.id, m.key, dict(m.value),
                ttl_days=None,  # caller can set TTL separately
            )

    return new_agent


# ── Upgrade (Issue #1 enhanced) ───────────────────────────────────────────────


async def upgrade_agent(
    db: AsyncSession,
    agent: Agent,
    template: AgentTemplate,
    update: AgentUpdate,
    created_by: uuid.UUID | None = None,
) -> Agent:
    """
    Apply config changes, snapshot current version, restart container.
    Issue #1 — store config_snapshot (full config), changelog, created_by.
    """
    full_snapshot = {
        "template_name": agent.template_name,
        "template_version": agent.template_version,
        "config_override": dict(agent.config_override),
        "quotas": dict(agent.quotas) if agent.quotas else {},
    }
    db.add(
        AgentVersion(
            agent_id=agent.id,
            version=agent.version,
            template_name=agent.template_name,
            template_version=agent.template_version,
            config_override=dict(agent.config_override),
            config_snapshot=full_snapshot,
            changelog=update.change_reason,
            created_by=created_by,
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
        await _record_status_change(db, agent, "running", "upgrade")
        agent.status = "running"
    except DockerException as exc:
        logger.warning("Container re-spawn failed on upgrade: %s", exc)
        agent.container_id = None
        await _record_status_change(db, agent, "error", f"upgrade_failed: {exc}")
        agent.status = "error"

    await db.commit()
    await db.refresh(agent)
    return agent


# ── Hot-reload config (Issue #18) ─────────────────────────────────────────────

# Fields that can be changed without container restart
_HOT_RELOADABLE = frozenset({"env", "plugins", "rate_limit_rpm", "description"})


async def hot_reload_config(
    db: AsyncSession,
    agent: Agent,
    patch: dict,
) -> tuple[Agent, bool, str | None]:
    """Apply a partial config patch to a running agent without restart.

    Returns (agent, reloaded, restart_reason):
      reloaded=True  → applied in-memory via Redis signal
      reloaded=False → requires_restart, restart_reason explains why
    """
    non_hot = [k for k in patch if k not in _HOT_RELOADABLE]
    if non_hot:
        return agent, False, f"Fields require restart: {', '.join(non_hot)}"

    # Merge patch into config_override
    merged = dict(agent.config_override)
    merged.update(patch)
    agent.config_override = merged

    # Notify agent container via Redis if available (best-effort)
    try:
        from core.redis_client import get_redis
        redis = await get_redis()
        channel = f"agent:{agent.id}:config"
        await redis.publish(channel, json.dumps(patch))
        logger.info("Hot-reload signal sent on %s", channel)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not publish hot-reload signal: %s", exc)

    await db.commit()
    await db.refresh(agent)
    return agent, True, None


# ── Rollback ──────────────────────────────────────────────────────────────────


async def rollback_agent(
    db: AsyncSession,
    agent: Agent,
    target_version: int,
    template_lookup: Callable[[str], AgentTemplate | None],
    created_by: uuid.UUID | None = None,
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
        created_by=created_by,
    )


# ── Update quotas (Issue #8) ──────────────────────────────────────────────────


_DEFAULT_QUOTAS = {
    "max_cpu_percent": 80,
    "max_memory_mb": 512,
    "max_concurrent_tasks": 5,
    "max_tokens_per_hour": 100_000,
}


async def update_quotas(
    db: AsyncSession,
    agent: Agent,
    quotas: dict,
) -> Agent:
    """Set per-agent resource quotas (soft/hard limits tracked externally)."""
    merged = {**_DEFAULT_QUOTAS, **quotas}
    agent.quotas = merged
    await db.commit()
    await db.refresh(agent)
    return agent


# ── Paused state retrieval (Issue #21) ───────────────────────────────────────


async def get_latest_state(
    db: AsyncSession,
    agent_id: uuid.UUID,
) -> AgentState | None:
    """Return the most recent persisted state snapshot for an agent."""
    result = await db.execute(
        select(AgentState)
        .where(AgentState.agent_id == agent_id)
        .order_by(AgentState.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()

