"""
services/template_registry.py — Discover, load, validate, and cache YAML agent templates.
Tasks 2.2, 2.3
"""

import logging
import threading
from pathlib import Path
from typing import Any

import yaml

from schemas.template import AgentTemplate, TemplateDetailResponse, TemplateResponse

logger = logging.getLogger(__name__)

# Resolve templates directory: use TEMPLATES_DIR env var if set, else resolve
# relative to repo root (three levels up from this file in the repo layout).
import os as _os
_TEMPLATES_DIR = Path(_os.environ.get("TEMPLATES_DIR", "")) if _os.environ.get("TEMPLATES_DIR") else Path(__file__).parents[3] / "templates" / "agents"

_cache: dict[str, AgentTemplate] = {}
_lock = threading.RLock()


# ── Loading ───────────────────────────────────────────────────────────────────


def _load_template(path: Path) -> AgentTemplate | None:
    """Parse and Pydantic-validate a single YAML template file."""
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        return AgentTemplate.model_validate(data)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to load template %s: %s", path.name, exc)
        return None


def load_all_templates() -> dict[str, AgentTemplate]:
    """Scan _TEMPLATES_DIR for *.yaml files, return a name→template mapping."""
    loaded: dict[str, AgentTemplate] = {}
    if not _TEMPLATES_DIR.exists():
        logger.warning("Templates directory not found: %s", _TEMPLATES_DIR)
        return loaded
    for yaml_file in sorted(_TEMPLATES_DIR.glob("*.yaml")):
        template = _load_template(yaml_file)
        if template:
            loaded[template.metadata.name] = template
            logger.debug(
                "Loaded template: %s v%s",
                template.metadata.name,
                template.metadata.version,
            )
    logger.info("Loaded %d agent template(s) from disk", len(loaded))
    return loaded


def refresh_cache() -> None:
    """Reload all templates into the in-memory cache (thread-safe)."""
    templates = load_all_templates()
    with _lock:
        _cache.clear()
        _cache.update(templates)
    logger.info("Template cache refreshed — %d template(s) active", len(templates))


# ── Public accessors ──────────────────────────────────────────────────────────


def get_all() -> list[AgentTemplate]:
    with _lock:
        return list(_cache.values())


def get_by_name(name: str) -> AgentTemplate | None:
    with _lock:
        return _cache.get(name)


# ── Response converters ───────────────────────────────────────────────────────


def to_response(template: AgentTemplate) -> TemplateResponse:
    return TemplateResponse(
        name=template.metadata.name,
        displayName=template.metadata.displayName,
        description=template.metadata.description,
        icon=template.metadata.icon,
        category=template.metadata.category,
        version=template.metadata.version,
        author=template.metadata.author,
        tags=template.metadata.tags,
        network_mode=template.spec.network.defaultMode,
        memory=template.spec.resources.memory,
        cpu=template.spec.resources.cpu,
    )


def to_detail_response(template: AgentTemplate) -> TemplateDetailResponse:
    return TemplateDetailResponse(
        name=template.metadata.name,
        displayName=template.metadata.displayName,
        description=template.metadata.description,
        icon=template.metadata.icon,
        category=template.metadata.category,
        version=template.metadata.version,
        author=template.metadata.author,
        tags=template.metadata.tags,
        network_mode=template.spec.network.defaultMode,
        memory=template.spec.resources.memory,
        cpu=template.spec.resources.cpu,
        raw=template.model_dump(),
    )


# ── File-watcher (polling, Task 2.3) ─────────────────────────────────────────

_watcher_thread: threading.Thread | None = None
_watcher_stop = threading.Event()


def _watch_loop(interval: int) -> None:
    """Poll the templates directory every ``interval`` seconds for changes."""
    mtime_snapshot: dict[str, float] = {}

    while not _watcher_stop.wait(interval):
        if not _TEMPLATES_DIR.exists():
            continue
        current: dict[str, float] = {
            f.name: f.stat().st_mtime for f in _TEMPLATES_DIR.glob("*.yaml")
        }
        if current != mtime_snapshot:
            mtime_snapshot = current
            logger.info("Template directory changed — reloading cache")
            refresh_cache()


def start_watcher(interval: int = 30) -> None:
    """Start the background polling thread (daemon, non-blocking)."""
    global _watcher_thread
    _watcher_stop.clear()
    _watcher_thread = threading.Thread(
        target=_watch_loop,
        args=(interval,),
        daemon=True,
        name="template-watcher",
    )
    _watcher_thread.start()
    logger.info("Template file-watcher started (interval=%ds)", interval)


def stop_watcher() -> None:
    """Signal the watcher thread to exit and wait up to 5 s."""
    _watcher_stop.set()
    if _watcher_thread and _watcher_thread.is_alive():
        _watcher_thread.join(timeout=5)
    logger.info("Template file-watcher stopped")
