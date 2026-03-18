"""
routers/plugins.py — Plugin management endpoints.
Phase 11, Task 11.7

GET  /plugins          — list all registered plugins
GET  /plugins/{name}   — get single plugin details
POST /plugins/{name}/toggle — enable/disable a plugin (admin only)
POST /plugins/{name}/execute — manually execute a plugin (admin only)
POST /plugins/reload   — hot-reload all plugins from disk (admin only)
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import Response

from core.dependencies import get_current_user, require_admin
from models.user import User
from plugins.base import PluginError
from schemas.plugin import (
    PluginExecuteRequest,
    PluginExecuteResponse,
    PluginListResponse,
    PluginResponse,
    PluginToggleRequest,
)
from services import plugin_manager

from fastapi import Depends

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/plugins", tags=["plugins"])


def _to_response(meta: dict) -> PluginResponse:
    return PluginResponse(
        name=meta["name"],
        description=meta.get("description"),
        version=meta.get("version", "1.0.0"),
        author=meta.get("author", "agents-orchestrator"),
        entry_point=meta.get("entry_point", ""),
        enabled=meta.get("enabled", True),
        config=meta.get("config", {}),
        schema=meta.get("schema", {}),
    )


@router.get("", response_model=PluginListResponse)
async def list_plugins(
    _: Annotated[User, Depends(get_current_user)],
) -> PluginListResponse:
    """Return all registered plugins with their metadata and enabled state."""
    all_meta = plugin_manager.get_all()
    return PluginListResponse(
        plugins=[_to_response(m) for m in all_meta],
        total=len(all_meta),
    )


@router.get("/{name}", response_model=PluginResponse)
async def get_plugin(
    name: str,
    _: Annotated[User, Depends(get_current_user)],
) -> PluginResponse:
    """Return details for a single plugin."""
    plugin = plugin_manager.get_by_name(name)
    if plugin is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Plugin '{name}' not found")
    meta = {**plugin.meta(), "enabled": plugin_manager.is_enabled(name)}
    return _to_response(meta)


@router.post("/{name}/toggle", response_model=PluginResponse)
async def toggle_plugin(
    name: str,
    body: PluginToggleRequest,
    admin: Annotated[User, Depends(require_admin)],
) -> PluginResponse:
    """Enable or disable a plugin. Admin only."""
    found = await plugin_manager.set_enabled(name, body.enabled)
    if not found:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Plugin '{name}' not found")
    plugin = plugin_manager.get_by_name(name)
    meta = {**plugin.meta(), "enabled": plugin_manager.is_enabled(name)}  # type: ignore[union-attr]
    logger.info("Admin %s toggled plugin '%s' → enabled=%s", admin.email, name, body.enabled)
    return _to_response(meta)


@router.post("/{name}/execute", response_model=PluginExecuteResponse)
async def execute_plugin(
    name: str,
    body: PluginExecuteRequest,
    admin: Annotated[User, Depends(require_admin)],
) -> PluginExecuteResponse:
    """Manually execute a plugin with the given params. Admin only."""
    try:
        result = await plugin_manager.execute(name, body.params)
        return PluginExecuteResponse(name=name, result=result)
    except PluginError as exc:
        return PluginExecuteResponse(name=name, error=str(exc))
    except Exception as exc:
        logger.error("Plugin execution error for '%s': %s", name, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unexpected error executing plugin '{name}': {exc}",
        )


@router.post("/reload", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def reload_plugins(
    admin: Annotated[User, Depends(require_admin)],
) -> Response:
    """Hot-reload all plugins from disk. Admin only."""
    logger.info("Admin %s triggered plugin hot-reload", admin.email)
    await plugin_manager.discover_and_load()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
