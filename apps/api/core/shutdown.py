"""
core/shutdown.py — Global graceful-shutdown coordination.
Phase 12, Task 12.1

Sets up a SIGTERM/SIGINT handler that:
  1. Marks the app as shutting down (middleware returns 503 for new requests).
  2. Signals an asyncio.Event that the lifespan context waits on.
"""

from __future__ import annotations

import asyncio
import logging
import signal

logger = logging.getLogger(__name__)

# Set once the event loop has started (via install_shutdown_handler).
_shutdown_event: asyncio.Event | None = None


def get_shutdown_event() -> asyncio.Event:
    """Return the module-level shutdown event (created on first call)."""
    global _shutdown_event
    if _shutdown_event is None:
        _shutdown_event = asyncio.Event()
    return _shutdown_event


def is_shutting_down() -> bool:
    """Return True once SIGTERM / SIGINT has been received."""
    evt = _shutdown_event
    return evt is not None and evt.is_set()


def install_shutdown_handler() -> None:
    """
    Register SIGTERM and SIGINT handlers on the running event loop.

    Must be called from inside an async context (the lifespan coroutine)
    so that ``asyncio.get_event_loop()`` returns the running loop.
    """
    evt = get_shutdown_event()
    loop = asyncio.get_event_loop()

    def _handle(signame: str) -> None:
        logger.warning("Signal %s received — initiating graceful shutdown", signame)
        evt.set()

    try:
        loop.add_signal_handler(signal.SIGTERM, _handle, "SIGTERM")
        loop.add_signal_handler(signal.SIGINT, _handle, "SIGINT")
        logger.info("Graceful shutdown handlers installed (SIGTERM, SIGINT)")
    except (NotImplementedError, RuntimeError):
        # Windows or unusual runtimes that don't support add_signal_handler
        signal.signal(signal.SIGTERM, lambda *_: _handle("SIGTERM"))
        signal.signal(signal.SIGINT, lambda *_: _handle("SIGINT"))
        logger.info("Graceful shutdown handlers installed (fallback signal.signal)")
