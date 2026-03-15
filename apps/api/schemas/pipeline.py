"""
schemas/pipeline.py — Pydantic request/response schemas for Pipelines and Tasks.

Phase 6, Task 6.12
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


# ── Task schemas ───────────────────────────────────────────────────────────────


class TaskResponse(BaseModel):
    id: uuid.UUID
    pipeline_id: uuid.UUID
    agent_id: uuid.UUID | None
    role: str
    prompt: str
    depends_on: list[uuid.UUID]
    is_feedback: bool
    feedback_for: uuid.UUID | None
    status: str
    priority: int
    result: str | None
    token_input: int
    token_output: int
    duration_ms: int | None
    attempts: int
    max_attempts: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class TaskRetryRequest(BaseModel):
    reset_result: bool = True


# ── Pipeline creation schemas ─────────────────────────────────────────────────


class PipelineCreate(BaseModel):
    """Create a pipeline from natural language — engine decomposes automatically."""

    user_input: str = Field(..., min_length=1, max_length=2000)
    channel: str = Field("api", max_length=20)
    channel_user_id: str | None = Field(None, max_length=200)
    template_id: uuid.UUID | None = None


class PipelineStepInput(BaseModel):
    """A single step definition in an explicit DAG request."""

    id: str = Field(..., description="Temporary string key used to reference dependencies")
    role: str = Field(..., max_length=50)
    description: str
    depends_on: list[str] = Field(default_factory=list)
    is_feedback: bool = False
    feedback_for: str | None = None
    priority: int = 5


class PipelineFromDagRequest(BaseModel):
    """Create a pipeline from an explicitly specified DAG."""

    name: str | None = Field(None, max_length=200)
    user_input: str = Field(..., min_length=1, max_length=2000)
    channel: str = Field("api", max_length=20)
    channel_user_id: str | None = Field(None, max_length=200)
    steps: list[PipelineStepInput] = Field(..., min_length=1)


class PipelineRerunRequest(BaseModel):
    reset_tasks: bool = True


# ── Pipeline template schemas ─────────────────────────────────────────────────


class PipelineTemplateCreate(BaseModel):
    name: str = Field(..., max_length=100)
    description: str | None = None
    category: str | None = Field(None, max_length=50)
    plan: dict
    variables: list = Field(default_factory=list)


class PipelineTemplateResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    category: str | None
    plan: dict
    variables: list
    use_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Pipeline response schemas ─────────────────────────────────────────────────


class PipelineResponse(BaseModel):
    id: uuid.UUID
    name: str | None
    user_input: str
    status: str
    channel: str
    channel_user_id: str | None
    template_id: uuid.UUID | None
    result: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    tasks: list[TaskResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class PipelineSummaryResponse(BaseModel):
    id: uuid.UUID
    name: str | None
    user_input: str
    status: str
    channel: str
    task_count: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    model_config = {"from_attributes": True}


# ── WebSocket event schemas ───────────────────────────────────────────────────


class PipelineUpdateEvent(BaseModel):
    type: str = "pipeline_update"
    pipeline_id: str
    status: str
    task_statuses: dict[str, str] = Field(default_factory=dict)
    ts: float
