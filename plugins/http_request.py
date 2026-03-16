"""
plugins/http_request.py — HTTP request built-in plugin.
Phase 11, Task 11.5

Security: only URLs whose host matches an entry in the configured URL_ALLOWLIST
are allowed (Task 11.6).  Set the env var PLUGIN_HTTP_ALLOWLIST as a
comma-separated list of allowed hostnames (e.g. "api.example.com,api2.io").
An empty / unset list blocks all requests (fail-safe default).
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

import httpx

from plugins.base import BasePlugin, PluginError

# ── Security allowlist ────────────────────────────────────────────────────────

def _load_allowlist() -> list[str]:
    raw = os.getenv("PLUGIN_HTTP_ALLOWLIST", "")
    return [h.strip().lower() for h in raw.split(",") if h.strip()]


class HttpRequestPlugin(BasePlugin):
    """Execute an outbound HTTP request and return the response body."""

    name = "http_request"
    description = "Make an HTTP GET/POST/PUT/DELETE request to an external URL."
    version = "1.0.0"

    # Populated from env at setup() time so tests can patch it easily.
    _allowlist: list[str] = []

    async def setup(self) -> None:
        self._allowlist = _load_allowlist()

    def _check_url(self, url: str) -> None:
        """Raise PluginError if the URL host is not in the allowlist."""
        if not self._allowlist:
            raise PluginError(
                "http_request: URL allowlist is empty — set PLUGIN_HTTP_ALLOWLIST"
            )
        host = urlparse(url).hostname or ""
        if host.lower() not in self._allowlist:
            raise PluginError(
                f"http_request: host '{host}' is not in the URL allowlist"
            )

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        url: str = params.get("url", "")
        method: str = params.get("method", "GET").upper()
        headers: dict = params.get("headers", {})
        body: Any = params.get("body", None)
        timeout: float = float(params.get("timeout", 10))

        if not url:
            raise PluginError("http_request: 'url' parameter is required")
        self._check_url(url)
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}:
            raise PluginError(f"http_request: unsupported method '{method}'")

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.request(
                    method,
                    url,
                    headers=headers,
                    json=body if isinstance(body, (dict, list)) else None,
                    content=body if isinstance(body, str) else None,
                )
            try:
                json_body = response.json()
            except Exception:
                json_body = None

            return {
                "status_code": response.status_code,
                "headers": dict(response.headers),
                "body": json_body if json_body is not None else response.text,
            }
        except httpx.RequestError as exc:
            raise PluginError(f"http_request: network error — {exc}") from exc

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "required": ["url"],
            "properties": {
                "url": {"type": "string", "format": "uri", "description": "Target URL"},
                "method": {
                    "type": "string",
                    "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
                    "default": "GET",
                },
                "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                "body": {"description": "Request body (string or JSON object)"},
                "timeout": {"type": "number", "default": 10},
            },
        }


plugin = HttpRequestPlugin()
