"""
routers/settings.py — Dashboard settings: spawn defaults, resource thresholds,
Ollama config, channel toggles, and system backup controls.
Phase 5, Task 5.10
"""

from __future__ import annotations

import json
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from core.dependencies import require_admin
from core.redis_client import get_redis
from models.user import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings", tags=["settings"])

_SETTINGS_KEY = "system:settings"


# ── Schema ────────────────────────────────────────────────────────────────────


class SpawnDefaults(BaseModel):
    default_mode: str = "isolated"
    default_persistence: str = "stateful"
    default_memory: str = "512m"
    default_cpu: str = "0.5"


class ResourceThresholds(BaseModel):
    max_agents: int = 20
    min_free_ram_mb: int = 512
    max_cpu_load_pct: float = 80.0
    min_free_disk_gb: float = 5.0


class OllamaConfig(BaseModel):
    host: str = "https://api.ollama.com"
    orchestrator_model: str = "llama3.2"
    agent_model: str = "llama3.2"
    fallback_model: str = "mistral"
    timeout: int = 30


class ChannelToggles(BaseModel):
    whatsapp_enabled: bool = False
    telegram_enabled: bool = False
    webhook_enabled: bool = True


class DashboardPreferences(BaseModel):
    default_theme: str = "dark"
    metrics_refresh_interval_s: int = 1
    alert_heartbeat_timeout_s: int = 60


class SystemSettings(BaseModel):
    spawn_defaults: SpawnDefaults = SpawnDefaults()
    resource_thresholds: ResourceThresholds = ResourceThresholds()
    ollama: OllamaConfig = OllamaConfig()
    channels: ChannelToggles = ChannelToggles()
    dashboard: DashboardPreferences = DashboardPreferences()


class SettingsPartialUpdate(BaseModel):
    spawn_defaults: SpawnDefaults | None = None
    resource_thresholds: ResourceThresholds | None = None
    ollama: OllamaConfig | None = None
    channels: ChannelToggles | None = None
    dashboard: DashboardPreferences | None = None


# ── Helpers ───────────────────────────────────────────────────────────────────


async def _load_settings() -> SystemSettings:
    redis = await get_redis()
    raw = await redis.get(_SETTINGS_KEY)
    if raw:
        data = json.loads(raw.decode() if isinstance(raw, bytes) else raw)
        return SystemSettings(**data)
    return SystemSettings()


async def _save_settings(settings: SystemSettings) -> None:
    redis = await get_redis()
    await redis.set(_SETTINGS_KEY, settings.model_dump_json())


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.get("", response_model=SystemSettings)
async def get_settings(
    _: Annotated[User, Depends(require_admin)],
) -> SystemSettings:
    """Return current system settings."""
    return await _load_settings()


@router.put("", response_model=SystemSettings)
async def replace_settings(
    payload: SystemSettings,
    _: Annotated[User, Depends(require_admin)],
) -> SystemSettings:
    """Replace all settings (full update)."""
    await _save_settings(payload)
    return payload


@router.patch("", response_model=SystemSettings)
async def update_settings(
    payload: SettingsPartialUpdate,
    _: Annotated[User, Depends(require_admin)],
) -> SystemSettings:
    """Patch individual settings sections."""
    current = await _load_settings()

    if payload.spawn_defaults is not None:
        current.spawn_defaults = payload.spawn_defaults
    if payload.resource_thresholds is not None:
        current.resource_thresholds = payload.resource_thresholds
    if payload.ollama is not None:
        current.ollama = payload.ollama
    if payload.channels is not None:
        current.channels = payload.channels
    if payload.dashboard is not None:
        current.dashboard = payload.dashboard

    await _save_settings(current)
    return current


@router.post("/reset", response_model=SystemSettings)
async def reset_settings(
    _: Annotated[User, Depends(require_admin)],
) -> SystemSettings:
    """Reset all settings to defaults."""
    defaults = SystemSettings()
    await _save_settings(defaults)
    return defaults
