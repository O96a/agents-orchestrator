"""
services/plugin_bridge.py — Parse <plugin_call> tags from agent output.
Phase 11, Task 11.3

Agent output may contain one or more blocks of the form:

    <plugin_call name="http_request">
    {"url": "https://api.example.com/data", "method": "GET"}
    </plugin_call>

The bridge:
  1. Finds all such tags via regex.
  2. Routes each call to plugin_manager.execute().
  3. Replaces the tag with a <plugin_result> block containing the JSON output.
  4. Logs every invocation to the `events` table (Task 11.9).

Usage::

    processed_text, results = await process_agent_output(raw_output, agent_id=agent.id)
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from core.database import AsyncSessionLocal
from models.event import Event
from plugins.base import PluginError
from services import plugin_manager

logger = logging.getLogger(__name__)

# Matches <plugin_call name="...">...</plugin_call> (non-greedy, dotall)
_PLUGIN_TAG_RE = re.compile(
    r'<plugin_call\s+name=["\'](?P<name>[^"\']+)["\']>\s*(?P<params>.*?)\s*</plugin_call>',
    re.DOTALL | re.IGNORECASE,
)


async def _log_event(
    plugin_name: str,
    params: dict[str, Any],
    result: dict[str, Any] | None,
    error: str | None,
    agent_id: uuid.UUID | None,
) -> None:
    """Persist a plugin_call event to the events table."""
    try:
        async with AsyncSessionLocal() as session:
            event = Event(
                event_type="plugin_call",
                source="plugin_bridge",
                agent_id=agent_id,
                data={
                    "plugin": plugin_name,
                    "params": params,
                    "result": result,
                    "error": error,
                },
            )
            session.add(event)
            await session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not log plugin_call event: %s", exc)


async def _execute_one(
    plugin_name: str,
    params: dict[str, Any],
    agent_id: uuid.UUID | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Execute a single plugin call; return (result, error_message)."""
    try:
        result = await plugin_manager.execute(plugin_name, params)
        await _log_event(plugin_name, params, result, None, agent_id)
        return result, None
    except PluginError as exc:
        err = str(exc)
        logger.warning("Plugin '%s' error: %s", plugin_name, err)
        await _log_event(plugin_name, params, None, err, agent_id)
        return None, err
    except Exception as exc:  # noqa: BLE001
        err = f"Unexpected error in plugin '{plugin_name}': {exc}"
        logger.error(err)
        await _log_event(plugin_name, params, None, err, agent_id)
        return None, err


async def process_agent_output(
    text: str,
    agent_id: uuid.UUID | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Scan *text* for <plugin_call> tags, execute each, inject results.

    Returns:
        processed_text: original text with tags replaced by <plugin_result> blocks.
        call_records:   list of {name, params, result, error} dicts for callers.
    """
    call_records: list[dict[str, Any]] = []

    async def _replace(match: re.Match) -> str:  # type: ignore[type-arg]
        plugin_name = match.group("name")
        raw_params = match.group("params").strip()

        # Parse JSON params
        try:
            params = json.loads(raw_params) if raw_params else {}
        except json.JSONDecodeError as exc:
            error_msg = f"Invalid JSON params for plugin '{plugin_name}': {exc}"
            logger.warning(error_msg)
            call_records.append({"name": plugin_name, "params": raw_params, "result": None, "error": error_msg})
            return f'<plugin_result name="{plugin_name}" error="{error_msg}">null</plugin_result>'

        result, error = await _execute_one(plugin_name, params, agent_id)
        call_records.append({"name": plugin_name, "params": params, "result": result, "error": error})

        if error:
            return (
                f'<plugin_result name="{plugin_name}" error="{error}">'
                f'null'
                f'</plugin_result>'
            )
        result_json = json.dumps(result, ensure_ascii=False)
        return f'<plugin_result name="{plugin_name}">{result_json}</plugin_result>'

    # Process all matches sequentially (preserve ordering in text)
    processed = text
    for match in list(_PLUGIN_TAG_RE.finditer(text)):
        replacement = await _replace(match)
        processed = processed.replace(match.group(0), replacement, 1)

    return processed, call_records


def extract_plugin_calls(text: str) -> list[dict[str, Any]]:
    """
    Parse (without executing) all <plugin_call> tags from text.
    Returns list of {name, params_raw} dicts.
    """
    results = []
    for match in _PLUGIN_TAG_RE.finditer(text):
        results.append({
            "name": match.group("name"),
            "params_raw": match.group("params").strip(),
        })
    return results
