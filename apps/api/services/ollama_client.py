"""
services/ollama_client.py — Async httpx client for Ollama API.

Supports: chat completions, streaming, model list, and automatic
primary → fallback model retry on failure.

Phase 4, Task 4.1
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from core.circuit_breaker import get_circuit_breaker
from core.config import settings

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None

# Circuit breaker — trips after 5 consecutive Ollama failures, resets after 60 s
_ollama_cb = get_circuit_breaker(
    "ollama",
    failure_threshold=5,
    success_threshold=3,
    timeout=60,
)


def _get_client() -> httpx.AsyncClient:
    """Return a singleton httpx.AsyncClient for the Ollama host."""
    global _client
    if _client is None:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if settings.ollama_api_key:
            headers["Authorization"] = f"Bearer {settings.ollama_api_key}"
        _client = httpx.AsyncClient(
            base_url=settings.ollama_host,
            headers=headers,
            timeout=settings.ollama_timeout,
        )
    return _client


async def close_client() -> None:
    """Close the singleton client. Call on application shutdown."""
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


# ── Chat completions ───────────────────────────────────────────────────────────


async def chat(
    messages: list[dict[str, str]],
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
) -> str:
    """
    Send a synchronous (non-streaming) chat completion to Ollama.

    Returns the assistant response text.
    Raises httpx.HTTPStatusError or httpx.ConnectError on failure.
    """
    model = model or settings.ollama_orchestrator_model
    client = _get_client()

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }

    response = await client.post("/api/chat", json=payload)
    response.raise_for_status()
    data = response.json()
    return str(data["message"]["content"])


async def chat_cb(
    messages: list[dict[str, str]],
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
) -> str:
    """
    Circuit-breaker-protected ``chat``.

    Raises CircuitBreakerOpenError when Ollama is unavailable and the
    failure threshold has been exceeded, allowing callers to fail fast.
    """
    m = model or settings.ollama_orchestrator_model
    return await _ollama_cb.call(
        lambda: chat(messages, model=m, temperature=temperature, max_tokens=max_tokens)
    )


async def stream_chat(
    messages: list[dict[str, str]],
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
) -> AsyncGenerator[str, None]:
    """
    Stream a chat completion from Ollama, yielding content tokens as they arrive.
    Each yielded value is a string token fragment.
    """
    model = model or settings.ollama_orchestrator_model
    client = _get_client()

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": True,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }

    async with client.stream("POST", "/api/chat", json=payload) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line:
                continue
            try:
                chunk = json.loads(line)
                token = chunk.get("message", {}).get("content", "")
                if token:
                    yield token
                if chunk.get("done"):
                    break
            except json.JSONDecodeError:
                continue


async def list_models() -> list[str]:
    """Return available model names. Returns empty list on failure."""
    try:
        client = _get_client()
        response = await client.get("/api/tags")
        response.raise_for_status()
        data = response.json()
        return [m["name"] for m in data.get("models", [])]
    except Exception as exc:
        logger.warning("Failed to list Ollama models: %s", exc)
        return []


# ── Fallback wrappers (Task 4.7) ──────────────────────────────────────────────


async def chat_with_fallback(
    messages: list[dict[str, str]],
    temperature: float = 0.7,
    max_tokens: int = 2048,
    model_override: str | None = None,
) -> tuple[str, str, bool]:
    """
    Try the primary orchestrator model; on any error retry with the fallback model.

    Returns:
        (response_text, model_name_used, used_fallback)
    """
    primary = model_override or settings.ollama_orchestrator_model
    fallback = settings.ollama_fallback_model

    try:
        text = await chat(
            messages, model=primary, temperature=temperature, max_tokens=max_tokens
        )
        return text, primary, False
    except Exception as exc:
        logger.warning(
            "Primary model '%s' failed (%s); retrying with fallback '%s'",
            primary,
            exc,
            fallback,
        )

    text = await chat(
        messages, model=fallback, temperature=temperature, max_tokens=max_tokens
    )
    logger.info("Fallback model '%s' succeeded", fallback)
    return text, fallback, True


async def stream_chat_with_fallback(
    messages: list[dict[str, str]],
    temperature: float = 0.7,
    max_tokens: int = 2048,
    model_override: str | None = None,
) -> AsyncGenerator[str, None]:
    """
    Stream chat with automatic primary → fallback failover.

    Yields content tokens. On primary failure, switches silently to fallback
    and continues yielding from there.
    """
    primary = model_override or settings.ollama_orchestrator_model
    fallback = settings.ollama_fallback_model

    # Try primary first
    try:
        async for token in stream_chat(
            messages, model=primary, temperature=temperature, max_tokens=max_tokens
        ):
            yield token
        return
    except Exception as exc:
        logger.warning(
            "Primary model '%s' failed during streaming (%s); switching to '%s'",
            primary,
            exc,
            fallback,
        )

    async for token in stream_chat(
        messages, model=fallback, temperature=temperature, max_tokens=max_tokens
    ):
        yield token
