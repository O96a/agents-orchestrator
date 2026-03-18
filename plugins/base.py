"""
plugins/base.py — BasePlugin abstract base class.
Phase 11, Task 11.1

Every plugin must subclass BasePlugin and implement:
  * execute(params: dict) -> dict  — run the plugin action
  * get_schema() -> dict           — JSON Schema for the params
"""

from __future__ import annotations

import abc
from typing import Any


class BasePlugin(abc.ABC):
    """Abstract base for all Agents-Orchestrator plugins."""

    # Subclasses MUST define these at class level
    name: str = ""
    description: str = ""
    version: str = "1.0.0"
    author: str = "agents-orchestrator"

    # ── Abstract interface ────────────────────────────────────────────────────

    @abc.abstractmethod
    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        """Execute the plugin with the given parameters.

        Returns a dict that will be injected back into the agent context.
        Raise PluginError on recoverable errors; let unexpected exceptions bubble.
        """

    @abc.abstractmethod
    def get_schema(self) -> dict[str, Any]:
        """Return a JSON Schema (draft-07 compatible) describing *params*."""

    # ── Lifecycle hooks (optional overrides) ──────────────────────────────────

    async def setup(self) -> None:
        """Called once when the plugin is loaded / hot-reloaded."""

    async def teardown(self) -> None:
        """Called when the plugin is unloaded or the server shuts down."""

    # ── Helpers ───────────────────────────────────────────────────────────────

    def meta(self) -> dict[str, Any]:
        """Return plugin metadata dict (used by the manager and API)."""
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "author": self.author,
            "schema": self.get_schema(),
        }


class PluginError(Exception):
    """Raised by plugins to signal expected, non-fatal execution errors."""
