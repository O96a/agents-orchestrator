"""
services/agent_memory.py — Persistent key/value memory for stateful agents.

Issue #5: Agent Memory & State Persistence
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent import AgentMemory


async def save_memory(
    db: AsyncSession,
    agent_id: uuid.UUID,
    key: str,
    value: dict,
    ttl_days: int | None = None,
) -> AgentMemory:
    """Upsert a memory entry for an agent. Creates or updates by (agent_id, key)."""
    result = await db.execute(
        select(AgentMemory).where(
            AgentMemory.agent_id == agent_id,
            AgentMemory.key == key,
        )
    )
    memory = result.scalar_one_or_none()

    expires_at = None
    if ttl_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=ttl_days)

    if memory:
        memory.value = value
        memory.updated_at = datetime.now(timezone.utc)
        memory.expires_at = expires_at
    else:
        memory = AgentMemory(
            agent_id=agent_id,
            key=key,
            value=value,
            expires_at=expires_at,
        )
        db.add(memory)

    await db.commit()
    await db.refresh(memory)
    return memory


async def load_memory(
    db: AsyncSession,
    agent_id: uuid.UUID,
    key: str,
) -> AgentMemory | None:
    """Retrieve a memory entry; returns None if expired or missing."""
    result = await db.execute(
        select(AgentMemory).where(
            AgentMemory.agent_id == agent_id,
            AgentMemory.key == key,
        )
    )
    memory = result.scalar_one_or_none()
    if memory is None:
        return None
    # Honour TTL expiration
    if memory.expires_at and memory.expires_at < datetime.now(timezone.utc):
        await db.delete(memory)
        await db.commit()
        return None
    return memory


async def list_memories(
    db: AsyncSession,
    agent_id: uuid.UUID,
) -> list[AgentMemory]:
    """Return all non-expired memory entries for an agent."""
    result = await db.execute(
        select(AgentMemory).where(AgentMemory.agent_id == agent_id)
    )
    memories = result.scalars().all()
    now = datetime.now(timezone.utc)
    return [m for m in memories if m.expires_at is None or m.expires_at >= now]


async def delete_memory(
    db: AsyncSession,
    agent_id: uuid.UUID,
    key: str,
) -> bool:
    """Delete a memory entry. Returns True if it existed."""
    result = await db.execute(
        delete(AgentMemory).where(
            AgentMemory.agent_id == agent_id,
            AgentMemory.key == key,
        ).returning(AgentMemory.id)
    )
    await db.commit()
    return result.rowcount > 0


async def clear_all_memories(
    db: AsyncSession,
    agent_id: uuid.UUID,
) -> int:
    """Delete all memory entries for an agent. Returns count removed."""
    result = await db.execute(
        delete(AgentMemory).where(AgentMemory.agent_id == agent_id).returning(AgentMemory.id)
    )
    await db.commit()
    return result.rowcount


async def purge_expired_memories(db: AsyncSession) -> int:
    """Delete all globally expired memories. Called by maintenance worker."""
    now = datetime.now(timezone.utc)
    result = await db.execute(
        delete(AgentMemory)
        .where(AgentMemory.expires_at.isnot(None), AgentMemory.expires_at < now)
        .returning(AgentMemory.id)
    )
    await db.commit()
    return result.rowcount
