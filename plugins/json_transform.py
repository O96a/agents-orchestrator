"""
plugins/json_transform.py — JSON transformation built-in plugin.
Phase 11, Task 11.5

Supports:
  * jq-style field extraction via dot-path notation
  * Filtering list items by field equality
  * Sorting a list by a field
  * Merging two JSON objects
"""

from __future__ import annotations

import json
from typing import Any

from plugins.base import BasePlugin, PluginError


def _get_path(obj: Any, path: str) -> Any:
    """Traverse dot-notation path on nested dict/list (e.g. 'a.b.0.c')."""
    for key in path.split("."):
        if isinstance(obj, dict):
            obj = obj.get(key)
        elif isinstance(obj, list):
            try:
                obj = obj[int(key)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return obj


class JsonTransformPlugin(BasePlugin):
    """Apply a JSON transformation operation."""

    name = "json_transform"
    description = "Extract fields, filter arrays, sort, or merge JSON data."
    version = "1.0.0"

    _OPERATIONS = {"extract", "filter", "sort", "merge", "stringify", "parse"}

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        op: str = params.get("operation", "")
        data: Any = params.get("data")

        if op not in self._OPERATIONS:
            raise PluginError(
                f"json_transform: unknown operation '{op}'. "
                f"Allowed: {sorted(self._OPERATIONS)}"
            )

        if op == "extract":
            path: str = params.get("path", "")
            if not path:
                raise PluginError("json_transform: 'path' required for extract")
            result = _get_path(data, path)
            return {"result": result}

        if op == "filter":
            if not isinstance(data, list):
                raise PluginError("json_transform: 'data' must be a list for filter")
            field: str = params.get("field", "")
            value: Any = params.get("value")
            if not field:
                raise PluginError("json_transform: 'field' required for filter")
            filtered = [item for item in data if _get_path(item, field) == value]
            return {"result": filtered}

        if op == "sort":
            if not isinstance(data, list):
                raise PluginError("json_transform: 'data' must be a list for sort")
            field = params.get("field", "")
            reverse: bool = bool(params.get("reverse", False))
            try:
                sorted_data = sorted(
                    data,
                    key=lambda x: (_get_path(x, field) is None, _get_path(x, field)),
                    reverse=reverse,
                )
            except TypeError as exc:
                raise PluginError(f"json_transform: sort error — {exc}") from exc
            return {"result": sorted_data}

        if op == "merge":
            extra: Any = params.get("extra", {})
            if not isinstance(data, dict) or not isinstance(extra, dict):
                raise PluginError("json_transform: 'data' and 'extra' must be objects for merge")
            merged = {**data, **extra}
            return {"result": merged}

        if op == "stringify":
            return {"result": json.dumps(data)}

        if op == "parse":
            if not isinstance(data, str):
                raise PluginError("json_transform: 'data' must be a string for parse")
            try:
                return {"result": json.loads(data)}
            except json.JSONDecodeError as exc:
                raise PluginError(f"json_transform: parse error — {exc}") from exc

        # Should never reach here
        raise PluginError(f"json_transform: unhandled operation '{op}'")

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "required": ["operation", "data"],
            "properties": {
                "operation": {
                    "type": "string",
                    "enum": sorted(self._OPERATIONS),
                    "description": "Transformation to apply",
                },
                "data": {"description": "Input data (object, array, or string)"},
                "path": {"type": "string", "description": "Dot-notation path (extract)"},
                "field": {"type": "string", "description": "Field name (filter/sort)"},
                "value": {"description": "Value to match against (filter)"},
                "reverse": {"type": "boolean", "default": False, "description": "Descending sort"},
                "extra": {"type": "object", "description": "Object to merge into data (merge)"},
            },
        }


plugin = JsonTransformPlugin()
