"""
services/email_service.py — Async SMTP email delivery for system alerts.

Issue #22: Email Notifications for Alerts

Configuration via environment variables:
    SMTP_HOST       — SMTP server hostname (default: localhost)
    SMTP_PORT       — SMTP port (default: 587)
    SMTP_USER       — SMTP username (empty = no auth)
    SMTP_PASSWORD   — SMTP password
    SMTP_FROM       — From address (default: noreply@agents-orchestrator.local)
    SMTP_USE_TLS    — Use STARTTLS (default: true)
    ALERT_EMAILS    — Comma-separated recipient list
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Sequence

from core.config import settings

logger = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _get_smtp_settings() -> dict:
    """Extract SMTP config from settings, with safe defaults."""
    return {
        "host": getattr(settings, "smtp_host", "localhost"),
        "port": int(getattr(settings, "smtp_port", 587)),
        "user": getattr(settings, "smtp_user", ""),
        "password": getattr(settings, "smtp_password", ""),
        "from_addr": getattr(settings, "smtp_from", "noreply@agents-orchestrator.local"),
        "use_tls": getattr(settings, "smtp_use_tls", True),
        "recipients": [
            r.strip()
            for r in getattr(settings, "alert_emails", "").split(",")
            if r.strip()
        ],
    }


def _build_message(
    subject: str,
    body_text: str,
    body_html: str | None,
    from_addr: str,
    to_addrs: Sequence[str],
) -> MIMEMultipart:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = ", ".join(to_addrs)
    msg.attach(MIMEText(body_text, "plain", "utf-8"))
    if body_html:
        msg.attach(MIMEText(body_html, "html", "utf-8"))
    return msg


def _send_sync(
    host: str,
    port: int,
    user: str,
    password: str,
    use_tls: bool,
    from_addr: str,
    to_addrs: list[str],
    msg: MIMEMultipart,
) -> None:
    """Blocking SMTP send (run via asyncio.to_thread)."""
    context = ssl.create_default_context()
    with smtplib.SMTP(host, port, timeout=10) as smtp:
        smtp.ehlo()
        if use_tls:
            smtp.starttls(context=context)
            smtp.ehlo()
        if user:
            smtp.login(user, password)
        smtp.sendmail(from_addr, to_addrs, msg.as_string())


# ── Public API ────────────────────────────────────────────────────────────────


async def send_alert(
    subject: str,
    body_text: str,
    body_html: str | None = None,
    recipients: list[str] | None = None,
) -> bool:
    """
    Send an alert email asynchronously.

    Args:
        subject:    Email subject line.
        body_text:  Plain-text body (required).
        body_html:  Optional HTML alternative body.
        recipients: Override recipient list (uses ``alert_emails`` setting by default).

    Returns:
        True on success, False on failure (errors are logged, not raised).
    """
    cfg = _get_smtp_settings()
    to_addrs = recipients or cfg["recipients"]

    if not to_addrs:
        logger.debug("Email alert suppressed: no recipients configured")
        return False

    if not cfg["host"] or cfg["host"] == "localhost" and not cfg["user"]:
        logger.debug("Email alert suppressed: SMTP not configured")
        return False

    msg = _build_message(subject, body_text, body_html, cfg["from_addr"], to_addrs)

    try:
        await asyncio.to_thread(
            _send_sync,
            cfg["host"],
            cfg["port"],
            cfg["user"],
            cfg["password"],
            cfg["use_tls"],
            cfg["from_addr"],
            to_addrs,
            msg,
        )
        logger.info("Alert email sent: subject='%s' recipients=%s", subject, to_addrs)
        return True
    except Exception as exc:
        logger.error("Failed to send alert email '%s': %s", subject, exc)
        return False


async def send_test_email(recipient: str) -> bool:
    """Send a test email to a single recipient (admin verification)."""
    return await send_alert(
        subject="[Agents Orchestrator] Test email",
        body_text=(
            "This is a test email from Agents Orchestrator.\n\n"
            "If you received this, your SMTP configuration is working correctly."
        ),
        recipients=[recipient],
    )


# ── Alert templates ───────────────────────────────────────────────────────────


async def alert_agent_down(agent_name: str, agent_id: str, reason: str) -> None:
    await send_alert(
        subject=f"[Agents Orchestrator] Agent DOWN: {agent_name}",
        body_text=(
            f"Agent '{agent_name}' (ID: {agent_id}) has gone down.\n\n"
            f"Reason: {reason}\n\n"
            "Please check the Agents Orchestrator dashboard for details."
        ),
    )


async def alert_pipeline_failed(pipeline_name: str, run_id: str, error: str) -> None:
    await send_alert(
        subject=f"[Agents Orchestrator] Pipeline FAILED: {pipeline_name}",
        body_text=(
            f"Pipeline '{pipeline_name}' (Run ID: {run_id}) has failed.\n\n"
            f"Error: {error}\n\n"
            "Please check the Agents Orchestrator dashboard for details."
        ),
    )


async def alert_resource_threshold(metric: str, value: float, threshold: float) -> None:
    await send_alert(
        subject=f"[Agents Orchestrator] Resource threshold exceeded: {metric}",
        body_text=(
            f"Resource metric '{metric}' has exceeded its threshold.\n\n"
            f"Current value: {value}\n"
            f"Threshold:     {threshold}\n\n"
            "Please check the Agents Orchestrator dashboard for details."
        ),
    )
