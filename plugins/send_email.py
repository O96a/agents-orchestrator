"""
plugins/send_email.py — Send email built-in plugin.
Phase 11, Task 11.5

Uses SMTP with env vars:
  PLUGIN_SMTP_HOST     (default: localhost)
  PLUGIN_SMTP_PORT     (default: 587)
  PLUGIN_SMTP_USER
  PLUGIN_SMTP_PASSWORD
  PLUGIN_SMTP_FROM     (default: noreply@agents-orchestrator.local)
  PLUGIN_SMTP_TLS      (default: true)
"""

from __future__ import annotations

import asyncio
import os
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from plugins.base import BasePlugin, PluginError


class SendEmailPlugin(BasePlugin):
    """Send a plain-text or HTML email via SMTP."""

    name = "send_email"
    description = "Send an email message via SMTP."
    version = "1.0.0"

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        to: str | list[str] = params.get("to", "")
        subject: str = params.get("subject", "(no subject)")
        body: str = params.get("body", "")
        html: bool = bool(params.get("html", False))

        if not to:
            raise PluginError("send_email: 'to' parameter is required")
        if not body:
            raise PluginError("send_email: 'body' parameter is required")

        recipients = [to] if isinstance(to, str) else to
        if not recipients:
            raise PluginError("send_email: 'to' must be a non-empty string or list")

        smtp_host = os.getenv("PLUGIN_SMTP_HOST", "localhost")
        smtp_port = int(os.getenv("PLUGIN_SMTP_PORT", "587"))
        smtp_user = os.getenv("PLUGIN_SMTP_USER", "")
        smtp_pass = os.getenv("PLUGIN_SMTP_PASSWORD", "")
        smtp_from = os.getenv("PLUGIN_SMTP_FROM", "noreply@agents-orchestrator.local")
        use_tls = os.getenv("PLUGIN_SMTP_TLS", "true").lower() == "true"

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = smtp_from
        msg["To"] = ", ".join(recipients)
        mime_type = "html" if html else "plain"
        msg.attach(MIMEText(body, mime_type, "utf-8"))

        try:
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: _send_sync(smtp_host, smtp_port, smtp_user, smtp_pass, use_tls, smtp_from, recipients, msg),
            )
        except Exception as exc:
            raise PluginError(f"send_email: SMTP error — {exc}") from exc

        return {"sent": True, "recipients": recipients}

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "required": ["to", "body"],
            "properties": {
                "to": {
                    "oneOf": [
                        {"type": "string", "format": "email"},
                        {"type": "array", "items": {"type": "string", "format": "email"}},
                    ],
                    "description": "Recipient address(es)",
                },
                "subject": {"type": "string", "default": "(no subject)"},
                "body": {"type": "string", "description": "Email body content"},
                "html": {"type": "boolean", "default": False, "description": "Use HTML body"},
            },
        }


def _send_sync(
    host: str,
    port: int,
    user: str,
    password: str,
    use_tls: bool,
    from_addr: str,
    recipients: list[str],
    msg: MIMEMultipart,
) -> None:
    context = ssl.create_default_context()
    if use_tls:
        with smtplib.SMTP(host, port) as server:
            server.ehlo()
            server.starttls(context=context)
            if user:
                server.login(user, password)
            server.sendmail(from_addr, recipients, msg.as_string())
    else:
        with smtplib.SMTP(host, port) as server:
            if user:
                server.login(user, password)
            server.sendmail(from_addr, recipients, msg.as_string())


plugin = SendEmailPlugin()
