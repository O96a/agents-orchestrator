"""
channels/webhook_adapter.py — Incoming & outgoing webhook logic.
Task 8.8

Incoming:
  - HMAC-SHA256 signature verification using the webhook's per-record secret
    (falls back to settings.webhook_secret if no record secret set)

Outgoing:
  - Dispatch HTTP POST payloads to registered webhook URLs
  - Exponential back-off retry: 3 attempts at delays 1 s → 5 s → 30 s
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from typing import Any

import httpx

from core.config import settings

logger = logging.getLogger(__name__)

# ── Retry schedule ────────────────────────────────────────────────────────────

_RETRY_DELAYS = [1, 5, 30]  # seconds between successive attempts


# ── Incoming signature verification ──────────────────────────────────────────


def verify_hmac_signature(
    payload: bytes,
    signature_header: str,
    secret: str,
) -> bool:
    """
    Verify the HMAC-SHA256 signature sent in the X-Hub-Signature-256 header.

    Expected header format: ``sha256=<hex_digest>``

    Returns True when the signature is valid; False otherwise.
    Uses constant-time comparison to prevent timing attacks.
    """
    if not signature_header or not signature_header.startswith("sha256="):
        return False

    received_hex = signature_header[len("sha256="):]
    expected = hmac.new(
        secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected, received_hex)


def compute_hmac_signature(payload: bytes, secret: str) -> str:
    """Return ``sha256=<hex>`` signature for an outgoing webhook payload."""
    digest = hmac.new(
        secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


# ── Outgoing webhook dispatcher ───────────────────────────────────────────────


async def dispatch_webhook(
    url: str,
    event: str,
    payload: dict[str, Any],
    secret: str,
    *,
    timeout: float = 10.0,
    retry_delays: list[int] | None = None,
) -> bool:
    """
    POST *payload* to *url* with HMAC-SHA256 signature.

    Retries up to ``len(retry_delays)`` times (default: [1, 5, 30] seconds).

    Returns True if delivery succeeded, False after all retries exhausted.
    """
    delays = retry_delays if retry_delays is not None else _RETRY_DELAYS
    body = json.dumps({"event": event, "data": payload}).encode("utf-8")
    signature = compute_hmac_signature(body, secret)

    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": signature,
        "X-Agentic-Event": event,
        "User-Agent": "agents-orchestrator/1.0",
    }

    for attempt, delay in enumerate([0, *delays], start=1):
        if delay:
            await asyncio.sleep(delay)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, content=body, headers=headers)

            if resp.status_code < 300:
                logger.info(
                    "Webhook delivered to %s (attempt %d, status %d)",
                    url,
                    attempt,
                    resp.status_code,
                )
                return True

            logger.warning(
                "Webhook attempt %d to %s returned HTTP %d",
                attempt,
                url,
                resp.status_code,
            )

        except httpx.RequestError as exc:
            logger.warning(
                "Webhook attempt %d to %s failed: %s", attempt, url, exc
            )

    logger.error("Webhook delivery permanently failed for %s", url)
    return False


async def dispatch_to_all_webhooks(
    db_webhooks: list[Any],  # list[models.webhook.Webhook]
    event: str,
    payload: dict[str, Any],
) -> None:
    """
    Fan-out *payload* to every enabled webhook that subscribes to *event*.

    Fires all dispatches concurrently; individual failures are logged but do
    not abort the others.
    """
    tasks = []
    for wh in db_webhooks:
        if not wh.enabled:
            continue
        if event not in (wh.events or []):
            continue
        secret = wh.secret or settings.webhook_secret
        tasks.append(
            asyncio.create_task(
                dispatch_webhook(wh.url, event, payload, secret)
            )
        )

    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
