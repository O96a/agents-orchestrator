"""
plugins/shell_exec.py — Shell execution built-in plugin.
Phase 11, Task 11.5 & 11.6

Security: only commands whose first word (binary name) appears in
PLUGIN_SHELL_ALLOWLIST (comma-separated env var) are permitted.
Default allowlist is empty — all commands blocked unless explicitly allowed.

Intentionally avoids shell=True to prevent injection attacks.
"""

from __future__ import annotations

import asyncio
import os
import shlex
from typing import Any

from plugins.base import BasePlugin, PluginError


def _load_allowlist() -> frozenset[str]:
    raw = os.getenv("PLUGIN_SHELL_ALLOWLIST", "")
    return frozenset(cmd.strip().lower() for cmd in raw.split(",") if cmd.strip())


class ShellExecPlugin(BasePlugin):
    """Execute an allowlisted shell command and capture its output."""

    name = "shell_exec"
    description = "Run an allowlisted command and return stdout/stderr."
    version = "1.0.0"

    _allowlist: frozenset[str] = frozenset()

    async def setup(self) -> None:
        self._allowlist = _load_allowlist()

    def _check_command(self, args: list[str]) -> None:
        if not args:
            raise PluginError("shell_exec: 'command' must be a non-empty string")
        binary = os.path.basename(args[0]).lower()
        if not self._allowlist:
            raise PluginError(
                "shell_exec: operation allowlist is empty — set PLUGIN_SHELL_ALLOWLIST"
            )
        if binary not in self._allowlist:
            raise PluginError(
                f"shell_exec: command '{binary}' is not in the operation allowlist"
            )

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        command: str = params.get("command", "")
        timeout: float = float(params.get("timeout", 30))
        cwd: str | None = params.get("cwd")
        env_extra: dict[str, str] = params.get("env", {})

        if not command:
            raise PluginError("shell_exec: 'command' parameter is required")

        try:
            args = shlex.split(command)
        except ValueError as exc:
            raise PluginError(f"shell_exec: command parse error — {exc}") from exc

        self._check_command(args)

        # Build a minimal, safe environment (inherit PATH only)
        proc_env = {"PATH": os.getenv("PATH", "/usr/bin:/bin")}
        proc_env.update({k: str(v) for k, v in env_extra.items()})

        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd or None,
                env=proc_env,
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.communicate()
                raise PluginError(
                    f"shell_exec: command timed out after {timeout}s"
                )
        except PluginError:
            raise
        except Exception as exc:
            raise PluginError(f"shell_exec: execution error — {exc}") from exc

        return {
            "returncode": proc.returncode,
            "stdout": stdout.decode("utf-8", errors="replace"),
            "stderr": stderr.decode("utf-8", errors="replace"),
        }

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "required": ["command"],
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Shell command string (no shell expansion — split by shlex)",
                },
                "timeout": {"type": "number", "default": 30, "description": "Max seconds to wait"},
                "cwd": {"type": "string", "description": "Working directory (optional)"},
                "env": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "Extra environment variables",
                },
            },
        }


plugin = ShellExecPlugin()
