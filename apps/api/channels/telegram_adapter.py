"""
channels/telegram_adapter.py — Telegram Bot adapter using python-telegram-bot.
Tasks 8.2 & 8.3

Registers command handlers (/start, /agents, /run, /create),
enforces role-based access, edits messages live to show task progress,
and uses the channel router to dispatch free-text messages.

Start the bot via: asyncio.create_task(TelegramAdapter().run())
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from core.config import settings

logger = logging.getLogger(__name__)

# ── Role constants ─────────────────────────────────────────────────────────────

ROLE_ADMIN = "admin"
ROLE_OPERATOR = "operator"
ROLE_USER = "user"

_OPERATOR_ROLES = {ROLE_ADMIN, ROLE_OPERATOR}
_ADMIN_ROLES = {ROLE_ADMIN}


class TelegramAdapter:
    """
    Wraps python-telegram-bot Application to handle Telegram interactions.

    Requires: TELEGRAM_BOT_TOKEN env var.

    Bot commands:
        /start  — welcome + role check
        /agents — list running agents (operator+)
        /run    — spawn pipeline (operator+)
        /create — create agent from template (admin only)
    """

    def __init__(self) -> None:
        self._app: Any = None  # telegram.ext.Application

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def _build_app(self) -> Any:
        """Lazy-import python-telegram-bot and build the Application."""
        from telegram.ext import (
            Application,
            CommandHandler,
            MessageHandler,
            filters,
        )

        app = (
            Application.builder()
            .token(settings.telegram_bot_token)
            .build()
        )

        app.add_handler(CommandHandler("start", self._cmd_start))
        app.add_handler(CommandHandler("agents", self._cmd_agents))
        app.add_handler(CommandHandler("run", self._cmd_run))
        app.add_handler(CommandHandler("create", self._cmd_create))
        # catch-all text handler — route via ChannelRouter
        app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message)
        )
        app.add_error_handler(self._error_handler)

        return app

    async def start(self) -> None:
        """Initialise and start the bot in polling mode (background task)."""
        if not settings.telegram_enabled or not settings.telegram_bot_token:
            logger.info("Telegram bot disabled — skipping start.")
            return

        self._app = self._build_app()
        await self._app.initialize()
        await self._app.start()
        await self._app.updater.start_polling(drop_pending_updates=True)
        logger.info("Telegram bot started.")

    async def stop(self) -> None:
        """Graceful shutdown."""
        if self._app is None:
            return
        await self._app.updater.stop()
        await self._app.stop()
        await self._app.shutdown()
        logger.info("Telegram bot stopped.")

    # ── Helpers ───────────────────────────────────────────────────────────────

    async def _get_db_user(self, chat_id: str):
        """Resolve Telegram chat_id → DB User (or None)."""
        from core.database import AsyncSessionLocal
        from services.channel_router import _resolve_user

        async with AsyncSessionLocal() as db:
            return await _resolve_user(db, "telegram", chat_id)

    def _chat_id(self, update: Any) -> str:
        return str(update.effective_chat.id)

    async def _require_role(self, update: Any, allowed: set[str]) -> bool:
        """
        Send an error reply and return False if the user's role is not in `allowed`.
        Returns True when access is granted.
        """
        user = await self._get_db_user(self._chat_id(update))
        if user is None:
            await update.message.reply_text(
                "Your Telegram account is not linked to Agents Orchestrator.\n"
                "Ask an admin to link your chat ID."
            )
            return False
        if user.role not in allowed:
            await update.message.reply_text(
                f"Access denied. Required role: {', '.join(sorted(allowed))}."
            )
            return False
        return True

    # ── Command handlers ──────────────────────────────────────────────────────

    async def _cmd_start(self, update: Any, context: Any) -> None:
        """
        /start — welcome message.
        Links the user if their chat_id matches admin_chat_id in config.
        """
        chat_id = self._chat_id(update)
        user = await self._get_db_user(chat_id)

        if user:
            await update.message.reply_text(
                f"Welcome back, {user.display_name}!\n"
                f"Role: *{user.role}*\n\n"
                "Commands:\n"
                "/agents — list agents\n"
                "/run — run a pipeline\n"
                "/create — create an agent",
                parse_mode="Markdown",
            )
        else:
            await update.message.reply_text(
                "Welcome to *Agents Orchestrator*!\n\n"
                "Your Telegram account is not linked yet.\n"
                f"Share your chat ID with an admin: `{chat_id}`",
                parse_mode="Markdown",
            )

    async def _cmd_agents(self, update: Any, context: Any) -> None:
        """/agents — list running agents (operator+)."""
        if not await self._require_role(update, _OPERATOR_ROLES):
            return

        from core.database import AsyncSessionLocal
        from models.agent import Agent
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Agent).where(Agent.status == "running").limit(20)
            )
            agents = result.scalars().all()

        if not agents:
            await update.message.reply_text("No agents currently running.")
            return

        lines = ["*Running Agents*\n"]
        for a in agents:
            lines.append(f"• `{a.name}` — {a.template_name} ({a.mode})")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    async def _cmd_run(self, update: Any, context: Any) -> None:
        """/run <prompt> — dispatch a task to the orchestrator (operator+)."""
        if not await self._require_role(update, _OPERATOR_ROLES):
            return

        prompt = " ".join(context.args).strip()
        if not prompt:
            await update.message.reply_text(
                "Usage: `/run <your task prompt>`", parse_mode="Markdown"
            )
            return

        # Show a "thinking…" message that we edit live
        progress_msg = await update.message.reply_text("⏳ Processing…")

        try:
            from core.database import AsyncSessionLocal
            from services.channel_router import InboundMessage, get_channel_router

            msg = InboundMessage(
                channel="telegram",
                channel_user_id=self._chat_id(update),
                content=prompt,
                metadata={"command": "run"},
            )
            async with AsyncSessionLocal() as db:
                result = await get_channel_router().route(msg, db)

            reply_text = result.reply
            if result.pipeline_id:
                reply_text += f"\n\n_Pipeline ID: `{result.pipeline_id}`_"

            await progress_msg.edit_text(reply_text, parse_mode="Markdown")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error in /run: %s", exc)
            await progress_msg.edit_text("❌ An error occurred. Please try again.")

    async def _cmd_create(self, update: Any, context: Any) -> None:
        """/create <template> — spawn agent from template (admin only)."""
        if not await self._require_role(update, _ADMIN_ROLES):
            return

        template_name = " ".join(context.args).strip()
        if not template_name:
            await update.message.reply_text(
                "Usage: `/create <template_name>`", parse_mode="Markdown"
            )
            return

        progress_msg = await update.message.reply_text(
            f"⏳ Spawning agent from template `{template_name}`…",
            parse_mode="Markdown",
        )
        try:
            from core.database import AsyncSessionLocal
            from services.channel_router import InboundMessage, get_channel_router

            msg = InboundMessage(
                channel="telegram",
                channel_user_id=self._chat_id(update),
                content=f"spawn agent using template {template_name}",
                metadata={"command": "create", "template": template_name},
            )
            async with AsyncSessionLocal() as db:
                result = await get_channel_router().route(msg, db)

            await progress_msg.edit_text(result.reply, parse_mode="Markdown")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error in /create: %s", exc)
            await progress_msg.edit_text("❌ Failed to spawn agent.")

    # ── Free-text message handler ──────────────────────────────────────────────

    async def _handle_message(self, update: Any, context: Any) -> None:
        """Route free-text messages through the channel router."""
        chat_id = self._chat_id(update)
        text = (update.message.text or "").strip()
        if not text:
            return

        progress_msg = await update.message.reply_text("⏳ Thinking…")

        try:
            from core.database import AsyncSessionLocal
            from services.channel_router import InboundMessage, get_channel_router

            msg = InboundMessage(
                channel="telegram",
                channel_user_id=chat_id,
                content=text,
            )
            async with AsyncSessionLocal() as db:
                result = await get_channel_router().route(msg, db)

            await progress_msg.edit_text(
                result.reply or "(no response)", parse_mode="Markdown"
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Telegram message routing error: %s", exc)
            await progress_msg.edit_text("❌ Failed to process your message.")

    # ── Error handler ─────────────────────────────────────────────────────────

    async def _error_handler(self, update: Any, context: Any) -> None:
        logger.error("Telegram bot error: %s", context.error, exc_info=context.error)


# ── Module-level singleton ────────────────────────────────────────────────────

_adapter: TelegramAdapter | None = None


def get_telegram_adapter() -> TelegramAdapter:
    global _adapter
    if _adapter is None:
        _adapter = TelegramAdapter()
    return _adapter


async def start_telegram_bot() -> None:
    await get_telegram_adapter().start()


async def stop_telegram_bot() -> None:
    await get_telegram_adapter().stop()
