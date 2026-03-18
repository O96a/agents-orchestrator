"""
workers/security_auditor.py — Container security audit for Phase 12, Task 12.3.

Verifies that every running agent container enforces the required hardening:
  * Non-root user (UID ≠ 0)
  * read-only root filesystem
  * no-new-privileges security option
  * All Linux capabilities dropped (CAP_DROP ALL)

The audit runs once at startup and then every 5 minutes.
Any violation is logged at ERROR level and can trigger an alert.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from core.docker_client import get_docker

logger = logging.getLogger(__name__)

_AUDIT_INTERVAL_S: int = 300  # 5 minutes
_task: asyncio.Task | None = None


@dataclass
class AuditResult:
    container_id: str
    container_name: str
    agent_id: str
    violations: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return len(self.violations) == 0


def _audit_container(container) -> AuditResult:
    """
    Inspect a single container and return an AuditResult.
    Uses the Docker SDK's container.attrs dict (no extra API calls).
    """
    attrs = container.attrs or {}
    name = (container.name or container.short_id).lstrip("/")
    agent_id = (attrs.get("Config", {}).get("Labels") or {}).get(
        "agents-orchestrator.agent-id", "unknown"
    )

    result = AuditResult(
        container_id=container.short_id,
        container_name=name,
        agent_id=agent_id,
    )

    host_config: dict = attrs.get("HostConfig") or {}
    config: dict = attrs.get("Config") or {}

    # ── 1. Non-root user ──────────────────────────────────────────────────────
    user = str(config.get("User") or "").strip()
    if not user or user in ("0", "root", ""):
        result.violations.append(
            f"Container is running as root (User='{user}'). "
            "Set a non-root UID in the template spec.security.runAsUser."
        )

    # ── 2. Read-only root filesystem ──────────────────────────────────────────
    if not host_config.get("ReadonlyRootfs", False):
        result.violations.append(
            "readOnlyRootfs=false. Enable spec.security.readOnlyRootfs: true."
        )

    # ── 3. no-new-privileges ──────────────────────────────────────────────────
    security_opt: list[str] = host_config.get("SecurityOpt") or []
    has_no_new_priv = any("no-new-privileges" in opt for opt in security_opt)
    if not has_no_new_priv:
        result.violations.append(
            "no-new-privileges not set. Add 'no-new-privileges' to SecurityOpt."
        )

    # ── 4. Capabilities dropped (ALL) ────────────────────────────────────────
    cap_drop: list[str] = host_config.get("CapDrop") or []
    cap_add: list[str] = host_config.get("CapAdd") or []
    if "ALL" not in [c.upper() for c in cap_drop]:
        result.violations.append(
            f"CapDrop does not include 'ALL' (current: {cap_drop}). "
            "Set spec.security.dropCapabilities: [ALL]."
        )
    if cap_add:
        result.violations.append(
            f"CapAdd is non-empty ({cap_add}). "
            "Remove any added capabilities for least-privilege."
        )

    return result


def run_security_audit() -> list[AuditResult]:
    """
    Synchronous (safe to call from a thread): audit all running agent containers.
    Returns a list of AuditResult objects.
    """
    client = get_docker()
    try:
        containers = client.containers.list(
            filters={"label": "agents-orchestrator.agent-id"}
        )
    except Exception as exc:
        logger.error("Security audit: failed to list containers: %s", exc)
        return []

    results: list[AuditResult] = []
    for container in containers:
        try:
            result = _audit_container(container)
            results.append(result)
            if result.passed:
                logger.debug(
                    "Security audit PASSED: container=%s agent=%s",
                    result.container_name, result.agent_id,
                )
            else:
                for violation in result.violations:
                    logger.error(
                        "Security audit VIOLATION: container=%s agent=%s — %s",
                        result.container_name, result.agent_id, violation,
                    )
        except Exception as exc:
            logger.warning(
                "Security audit error on container %s: %s",
                container.short_id, exc,
            )

    passed = sum(1 for r in results if r.passed)
    failed = len(results) - passed
    logger.info(
        "Security audit complete: %d/%d containers passed (%d violation(s))",
        passed, len(results), failed,
    )
    return results


async def _audit_loop() -> None:
    """Background loop: audit on startup then every _AUDIT_INTERVAL_S seconds."""
    loop = asyncio.get_event_loop()
    while True:
        try:
            await loop.run_in_executor(None, run_security_audit)
        except Exception as exc:
            logger.error("Security audit loop error: %s", exc)
        await asyncio.sleep(_AUDIT_INTERVAL_S)


def start_auditor() -> None:
    """Start the background security auditor (called from main.py lifespan)."""
    global _task
    _task = asyncio.create_task(_audit_loop(), name="security-auditor")
    logger.info(
        "Container security auditor started (interval=%d s)", _AUDIT_INTERVAL_S
    )


async def stop_auditor() -> None:
    """Cancel the auditor task (called from main.py lifespan shutdown)."""
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
    logger.info("Container security auditor stopped")
