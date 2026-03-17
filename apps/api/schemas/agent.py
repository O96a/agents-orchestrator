"""
schemas/agent.py — Pydantic request/response schemas for Agent CRUD and version history.
Task 2.12
"""

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, field_validator

# Allowed characters for agent names: letters, digits, hyphens, underscores.
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_MAX_NAME_LEN = 100


class AgentSpawn(BaseModel):
    """Payload for POST /agents — spawn one or more agents from a template."""

    name: str
    template_name: str
    mode: str = "isolated"
    count: int = 1
    config_override: dict[str, Any] = {}

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be empty")
        if len(v) > _MAX_NAME_LEN:
            raise ValueError(f"name must be at most {_MAX_NAME_LEN} characters")
        if not _NAME_RE.match(v):
            raise ValueError("name may only contain letters, digits, hyphens, and underscores")
        return v

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, v: str) -> str:
        if v not in ("isolated", "collaborative"):
            raise ValueError("mode must be 'isolated' or 'collaborative'")
        return v

    @field_validator("count")
    @classmethod
    def validate_count(cls, v: int) -> int:
        if v < 1 or v > 10:
            raise ValueError("count must be between 1 and 10")
        return v


class AgentUpdate(BaseModel):
    """Payload for PATCH /agents/{id} — partial update triggers version history."""

    name: str | None = None
    config_override: dict[str, Any] | None = None
    change_reason: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("name must not be empty")
        if len(v) > _MAX_NAME_LEN:
            raise ValueError(f"name must be at most {_MAX_NAME_LEN} characters")
        if not _NAME_RE.match(v):
            raise ValueError("name may only contain letters, digits, hyphens, and underscores")
        return v


class AgentVersionResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    version: int
    template_name: str
    template_version: str
    config_override: dict[str, Any]
    change_reason: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AgentResponse(BaseModel):
    id: uuid.UUID
    name: str
    template_name: str
    template_version: str
    status: str
    mode: str
    container_id: str | None
    config_override: dict[str, Any]
    persistence: str
    version: int
    spawned_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    last_heartbeat: datetime | None
    task_count: int
    error_message: str | None = None

    @classmethod
    def from_agent(cls, agent: "Any") -> "AgentResponse":
        meta = agent.metadata_ or {}
        return cls(
            id=agent.id,
            name=agent.name,
            template_name=agent.template_name,
            template_version=agent.template_version,
            status=agent.status,
            mode=agent.mode,
            container_id=agent.container_id,
            config_override=agent.config_override,
            persistence=agent.persistence,
            version=agent.version,
            spawned_by=agent.spawned_by,
            created_at=agent.created_at,
            updated_at=agent.updated_at,
            last_heartbeat=agent.last_heartbeat,
            task_count=agent.task_count,
            error_message=meta.get("error_message"),
        )

    model_config = {"from_attributes": True}


class AgentCloneRequest(BaseModel):
    new_name: str

    @field_validator("new_name")
    @classmethod
    def validate_new_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("new_name must not be empty")
        if len(v) > _MAX_NAME_LEN:
            raise ValueError(f"new_name must be at most {_MAX_NAME_LEN} characters")
        if not _NAME_RE.match(v):
            raise ValueError("new_name may only contain letters, digits, hyphens, and underscores")
        return v


class AgentRollbackRequest(BaseModel):
    target_version: int


# ── Health Check Response (Issue #3) ──────────────────────────────────────────

class AgentHealthResponse(BaseModel):
    agent_id: uuid.UUID
    db_status: str
    container_status: str
    is_healthy: bool
    last_heartbeat: datetime | None
    task_count: int


# ── Bulk Operations (Issue #33) ────────────────────────────────────────────────

class AgentBulkRequest(BaseModel):
    """Payload for POST /agents/bulk — batch operation on multiple agents."""

    agent_ids: list[uuid.UUID]
    operation: Literal["stop", "pause", "resume", "delete"]

    @field_validator("agent_ids")
    @classmethod
    def validate_agent_ids(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if not v:
            raise ValueError("agent_ids must not be empty")
        if len(v) > 100:
            raise ValueError("at most 100 agents per bulk operation")
        return v


class AgentBulkResponse(BaseModel):
    success: list[uuid.UUID]
    failed: list[dict]
