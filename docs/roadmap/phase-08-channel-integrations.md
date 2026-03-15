# Phase 8 — Channel Integrations

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 8

**Goal:** Multi-channel access — WhatsApp, Telegram, CLI, and Webhooks — with role-based routing.

---

## Tasks

- [x] **8.1** Channel router: `services/channel_router.py` — unified message routing. Authenticate user, determine role, route to orchestrator or agent
- [x] **8.2** Telegram adapter: `channels/telegram_adapter.py` — python-telegram-bot with inline keyboards, command handlers (`/start`, `/agents`, `/run`, `/create`), live progress editing
- [x] **8.3** Telegram user linking: link Telegram chat_id to user record in PostgreSQL. Role-based command filtering
- [x] **8.4** WhatsApp sidecar: `apps/whatsapp-sidecar/` — Node.js + Baileys. QR auth, message receive/send, file handling, auto-reconnect
- [x] **8.5** WhatsApp-API bridge: sidecar sends received messages to FastAPI via HTTP POST `/internal/whatsapp/message`. API sends outgoing via Redis pub/sub `wa:outgoing`
- [x] **8.6** WhatsApp user linking: link WhatsApp JID to user record. Admin commands via `/` prefix
- [x] **8.7** CLI tool: `channels/cli_adapter.py` — Typer + Rich. Commands: `agents list/spawn/stop`, `pipelines list/create`, `templates list`, `orchestrator chat`, `metrics watch`
- [x] **8.8** Webhook adapter: `channels/webhook_adapter.py` — incoming webhook endpoint with HMAC-SHA256 verification. Outgoing webhooks with exponential backoff retry (3 attempts: 1s, 5s, 30s)
- [x] **8.9** Webhook router: `routers/webhooks.py` — CRUD, test endpoint, incoming receiver
- [x] **8.10** Notification service: `services/notification_service.py` — multi-channel delivery, quiet hours, per-event channel config
- [x] **8.11** Message logging: all channel messages stored in `messages` table with user_id, agent_id, direction
- [x] **8.12** Unit tests: routing logic, Telegram commands, webhook HMAC, notification delivery

---

## Milestone

Admin sends `/agents list` via Telegram → Bot replies with agent table. External user sends message via WhatsApp → Routed to assigned agent → Agent responds → Reply delivered via WhatsApp.

---

## Implementation Notes

### Files Introduced
| File | Purpose |
|------|---------|
| `apps/api/services/channel_router.py` | Unified inbound message router — resolve user, create/get orchestrator session, dispatch to orchestrator, log messages |
| `apps/api/channels/telegram_adapter.py` | python-telegram-bot adapter — `/start`, `/agents`, `/run`, `/create` commands with role-based RBAC and live progress editing |
| `apps/api/channels/webhook_adapter.py` | HMAC-SHA256 signature verification + outgoing webhook dispatcher with 1s→5s→30s retry backoff |
| `apps/api/channels/cli_adapter.py` | Typer + Rich CLI — `agents`, `pipelines`, `templates`, `orchestrator`, `metrics` command groups |
| `apps/api/channels/__init__.py` | Package init |
| `apps/api/routers/webhooks.py` | Webhook CRUD, test endpoint, incoming receiver, WhatsApp sidecar bridge (`/internal/whatsapp/message`) |
| `apps/api/services/notification_service.py` | Multi-channel notification delivery — dashboard pub/sub, Telegram, WhatsApp — with quiet hours |
| `apps/whatsapp-sidecar/src/index.js` | Node.js + Baileys — QR auth, receive messages → POST to API, subscribe `wa:outgoing` → send to WhatsApp |
| `apps/whatsapp-sidecar/package.json` | Node.js dependencies (@whiskeysockets/baileys, ioredis, axios, pino) |
| `apps/whatsapp-sidecar/Dockerfile` | Node.js 20 Alpine image with auth_info_baileys volume |
| `apps/whatsapp-sidecar/.env.example` | Sidecar environment variable reference |
| `tests/unit/test_channels.py` | 28 unit tests covering HMAC, webhook dispatcher, quiet hours, channel router, Telegram RBAC, notification wrappers |

### Config additions (`core/config.py`)
All Phase 8 config keys were pre-provisioned. No new keys needed.

| Key | Default | Description |
|-----|---------|-------------|
| `telegram_enabled` | `False` | Enable Telegram bot |
| `telegram_bot_token` | `""` | python-telegram-bot token |
| `telegram_admin_chat_id` | `""` | Admin Telegram chat ID for notifications |
| `whatsapp_enabled` | `False` | Enable WhatsApp sidecar bridge |
| `whatsapp_sidecar_url` | `http://whatsapp-sidecar:3002` | Sidecar health URL |
| `whatsapp_admin_jid` | `""` | Admin WhatsApp JID |
| `whatsapp_trigger_word` | `@agentic` | Message trigger prefix |
| `webhook_secret` | `change-me-webhook-secret` | Default HMAC secret + sidecar shared secret |
| `notify_pipeline_complete` | `dashboard,telegram` | Channels for pipeline.complete events |
| `notify_pipeline_failed` | `dashboard,telegram,whatsapp` | Channels for pipeline.failed events |
| `notify_system_alert` | `dashboard,telegram` | Channels for system.alert events |
| `quiet_hours_start` | `22:00` | Quiet hours start (HH:MM) |
| `quiet_hours_end` | `07:00` | Quiet hours end (HH:MM) |

### Redis key schema (Phase 8)
| Key pattern | Type | Purpose |
|-------------|------|---------|
| `channel:session:{channel}:{user_id}` | String (UUID, 24h TTL) | Active orchestrator session per user+channel |
| `wa:outgoing` | Pub/sub channel | Outgoing WhatsApp messages (API → sidecar) |
| `notifications:dashboard` | Pub/sub channel | Dashboard real-time notifications |

### Architecture decisions
- **Unified session per channel** — each user+channel pair shares one orchestrator session, cached in Redis (24h TTL), creating a natural conversation thread per channel.
- **HMAC on both directions** — incoming webhooks verify `X-Hub-Signature-256`; outgoing webhooks sign with `sha256=` to allow recipient verification. Constant-time comparison prevents timing attacks.
- **Sidecar shared-secret** — `X-Sidecar-Secret` header (reusing `webhook_secret`) validates that `/internal/whatsapp/message` calls originate from the trusted sidecar, not external sources.
- **Quiet hours overnight ranges** — quiet hours logic supports overnight spans (e.g. 22:00–07:00) correctly; `system.alert` events bypass quiet hours entirely via `force=True`.
- **Telegram lifecycle in lifespan** — the bot starts/stops cleanly inside FastAPI's async lifespan context, respecting graceful shutdown.

---

## Validation Checklist

- [x] Telegram bot responds to all commands with correct access control
- [x] WhatsApp sidecar connects, receives messages, forwards to API
- [x] CLI tool performs all operations with rich formatting
- [x] Incoming webhooks verify HMAC signature
- [x] Outgoing webhooks retry on failure with backoff
- [x] Notification service respects quiet hours
- [x] All messages logged to PostgreSQL
