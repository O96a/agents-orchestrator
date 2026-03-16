"""
schemas/orchestrator.py — Pydantic request/response schemas for the Orchestrator.

Phase 4
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel


# ── Intent ────────────────────────────────────────────────────────────────────


class IntentType(str, Enum):
    """Admin message intent categories."""

    deploy = "deploy"
    task = "task"
    query = "query"
    manage = "manage"
    settings = "settings"
    chat = "chat"


class Intent(BaseModel):
    type: IntentType
    confidence: float = 1.0


# ── Messages ──────────────────────────────────────────────────────────────────


class ChatMessage(BaseModel):
    role: str  # "user" | "assistant" | "system"
    content: str


# ── Task decomposition ────────────────────────────────────────────────────────


class PipelineStep(BaseModel):
    id: str
    role: str
    description: str
    inputs: list[str] = []
    outputs: list[str] = []


class TaskPlan(BaseModel):
    pipeline_name: str
    description: str
    steps: list[PipelineStep]


# ── Request / Response ────────────────────────────────────────────────────────


class OrchestratorChatRequest(BaseModel):
    """POST /orchestrator/chat payload."""

    model_config = {"protected_namespaces": ()}

    session_id: uuid.UUID | None = None  # null → create new session
    message: str
    model_override: str | None = None  # Phase 9: optional model override for comparison


class OrchestratorChatResponse(BaseModel):
    model_config = {"protected_namespaces": ()}

    session_id: uuid.UUID
    message: ChatMessage
    intent: Intent
    model_used: str
    used_fallback: bool = False


# ── Session schemas ───────────────────────────────────────────────────────────


class SessionResponse(BaseModel):
    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime
    message_count: int

    model_config = {"from_attributes": True}


class SessionDetailResponse(SessionResponse):
    messages: list[dict[str, Any]]
    context: dict[str, Any]


# ── Recommendations ───────────────────────────────────────────────────────────


class RecommendationResponse(BaseModel):
    suggestions: list[str]
    resource_summary: dict[str, Any]
    runnable_templates: list[str]
