"""
schemas/plugin.py — Pydantic response schemas for the plugin system.
Phase 11, Task 11.7
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PluginResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID | None = None
    name: str
    description: str | None = None
    version: str = "1.0.0"
    author: str = "agents-orchestrator"
    entry_point: str = ""
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)
    schema_: dict[str, Any] = Field(default_factory=dict, alias="schema")

    model_config = ConfigDict(populate_by_name=True)


class PluginListResponse(BaseModel):
    plugins: list[PluginResponse]
    total: int


class PluginToggleRequest(BaseModel):
    enabled: bool


class PluginExecuteRequest(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)


class PluginExecuteResponse(BaseModel):
    name: str
    result: dict[str, Any] | None = None
    error: str | None = None
