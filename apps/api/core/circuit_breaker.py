"""
core/circuit_breaker.py — Generic async circuit breaker for external services.

Issue #27: Circuit Breaker Pattern for External Services

States:
  CLOSED    — normal operation; calls pass through
  OPEN      — circuit tripped; calls are rejected immediately
  HALF_OPEN — limited calls allowed to detect service recovery

Usage::

    from core.circuit_breaker import get_circuit_breaker

    _cb = get_circuit_breaker("ollama", failure_threshold=5, timeout=60)

    async def call_ollama():
        return await _cb.call(lambda: _do_ollama_request())
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Literal, TypeVar

from prometheus_client import Counter, Gauge

logger = logging.getLogger(__name__)

T = TypeVar("T")

# ── Prometheus metrics ────────────────────────────────────────────────────────

_cb_state_gauge = Gauge(
    "agentic_lab_circuit_breaker_state",
    "Circuit breaker state (0=closed, 1=half_open, 2=open)",
    ["name"],
)
_cb_trips_total = Counter(
    "agentic_lab_circuit_breaker_trips_total",
    "Total number of times a circuit breaker tripped to OPEN",
    ["name"],
)
_cb_rejected_total = Counter(
    "agentic_lab_circuit_breaker_rejected_total",
    "Total calls rejected because the circuit was OPEN",
    ["name"],
)

_STATE_VALUE: dict[str, int] = {"closed": 0, "half_open": 1, "open": 2}


# ── Exception ─────────────────────────────────────────────────────────────────


class CircuitBreakerOpenError(Exception):
    """Raised when a call is rejected because the circuit is OPEN."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Circuit '{name}' is OPEN — call rejected")
        self.name = name


# ── Circuit Breaker ───────────────────────────────────────────────────────────


class CircuitBreaker:
    """
    Async-safe circuit breaker with configurable thresholds.

    Args:
        name:                Human-readable name (logs + metrics label).
        failure_threshold:   Consecutive failures before tripping to OPEN.
        success_threshold:   Consecutive successes in HALF_OPEN to close.
        timeout:             Seconds in OPEN before transitioning to HALF_OPEN.
        half_open_max_calls: Maximum concurrent calls allowed in HALF_OPEN.
    """

    def __init__(
        self,
        name: str,
        *,
        failure_threshold: int = 5,
        success_threshold: int = 3,
        timeout: int = 60,
        half_open_max_calls: int = 3,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.success_threshold = success_threshold
        self.timeout = timeout
        self.half_open_max_calls = half_open_max_calls

        self._state: Literal["closed", "open", "half_open"] = "closed"
        self._failure_count = 0
        self._success_count = 0
        self._last_failure_time: float | None = None
        self._half_open_calls = 0
        self._lock = asyncio.Lock()

        _cb_state_gauge.labels(name).set(0)

    # ── Public properties ─────────────────────────────────────────────────────

    @property
    def state(self) -> str:
        return self._state

    def status(self) -> dict[str, Any]:
        """Return a serialisable status dict suitable for health/admin APIs."""
        return {
            "name": self.name,
            "state": self._state,
            "failure_count": self._failure_count,
            "success_count": self._success_count,
            "last_failure_ago_s": (
                round(time.monotonic() - self._last_failure_time, 1)
                if self._last_failure_time is not None
                else None
            ),
            "failure_threshold": self.failure_threshold,
            "timeout_s": self.timeout,
        }

    # ── State transitions ─────────────────────────────────────────────────────

    def _set_state(self, state: Literal["closed", "open", "half_open"]) -> None:
        self._state = state
        _cb_state_gauge.labels(self.name).set(_STATE_VALUE[state])
        logger.info("CircuitBreaker '%s' → %s", self.name, state.upper())

    def _should_attempt_reset(self) -> bool:
        return (
            self._last_failure_time is not None
            and time.monotonic() - self._last_failure_time >= self.timeout
        )

    # ── Core entry point ──────────────────────────────────────────────────────

    async def call(self, fn: Callable[[], Awaitable[T]]) -> T:
        """
        Execute *fn* through the circuit breaker.

        Raises:
            CircuitBreakerOpenError: circuit is OPEN and timeout has not elapsed.
            Any exception propagated from *fn*: recorded as a failure.
        """
        async with self._lock:
            if self._state == "open":
                if self._should_attempt_reset():
                    self._set_state("half_open")
                    self._half_open_calls = 0
                    self._success_count = 0
                else:
                    _cb_rejected_total.labels(self.name).inc()
                    raise CircuitBreakerOpenError(self.name)

            if self._state == "half_open":
                if self._half_open_calls >= self.half_open_max_calls:
                    _cb_rejected_total.labels(self.name).inc()
                    raise CircuitBreakerOpenError(self.name)
                self._half_open_calls += 1

        try:
            result = await fn()
        except Exception:
            async with self._lock:
                await self._handle_failure()
            raise
        else:
            async with self._lock:
                self._handle_success()
            return result

    def _handle_success(self) -> None:
        if self._state == "half_open":
            self._success_count += 1
            if self._success_count >= self.success_threshold:
                self._failure_count = 0
                self._set_state("closed")
        elif self._state == "closed":
            self._failure_count = 0

    async def _handle_failure(self) -> None:
        self._last_failure_time = time.monotonic()
        if self._state == "half_open":
            self._set_state("open")
            _cb_trips_total.labels(self.name).inc()
        elif self._state == "closed":
            self._failure_count += 1
            if self._failure_count >= self.failure_threshold:
                self._set_state("open")
                _cb_trips_total.labels(self.name).inc()

    # ── Manual controls ───────────────────────────────────────────────────────

    async def reset(self) -> None:
        """Force the circuit back to CLOSED (admin override)."""
        async with self._lock:
            self._failure_count = 0
            self._success_count = 0
            self._last_failure_time = None
            self._set_state("closed")


# ── Singleton registry ────────────────────────────────────────────────────────

_registry: dict[str, CircuitBreaker] = {}


def get_circuit_breaker(
    name: str,
    *,
    failure_threshold: int = 5,
    success_threshold: int = 3,
    timeout: int = 60,
    half_open_max_calls: int = 3,
) -> CircuitBreaker:
    """Get-or-create a named circuit breaker singleton."""
    if name not in _registry:
        _registry[name] = CircuitBreaker(
            name,
            failure_threshold=failure_threshold,
            success_threshold=success_threshold,
            timeout=timeout,
            half_open_max_calls=half_open_max_calls,
        )
    return _registry[name]


def all_circuit_breakers() -> dict[str, CircuitBreaker]:
    """Return all registered circuit breakers (for health/admin APIs)."""
    return dict(_registry)
