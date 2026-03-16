"""
services/plugin_manager.py — Plugin discovery, registration, execution, toggle, hot-reload.
Phase 11, Task 11.2 & 11.4

* Scans the `plugins/` directory for Python modules that expose a `plugin`
  attribute that is an instance of BasePlugin.
* Registers plugins in an in-memory registry plus the `tool_plugins` DB table
  (toggle/enable state is persisted there).
* Supports hot-reload via a watchdog file-system watcher (100 ms debounce).
* Thread-safe: all mutations protected by asyncio.Lock.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import sys
import threading
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from core.database import AsyncSessionLocal
from models.plugin import ToolPlugin
from plugins.base import BasePlugin, PluginError

logger = logging.getLogger(__name__)

# Resolve plugins/ dir: use PLUGINS_DIR env var if set, else resolve relative to repo root
import os as _os
_PLUGINS_DIR = Path(_os.environ.get("PLUGINS_DIR", "")) if _os.environ.get("PLUGINS_DIR") else Path(__file__).parents[3] / "plugins"

# In-memory registry: name → plugin instance
_registry: dict[str, BasePlugin] = {}
_enabled: dict[str, bool] = {}
_lock = asyncio.Lock()

# ── Discovery & Loading ────────────────────────────────────────────────────────


def _load_module(path: Path) -> BasePlugin | None:
    """Import a plugin file and return its `plugin` attribute, or None on error."""
    try:
        module_name = f"_plugin_{path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        # Replace existing module so hot-reload works
        sys.modules[module_name] = mod
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        plugin_obj = getattr(mod, "plugin", None)
        if not isinstance(plugin_obj, BasePlugin):
            logger.warning("Plugin file %s does not expose a BasePlugin instance", path.name)
            return None
        return plugin_obj
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to load plugin from %s: %s", path.name, exc)
        return None


async def _upsert_plugin_db(plugin: BasePlugin, enabled: bool) -> None:
    """Insert or update the plugin record in the DB (non-blocking)."""
    try:
        async with AsyncSessionLocal() as session:
            stmt = (
                pg_insert(ToolPlugin)
                .values(
                    name=plugin.name,
                    description=plugin.description,
                    entry_point=str(_PLUGINS_DIR / f"{plugin.name}.py"),
                    config={},
                    enabled=enabled,
                )
                .on_conflict_do_update(
                    index_elements=["name"],
                    set_={"description": plugin.description, "entry_point": str(_PLUGINS_DIR / f"{plugin.name}.py")},
                )
            )
            await session.execute(stmt)
            await session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not upsert plugin '%s' to DB: %s", plugin.name, exc)


async def discover_and_load(db_session=None) -> None:
    """Scan plugins/ dir, load all plugins, sync enabled state from DB."""
    if not _PLUGINS_DIR.exists():
        logger.warning("Plugins directory not found: %s", _PLUGINS_DIR)
        return

    # Load DB enabled state
    db_enabled: dict[str, bool] = {}
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(select(ToolPlugin))
            for row in result.scalars():
                db_enabled[row.name] = row.enabled
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not read plugin states from DB: %s", exc)

    async with _lock:
        # Teardown old instances
        for old_plugin in list(_registry.values()):
            try:
                await old_plugin.teardown()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Error tearing down plugin '%s': %s", old_plugin.name, exc)

        _registry.clear()
        _enabled.clear()

        skip = {"base.py", "__init__.py"}
        for py_file in sorted(_PLUGINS_DIR.glob("*.py")):
            if py_file.name in skip:
                continue
            plugin = _load_module(py_file)
            if plugin is None:
                continue
            try:
                await plugin.setup()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Plugin setup failed for '%s': %s", py_file.name, exc)
                continue

            enabled = db_enabled.get(plugin.name, True)
            _registry[plugin.name] = plugin
            _enabled[plugin.name] = enabled
            logger.info("Loaded plugin '%s' v%s (enabled=%s)", plugin.name, plugin.version, enabled)

            # Persist to DB
            asyncio.create_task(_upsert_plugin_db(plugin, enabled))

    logger.info("Plugin discovery complete — %d plugin(s) loaded", len(_registry))


# ── Registry accessors ─────────────────────────────────────────────────────────


def get_all() -> list[dict[str, Any]]:
    """Return metadata for all registered plugins."""
    return [
        {**p.meta(), "enabled": _enabled.get(p.name, True)}
        for p in _registry.values()
    ]


def get_by_name(name: str) -> BasePlugin | None:
    return _registry.get(name)


def is_enabled(name: str) -> bool:
    return _enabled.get(name, False)


# ── Toggle ─────────────────────────────────────────────────────────────────────


async def set_enabled(name: str, enabled: bool) -> bool:
    """Enable or disable a plugin (in-memory + DB). Returns False if not found."""
    if name not in _registry:
        return False
    async with _lock:
        _enabled[name] = enabled
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                update(ToolPlugin).where(ToolPlugin.name == name).values(enabled=enabled)
            )
            await session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not persist toggle for '%s': %s", name, exc)
    logger.info("Plugin '%s' %s", name, "enabled" if enabled else "disabled")
    return True


# ── Execution ──────────────────────────────────────────────────────────────────


async def execute(name: str, params: dict[str, Any]) -> dict[str, Any]:
    """Execute a plugin by name. Raises PluginError on logic errors."""
    plugin = _registry.get(name)
    if plugin is None:
        raise PluginError(f"Plugin '{name}' not found")
    if not _enabled.get(name, False):
        raise PluginError(f"Plugin '{name}' is disabled")
    return await plugin.execute(params)


# ── Hot-reload (watchdog / polling fallback) ───────────────────────────────────

_watcher_thread: threading.Thread | None = None
_watcher_stop = threading.Event()


def _run_watcher(loop: asyncio.AbstractEventLoop, interval_ms: float = 100) -> None:
    """Poll the plugins/ directory for changes and trigger async reload."""
    mtimes: dict[str, float] = {}

    def _snapshot() -> dict[str, float]:
        if not _PLUGINS_DIR.exists():
            return {}
        return {
            str(p): p.stat().st_mtime
            for p in _PLUGINS_DIR.glob("*.py")
            if p.name not in {"base.py", "__init__.py"}
        }

    mtimes = _snapshot()
    while not _watcher_stop.is_set():
        time.sleep(interval_ms / 1000)
        current = _snapshot()
        if current != mtimes:
            logger.info("Plugin directory change detected — reloading plugins…")
            mtimes = current
            asyncio.run_coroutine_threadsafe(discover_and_load(), loop).result(timeout=30)


def start_watcher() -> None:
    global _watcher_thread
    if _watcher_thread and _watcher_thread.is_alive():
        return
    _watcher_stop.clear()
    loop = asyncio.get_event_loop()
    _watcher_thread = threading.Thread(
        target=_run_watcher, args=(loop,), daemon=True, name="plugin-watcher"
    )
    _watcher_thread.start()
    logger.info("Plugin file watcher started (100 ms debounce)")


def stop_watcher() -> None:
    _watcher_stop.set()
    if _watcher_thread:
        _watcher_thread.join(timeout=2)
    logger.info("Plugin file watcher stopped")
