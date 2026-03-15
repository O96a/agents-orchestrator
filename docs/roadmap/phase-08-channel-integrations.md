# Phase 8 — Channel Integrations

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 8

**Goal:** Multi-channel access — WhatsApp, Telegram, CLI, and Webhooks — with role-based routing.

---

## Tasks

- [ ] **8.1** Channel router: `services/channel_router.py` — unified message routing. Authenticate user, determine role, route to orchestrator or agent
- [ ] **8.2** Telegram adapter: `channels/telegram_adapter.py` — python-telegram-bot with inline keyboards, command handlers (`/start`, `/agents`, `/run`, `/create`), live progress editing
- [ ] **8.3** Telegram user linking: link Telegram chat_id to user record in PostgreSQL. Role-based command filtering
- [ ] **8.4** WhatsApp sidecar: `apps/whatsapp-sidecar/` — Node.js + Baileys. QR auth, message receive/send, file handling, auto-reconnect
- [ ] **8.5** WhatsApp-API bridge: sidecar sends received messages to FastAPI via HTTP POST `/internal/whatsapp/message`. API sends outgoing via Redis pub/sub `wa:outgoing`
- [ ] **8.6** WhatsApp user linking: link WhatsApp JID to user record. Admin commands via `/` prefix
- [ ] **8.7** CLI tool: `channels/cli_adapter.py` — Typer + Rich. Commands: `agents list/spawn/stop`, `pipelines list/create`, `templates list`, `orchestrator chat`, `metrics watch`
- [ ] **8.8** Webhook adapter: `channels/webhook_adapter.py` — incoming webhook endpoint with HMAC-SHA256 verification. Outgoing webhooks with exponential backoff retry (3 attempts: 1s, 5s, 30s)
- [ ] **8.9** Webhook router: `routers/webhooks.py` — CRUD, test endpoint, incoming receiver
- [ ] **8.10** Notification service: `services/notification_service.py` — multi-channel delivery, quiet hours, per-event channel config
- [ ] **8.11** Message logging: all channel messages stored in `messages` table with user_id, agent_id, direction
- [ ] **8.12** Unit tests: routing logic, Telegram commands, webhook HMAC, notification delivery

---

## Milestone

Admin sends `/agents list` via Telegram → Bot replies with agent table. External user sends message via WhatsApp → Routed to assigned agent → Agent responds → Reply delivered via WhatsApp.

---

## Validation Checklist

- [ ] Telegram bot responds to all commands with correct access control
- [ ] WhatsApp sidecar connects, receives messages, forwards to API
- [ ] CLI tool performs all operations with rich formatting
- [ ] Incoming webhooks verify HMAC signature
- [ ] Outgoing webhooks retry on failure with backoff
- [ ] Notification service respects quiet hours
- [ ] All messages logged to PostgreSQL
