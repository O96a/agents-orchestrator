"""
schemas/agent.py — Pydantic request/response schemas for Agent (container orchestrator).

Issue #86: Simplified to spawn + stop + delete only.
"""

import re
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, field_validator

_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_MAX_NAME_LEN = 100
_SUPPORTED_TEMPLATES = frozenset({"openclaw", "claude-code"})


class AgentSpawn(BaseModel):
    """Payload for POST /agents — spawn an agent from a template."""

    name: str
    template: str
    mode: str = "isolated"
    # Optional resource overrides (memory e.g. '2Gi', cpu e.g. '1.0')
    resources: dict[str, Any] = {}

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

    @field_validator("template")
    @classmethod
    def validate_template(cls, v: str) -> str:
        if v not in _SUPPORTED_TEMPLATES:
            raise ValueError(f"template must be one of: {', '.join(sorted(_SUPPORTED_TEMPLATES))}")
        return v


class AgentResponse(BaseModel):
    id: uuid.UUID
    name: str
    template: str
    image: str
    status: str
    mode: str
    container_id: str | None
    container_url: str | None
    resources: dict[str, Any]
    spawned_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    last_heartbeat: datetime | None

    model_config = {"from_attributes": True}


class AgentConfigResponse(BaseModel):
    """Live configuration of a deployed agent (template defaults merged with stored overrides)."""

    llm_provider: str
    llm_model: str
    llm_context_window: int
    available_models: list[str]
    tools: list[str]
    available_tools: list[str]
    plugins: list[str]
    max_concurrent_tasks: int
    system_prompt: str
    # Read-only infrastructure fields
    memory: str
    cpu: str
    network_mode: str


class AgentConfigUpdate(BaseModel):
    """Mutable fields accepted by PATCH /agents/{id}/config."""

    llm_model: str | None = None
    system_prompt: str | None = None
    tools: list[str] | None = None
    max_concurrent_tasks: int | None = None
