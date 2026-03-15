"""
schemas/agent.py — Pydantic request/response schemas for Agent CRUD and version history.
Task 2.12
"""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, field_validator


class AgentSpawn(BaseModel):
    """Payload for POST /agents — spawn one or more agents from a template."""

    name: str
    template_name: str
    mode: str = "isolated"
    count: int = 1
    config_override: dict[str, Any] = {}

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

    model_config = {"from_attributes": True}


class AgentCloneRequest(BaseModel):
    new_name: str


class AgentRollbackRequest(BaseModel):
    target_version: int
