"""
routers/admin.py — Admin-only endpoints for system management.

Issue #44: Database Migration Management
Issue #27: Circuit breaker status / manual reset
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from core.circuit_breaker import all_circuit_breakers
from core.dependencies import require_admin
from models.user import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])

# Resolve the API package root (contains alembic.ini)
_API_ROOT = Path(__file__).parents[1]


# ── Schemas ───────────────────────────────────────────────────────────────────


class MigrationStatus(BaseModel):
    current_revision: str | None
    head_revision: str | None
    pending_migrations: list[str]
    is_up_to_date: bool


class MigrationResult(BaseModel):
    success: bool
    output: str
    error: str | None = None


# ── Helpers ───────────────────────────────────────────────────────────────────


def _run_alembic(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    """
    Run an alembic CLI command in the API root directory.

    Returns (returncode, stdout, stderr).
    Uses the same Python executable as the running process so the correct
    virtual-env is guaranteed.
    """
    cmd = [sys.executable, "-m", "alembic"] + args
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=str(_API_ROOT),
        timeout=timeout,
    )
    return result.returncode, result.stdout, result.stderr


# ── Migration endpoints ───────────────────────────────────────────────────────


@router.get("/migrations", response_model=MigrationStatus)
async def get_migration_status(
    _: Annotated[User, Depends(require_admin)],
) -> MigrationStatus:
    """Return current Alembic migration revision and pending migrations."""
    try:
        rc_curr, out_curr, err_curr = await asyncio.to_thread(
            _run_alembic, ["current"]
        )
        rc_hist, out_hist, err_hist = await asyncio.to_thread(
            _run_alembic, ["history", "--indicate-current"]
        )
        rc_heads, out_heads, _ = await asyncio.to_thread(
            _run_alembic, ["heads"]
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Alembic command timed out",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to query migration status: {exc}",
        )

    # Parse current revision from "current" output
    current_rev: str | None = None
    for line in out_curr.splitlines():
        line = line.strip()
        if line and not line.startswith("INFO"):
            # Format: "abcdef12 (head)" or "abcdef12"
            parts = line.split()
            if parts:
                current_rev = parts[0]
                break

    # Parse head revision
    head_rev: str | None = None
    for line in out_heads.splitlines():
        line = line.strip()
        if line and not line.startswith("INFO"):
            parts = line.split()
            if parts:
                head_rev = parts[0]
                break

    # Pending = history lines after current (lines without "(current)")
    pending: list[str] = []
    if current_rev and current_rev != head_rev:
        past_current = False
        for line in out_hist.splitlines():
            if "(current)" in line:
                past_current = True
                continue
            if past_current and line.strip() and not line.startswith("INFO"):
                pending.append(line.strip())

    return MigrationStatus(
        current_revision=current_rev,
        head_revision=head_rev,
        pending_migrations=pending,
        is_up_to_date=(current_rev == head_rev and current_rev is not None),
    )


@router.post("/migrations/upgrade", response_model=MigrationResult)
async def run_migrations(
    _: Annotated[User, Depends(require_admin)],
    revision: str = "head",
) -> MigrationResult:
    """
    Run ``alembic upgrade <revision>`` (default: head).

    Only *alphanumeric*, *+*, *-*, and *:* characters are accepted in
    *revision* to prevent command injection.
    """
    # Sanitise revision to prevent command injection
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+-:")
    if not all(c in allowed for c in revision):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid revision format",
        )

    logger.info("Admin triggered alembic upgrade to '%s'", revision)
    try:
        rc, stdout, stderr = await asyncio.to_thread(
            _run_alembic, ["upgrade", revision], 120
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Migration timed out",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )

    if rc != 0:
        logger.error("alembic upgrade failed: %s", stderr)
        return MigrationResult(success=False, output=stdout, error=stderr)

    logger.info("alembic upgrade to '%s' completed", revision)
    return MigrationResult(success=True, output=stdout)


# ── Circuit breaker endpoints ─────────────────────────────────────────────────


@router.get("/circuit-breakers")
async def list_circuit_breakers(
    _: Annotated[User, Depends(require_admin)],
) -> list[dict[str, Any]]:
    """Return status of all registered circuit breakers."""
    return [cb.status() for cb in all_circuit_breakers().values()]


@router.post("/circuit-breakers/{name}/reset", status_code=status.HTTP_200_OK)
async def reset_circuit_breaker(
    name: str,
    _: Annotated[User, Depends(require_admin)],
) -> dict[str, str]:
    """Manually reset a circuit breaker back to CLOSED state."""
    breakers = all_circuit_breakers()
    if name not in breakers:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit breaker '{name}' not found",
        )
    await breakers[name].reset()
    logger.info("Admin manually reset circuit breaker '%s'", name)
    return {"message": f"Circuit breaker '{name}' reset to CLOSED"}


# ── Email test endpoint (Issue #22) ──────────────────────────────────────────


@router.post("/email/test", status_code=status.HTTP_200_OK)
async def send_test_email(
    recipient: str,
    _: Annotated[User, Depends(require_admin)],
) -> dict[str, Any]:
    """Send a test email to verify SMTP configuration."""
    from services.email_service import send_test_email as _send  # lazy import

    success = await _send(recipient)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to send test email. Check SMTP configuration.",
        )
    return {"message": f"Test email sent to {recipient}"}
