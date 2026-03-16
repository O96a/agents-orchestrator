"""
plugins/file_ops.py — File operations built-in plugin.
Phase 11, Task 11.5

Allowed operations: read, write, append, delete, list, exists.
All paths are restricted to PLUGIN_FILE_OPS_BASE_DIR (default: /tmp/agentic_lab).
Path traversal is blocked.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from plugins.base import BasePlugin, PluginError

_DEFAULT_BASE = "/tmp/agentic_lab"


def _get_base() -> Path:
    base = Path(os.getenv("PLUGIN_FILE_OPS_BASE_DIR", _DEFAULT_BASE)).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _safe_path(base: Path, rel: str) -> Path:
    """Resolve rel relative to base; raise PluginError on traversal."""
    resolved = (base / rel).resolve()
    try:
        resolved.relative_to(base)
    except ValueError:
        raise PluginError(
            f"file_ops: path '{rel}' escapes the allowed base directory"
        )
    return resolved


_OPERATIONS = {"read", "write", "append", "delete", "list", "exists"}


class FileOpsPlugin(BasePlugin):
    """Read, write, list, and delete files within a sandboxed directory."""

    name = "file_ops"
    description = (
        "Perform file operations (read/write/append/delete/list/exists) "
        "within the sandboxed data directory."
    )
    version = "1.0.0"

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        op: str = params.get("operation", "")
        path_str: str = params.get("path", "")

        if op not in _OPERATIONS:
            raise PluginError(
                f"file_ops: unknown operation '{op}'. Allowed: {sorted(_OPERATIONS)}"
            )

        base = _get_base()

        if op == "list":
            # path is a directory (relative to base); default to base itself
            dir_rel = path_str or "."
            dir_path = _safe_path(base, dir_rel)
            if not dir_path.is_dir():
                raise PluginError(f"file_ops: '{dir_rel}' is not a directory")
            entries = [
                {"name": e.name, "is_dir": e.is_dir(), "size": e.stat().st_size if e.is_file() else 0}
                for e in sorted(dir_path.iterdir())
            ]
            return {"entries": entries}

        if not path_str:
            raise PluginError("file_ops: 'path' parameter is required")

        target = _safe_path(base, path_str)

        if op == "exists":
            return {"exists": target.exists()}

        if op == "read":
            if not target.exists():
                raise PluginError(f"file_ops: file '{path_str}' does not exist")
            if not target.is_file():
                raise PluginError(f"file_ops: '{path_str}' is not a file")
            content = target.read_text(encoding="utf-8")
            return {"content": content}

        if op == "write":
            content: str = params.get("content", "")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return {"written": True, "path": str(target.relative_to(base))}

        if op == "append":
            content = params.get("content", "")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as fh:
                fh.write(content)
            return {"appended": True, "path": str(target.relative_to(base))}

        if op == "delete":
            if not target.exists():
                return {"deleted": False, "reason": "file not found"}
            target.unlink()
            return {"deleted": True}

        raise PluginError(f"file_ops: unhandled operation '{op}'")

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "required": ["operation"],
            "properties": {
                "operation": {
                    "type": "string",
                    "enum": sorted(_OPERATIONS),
                    "description": "File operation to perform",
                },
                "path": {
                    "type": "string",
                    "description": "Relative path within the sandbox (required for all except list)",
                },
                "content": {
                    "type": "string",
                    "description": "Content to write/append (write and append operations)",
                },
            },
        }


plugin = FileOpsPlugin()
