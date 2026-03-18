# Agents Orchestrator

**Unified Agent Operations Platform** — deploy, orchestrate, and monitor AI agents at scale.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-green.svg)](https://python.org)
[![Next.js 15](https://img.shields.io/badge/Next.js-15-black.svg)](https://nextjs.org)
[![Phase 12 Complete](https://img.shields.io/badge/Phase%2012-Production%20Hardening-brightgreen.svg)](#roadmap)

---

## Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Quick Start (Development)](#quick-start-development)
4. [Production Deployment](#production-deployment)
5. [Configuration Reference](#configuration-reference)
6. [Agent Template Authoring](#agent-template-authoring)
7. [API Reference](#api-reference)
8. [Observability](#observability)
9. [Security](#security)
10. [Development Guide](#development-guide)
11. [Testing](#testing)
12. [Roadmap](#roadmap)

---

## Overview

Agents Orchestrator is a production-grade platform for running LLM-powered AI agents inside Docker containers. It provides:

- **Template-based agent deployment** — define agents as YAML configs; spin them up with one API call.
- **Intelligent orchestrator** — natural-language task decomposition via Ollama LLMs.
- **Multi-agent pipeline engine** — DAG-based workflows with feedback loops and dependency injection.
- **Real-time observability** — 1 Hz metric streaming, Prometheus, Grafana, and a full audit log.
- **Multi-channel delivery** — REST, WebSocket, Telegram, WhatsApp, and inbound webhooks.
- **Plugin system** — hot-reloadable Python plugins for file ops, HTTP requests, shell execution, and more.
- **Production hardening** — graceful shutdown, worker recovery, rate limiting, auto TLS via Caddy, daily backups.

---

## Architecture

```
                         ┌─────────────────────────────────────────────┐
                         │                   Internet                   │
                         └───────────────────────┬─────────────────────┘
                                                 │ HTTPS/443
                         ┌───────────────────────▼─────────────────────┐
                         │         Caddy (auto-TLS, reverse proxy)      │
                         │  /api/* → FastAPI   /ws/* → WS   /* → Next  │
                         └───────┬─────────────────────────┬───────────┘
                                 │                         │
              ┌──────────────────▼──────────┐   ┌─────────▼────────────┐
              │   FastAPI (uvicorn)          │   │  Next.js Dashboard   │
              │   • 15+ REST routers         │   │  • Real-time metrics │
              │   • WebSocket endpoints      │   │  • Agent management  │
              │   • Worker pool embedded     │   │  • Pipeline viewer   │
              │   • Rate limiting / HSTS     │   │  • Orchestrator chat │
              └─────┬──────────┬────────────┘   └──────────────────────┘
                    │          │
       ┌────────────▼─┐   ┌───▼─────────────────────┐
       │  PostgreSQL   │   │          Redis           │
       │  (tasks,      │   │  • Task Streams (XADD)  │
       │   agents,     │   │  • Pub/Sub (metrics)    │
       │   metrics,    │   │  • Rate-limit counters  │
       │   sessions)   │   │  • Agent chat history   │
       └──────────────┘   └─────────────────────────┘
                    │
       ┌────────────▼────────────────────────────────┐
       │            Docker (agent containers)         │
       │   agent-{uuid}  ← isolated / collaborative  │
       │   cap_drop: ALL, read-only rootfs, non-root  │
       └─────────────────────────────────────────────┘
                    │
       ┌────────────▼────────────────────────────────┐
       │  Ollama LLM (orchestrator + agent execution) │
       │  primary: llama3.2  │  fallback: mistral     │
       └─────────────────────────────────────────────┘
```

### Component Map

| Component | Path | Purpose |
|---|---|---|
| FastAPI app | `apps/api/main.py` | App factory, lifespan, middleware |
| Config | `apps/api/core/config.py` | All env-var settings with validation |
| Agent manager | `apps/api/services/agent_manager.py` | Spawn / stop / upgrade / rollback containers |
| Pipeline engine | `apps/api/services/pipeline_engine.py` | DAG decomposition & execution with feedback loops |
| Orchestrator | `apps/api/services/orchestrator.py` | Intent classification, session management |
| Worker pool | `apps/api/workers/agent_worker.py` | Redis-stream task consumers + startup recovery |
| Plugin system | `apps/api/services/plugin_manager.py` | Hot-reloadable Python plugins |
| Metrics | `apps/api/services/metrics_collector.py` | 1 s psutil + Docker stats, Prometheus gauges |
| Security auditor | `apps/api/workers/security_auditor.py` | Container hardening audit (every 5 min) |
| DB maintenance | `apps/api/workers/db_maintenance.py` | Scheduled VACUUM ANALYZE (daily) |
| Rate limiter | `apps/api/core/rate_limiter.py` | Per-IP + per-user Redis-backed rate limiting |
| Error handlers | `apps/api/core/error_handlers.py` | Structured JSON errors + optional Sentry |
| Dashboard | `apps/dashboard/` | Next.js 15 with real-time charts |
| Caddy | `infra/caddy/Caddyfile` | TLS termination + reverse proxy |
| Prod compose | `infra/docker/compose.prod.yml` | Production service definitions |
| Dev compose | `infra/docker/compose.dev.yml` | Local development stack |
| Backup script | `scripts/backup.sh` | Daily pg_dump with 7-day retention |
| Load test | `scripts/load_test.py` | Locust load test (20 concurrent agents) |

---

## Quick Start (Development)

### Prerequisites

- Docker ≥ 24 and Docker Compose ≥ 2.20
- Python 3.12+ (for running tests locally)
- Git

### 1. Clone and configure

```bash
git clone https://github.com/your-org/agents-orchestrator.git
cd agents-orchestrator
cp .env.example .env   # edit with your values
```

Minimum required `.env` values for development:

```dotenv
SECRET_KEY=dev-secret-change-me-in-production
ADMIN_EMAIL=admin@agents-orchestrator.local
ADMIN_PASSWORD=change-me
```

### 2. Start the development stack

```bash
docker compose -f infra/docker/compose.dev.yml up -d
```

Services started:

| Service | URL | Credentials |
|---|---|---|
| FastAPI API | http://localhost:8000 | — |
| API docs (Swagger) | http://localhost:8000/docs | — |
| Next.js dashboard | http://localhost:3000 | admin@agents-orchestrator.local / change-me |
| Prometheus | http://localhost:9090 | — |
| Grafana | http://localhost:3001 | admin / change-me |
| PostgreSQL | localhost:5432 | agents / agents |
| Redis | localhost:6379 | — |

### 3. Run database migrations

```bash
docker compose -f infra/docker/compose.dev.yml exec api alembic upgrade head
```

### 4. Seed initial data

```bash
docker compose -f infra/docker/compose.dev.yml exec api python scripts/seed.py
```

### 5. Verify

```bash
curl http://localhost:8000/health
# {"status":"ok","services":{"api":"ok","redis":"ok","docker":"ok"}}
```

---

## Production Deployment

### Prerequisites

- A VPS with Docker ≥ 24 and Docker Compose ≥ 2.20
- A domain name with DNS A-record pointing to the server
- Ports 80 and 443 open in the firewall

### 1. Configure production environment

```bash
cp .env.example .env
```

Edit `.env` with production values:

```dotenv
# Domain and TLS
DOMAIN=agents-orchestrator.yourdomain.com
CADDY_EMAIL=admin@yourdomain.com

# Security — generate with: openssl rand -hex 32
SECRET_KEY=<64-char-random-string>
ADMIN_EMAIL=admin@yourdomain.com
ADMIN_PASSWORD=<strong-password>

# PostgreSQL
PGPASSWORD=<strong-db-password>

# Grafana
GRAFANA_ADMIN_PASSWORD=<strong-grafana-password>

# CORS (must match your domain exactly)
CORS_ORIGINS=https://agents-orchestrator.yourdomain.com

# Optional integrations
TELEGRAM_ENABLED=false
TELEGRAM_BOT_TOKEN=
SENTRY_DSN=

APP_ENV=production
```

### 2. Deploy

```bash
docker compose -f infra/docker/compose.prod.yml pull
docker compose -f infra/docker/compose.prod.yml up -d
```

Caddy automatically provisions a Let's Encrypt TLS certificate on first startup.

### 3. Run migrations

```bash
docker compose -f infra/docker/compose.prod.yml exec api alembic upgrade head
```

### 4. Verify production deployment

```bash
# Health check
curl https://agents-orchestrator.yourdomain.com/api/health

# Tail API logs
docker compose -f infra/docker/compose.prod.yml logs -f api
```

### 5. Database backups

Backups run automatically at **02:00 UTC daily** via the `backup` container and are stored in the `api_backups` Docker volume (mapped to `/var/backups/agents-orchestrator`). A **7-day retention policy** is enforced automatically.

To run a manual backup:

```bash
docker compose -f infra/docker/compose.prod.yml exec backup /usr/local/bin/backup.sh
```

To restore from a backup:

```bash
# Copy backup out of the volume
docker compose -f infra/docker/compose.prod.yml exec backup \
  ls /var/backups/agents-orchestrator/

# Restore (replace <file> with the chosen backup filename)
docker compose -f infra/docker/compose.prod.yml exec -e PGPASSWORD=<pw> postgres \
  gunzip -c /var/backups/agents-orchestrator/<file> | \
  psql -U agents agents_orchestrator
```

### 6. Zero-downtime restart

```bash
# Rolling restart of the API service only
docker compose -f infra/docker/compose.prod.yml up -d --no-deps --force-recreate api
```

The API handles `SIGTERM` gracefully:
1. Stops accepting new requests (returns 503 to new clients).
2. Drains active worker tasks (waits for each to finish or timeout).
3. Persists any still-running task states to PostgreSQL as `interrupted`.
4. On the next startup, `recover_interrupted_tasks()` re-queues eligible tasks automatically.

---

## Configuration Reference

All settings load from environment variables or a `.env` file at the repo root.

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `development` | `development` or `production` |
| `DEBUG` | `true` | Debug mode; always `false` in production |
| `LOG_LEVEL` | `info` | `debug`, `info`, `warning`, `error` |
| `SECRET_KEY` | `change-me-…` | JWT signing key (min 64 chars in prod) |
| `DATABASE_URL` | `postgresql+asyncpg://…` | Async PostgreSQL DSN |
| `REDIS_URL` | `redis://redis:6379/0` | Redis connection string |
| `DOMAIN` | `agents-orchestrator.yourdomain.com` | Public domain for Caddy TLS |
| `CADDY_EMAIL` | `admin@yourdomain.com` | Let's Encrypt registration email |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated allowed origins |
| `RATE_LIMIT_IP_RPM` | `200` | Per-IP rate limit (requests/minute) |
| `RATE_LIMIT_USER_RPM` | `100` | Per-user rate limit (requests/minute) |
| `GUARD_MAX_AGENTS` | `20` | Maximum concurrent running agents |
| `GUARD_MIN_FREE_RAM_MB` | `512` | Minimum free RAM before blocking agent spawn |
| `GUARD_MAX_CPU_LOAD_PCT` | `80.0` | CPU load threshold (%) |
| `GUARD_MIN_FREE_DISK_GB` | `5.0` | Minimum free disk space |
| `OLLAMA_HOST` | `https://api.ollama.com` | Ollama API endpoint |
| `OLLAMA_ORCHESTRATOR_MODEL` | `llama3.2` | Model for intent classification |
| `OLLAMA_AGENT_MODEL` | `llama3.2` | Default model for agent execution |
| `OLLAMA_FALLBACK_MODEL` | `mistral` | Fallback when primary model is unavailable |
| `API_WORKERS` | `4` | Number of uvicorn worker processes |
| `SENTRY_DSN` | `` | Sentry DSN (empty = Sentry disabled) |
| `BACKUP_DIR` | `/var/backups/agents-orchestrator` | pg_dump output directory |
| `BACKUP_RETENTION_DAYS` | `7` | Days of backups to retain |
| `LOG_DIR` | `/var/log/agents-orchestrator` | JSON log file directory |
| `TELEGRAM_ENABLED` | `false` | Enable Telegram bot channel |
| `TELEGRAM_BOT_TOKEN` | `` | Bot token from @BotFather |
| `WHATSAPP_ENABLED` | `false` | Enable WhatsApp channel |
| `EVENT_RETENTION_DAYS` | `90` | Days before audit events are auto-deleted |

See `apps/api/core/config.py` for the complete list with types and validation.

---

## Agent Template Authoring

Templates live in `templates/agents/*.yaml`. Every agent requires a metadata block, a container spec, resource limits, and a security policy.

### Minimal template

```yaml
# templates/agents/my-agent.yaml
apiVersion: agents-orchestrator/v1
kind: AgentTemplate

metadata:
  name: my-agent
  version: "1.0.0"
  description: "A minimal custom agent"
  category: custom

spec:
  container:
    image: python:3.12-slim
    command: ["python", "/agent/main.py"]

  resources:
    memory: "512Mi"
    cpu: "0.5"

  security:
    runAsUser: 1000           # non-root UID (required)
    readOnlyRootfs: true
    noNewPrivileges: true
    dropCapabilities: ["ALL"]

  capabilities:
    roles: ["my-role"]
    rateLimitRpm: 60
```

### Full template reference

```yaml
spec:
  container:
    image: string             # Docker image (required)
    entrypoint: [string]      # Override ENTRYPOINT (optional)
    command: [string]         # Override CMD (optional)
    healthCheck:
      command: ["CMD", "python", "-c", "import sys; sys.exit(0)"]
      retries: 3

  resources:
    memory: "1Gi"             # e.g. 512Mi, 1Gi, 2Gi
    cpu: "1.0"                # cores (e.g. 0.5, 1.0, 2.0)

  security:
    runAsUser: 1000           # UID to run as (must be non-zero)
    readOnlyRootfs: true      # mount root filesystem read-only
    noNewPrivileges: true     # prevent privilege escalation via setuid/setgid
    dropCapabilities: ["ALL"] # drop all Linux capabilities

  capabilities:
    roles: [string]           # roles this agent can claim tasks for
    rateLimitRpm: 60          # requests per minute (per agent)
    tools: [string]           # plugin names the agent may invoke
```

### Built-in templates

| Template | Description | RAM | CPU |
|---|---|---|---|
| `openclaw` | Marketplace browsing, transactions | 1024Mi | 1.0 |
| `nanoclaw` | Lightweight task execution | 512Mi | 0.5 |
| `claude-code` | Code generation, review, debugging | 2048Mi | 1.5 |
| `codex` | Code analysis and completion | 2048Mi | 1.5 |
| `researcher` | Web research, summarisation | 1024Mi | 1.0 |
| `writer` | Documents, reports, articles | 1024Mi | 0.5 |
| `analyst` | Data analysis and metrics | 1024Mi | 1.0 |
| `generic` | Minimal base for custom prompts | 512Mi | 0.5 |

Templates are **hot-reloaded**: drop a new `.yaml` file into `templates/agents/` and the registry picks it up within 30 seconds.

---

## API Reference

Interactive documentation is available at `/docs` (Swagger UI) and `/redoc` in development mode. These are **disabled in production** for security.

### Authentication

```bash
# Get a JWT token
curl -X POST http://localhost:8000/auth/login \
     -H "Content-Type: application/json" \
     -d '{"email":"admin@agents-orchestrator.local","password":"change-me"}'
# → {"access_token":"eyJ...","token_type":"bearer"}

# Use the token in subsequent requests
curl http://localhost:8000/agents \
     -H "Authorization: Bearer <token>"
```

### Key endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | Public | Service health check |
| `POST` | `/auth/login` | Public | Get JWT access token |
| `POST` | `/auth/refresh` | JWT | Renew token |
| `GET` | `/auth/me` | JWT | Current user profile |
| `POST` | `/agents` | JWT | Spawn agent from template |
| `GET` | `/agents` | JWT | List agents (filter by status) |
| `GET` | `/agents/{id}` | JWT | Agent detail |
| `DELETE` | `/agents/{id}` | JWT | Stop and delete agent |
| `POST` | `/agents/{id}/rollback` | JWT | Restore previous version |
| `POST` | `/pipelines` | JWT | Create pipeline from NLP prompt |
| `POST` | `/pipelines/from-dag` | JWT | Create pipeline from explicit DAG |
| `GET` | `/pipelines/{id}/result` | JWT | Get assembled pipeline result |
| `DELETE` | `/pipelines/{id}` | JWT | Cancel pipeline |
| `WS` | `/ws/metrics` | JWT (token=) | 1 Hz metric stream |
| `WS` | `/ws/pipelines/{id}` | JWT | Real-time pipeline updates |
| `POST` | `/orchestrator/chat` | JWT | AI chat with intent classification |
| `GET` | `/templates` | JWT | List agent templates |
| `GET` | `/plugins` | JWT | List plugins |
| `POST` | `/plugins/{name}/toggle` | Admin | Enable/disable plugin |
| `GET` | `/metrics/prometheus` | JWT | Prometheus scrape endpoint |
| `GET` | `/server/resources` | JWT | Host resource snapshot |
| `GET` | `/server/capacity` | JWT | Capacity headroom analysis |
| `GET` | `/events/export` | JWT | Audit log export (JSON/CSV) |

### Rate limits

All endpoints are subject to rate limiting (configurable via environment variables):

- **Per-IP**: 200 requests/minute (applies when no JWT is present)
- **Per-user**: 100 requests/minute (applies when a valid JWT is sent)

When exceeded, the API returns `429 Too Many Requests` with a `Retry-After: 60` header.

---

## Observability

### Grafana dashboards

Navigate to `http://localhost:3001` (dev) or the Grafana sub-path in production.

Pre-provisioned dashboards:

- **System Overview** — CPU, RAM, disk, network I/O (1 s resolution)
- **Agent Performance** — task throughput, duration (p50/p95), token usage, failure rate
- **Pipeline Health** — active, completed, failed pipelines over time
- **Alert History** — alert rule activations and recovery events

### Prometheus metrics

Scraped from `GET /metrics/prometheus`:

| Metric | Type | Description |
|---|---|---|
| `agentic_lab_tasks_completed_total` | Counter | Successfully completed tasks |
| `agentic_lab_tasks_failed_total` | Counter | Failed tasks |
| `agentic_lab_tokens_used_total` | Counter | Total LLM tokens consumed |
| `agentic_lab_agents_running` | Gauge | Currently running agents |
| `agentic_lab_queue_depth` | Gauge | Pending tasks in Redis Streams |
| `agentic_lab_cpu_pct` | Gauge | Host CPU utilisation |
| `agentic_lab_ram_free_gb` | Gauge | Host free RAM |
| `agentic_lab_disk_free_gb` | Gauge | Host free disk |

### Structured JSON logs

All log output is in newline-delimited JSON (NDJSON):

```json
{"ts":"2026-03-16T10:00:00.000000+00:00","level":"INFO","logger":"workers.agent_worker","msg":"AgentWorker started: agent=abc... role=generic container=xyz..."}
```

Logs are written to **stdout** (always) and **daily-rotating files** in production:

- Location: `/var/log/agents-orchestrator/api.log` (inside `api_logs` Docker volume)
- Rotation: daily at midnight UTC
- Retention: 30 days

### Alert rules

The built-in alert engine evaluates rules every 30 seconds:

| Rule | Trigger | Delivery |
|---|---|---|
| Consecutive failures | ≥ 3 failed tasks per agent | Dashboard + Telegram |
| Agent down | Agent status = `error` | Dashboard + Telegram |
| Queue depth | > 200 pending tasks | Dashboard |
| Token budget | > 1M tokens/day | Dashboard + Telegram |

---

## Security

### Container hardening (per agent)

All agent containers are launched with the following mandatory security constraints:

| Control | Setting | Purpose |
|---|---|---|
| **Non-root user** | `runAsUser: ≥1` | Prevent host privilege escalation |
| **Read-only rootfs** | `readOnlyRootfs: true` | Prevent container compromise persistence |
| **No new privileges** | `noNewPrivileges: true` | Block setuid/setgid escalation |
| **All capabilities dropped** | `CapDrop: [ALL]` | Minimal attack surface |

A background **security auditor** (`workers/security_auditor.py`) verifies these policies on every running agent container every 5 minutes and logs violations at `ERROR` level.

### API security

- **JWT authentication** — HS256 tokens, 24-hour expiry, verified on every protected request
- **API key auth** — `X-API-Key` header for service-to-service calls (admin-managed)
- **Role-based access** — `admin`, `operator`, `viewer` roles enforced per endpoint
- **Rate limiting** — 200 req/min per IP, 100 req/min per authenticated user (Redis fixed-window)
- **HMAC webhook verification** — inbound webhooks reject requests without a valid HMAC-SHA256 signature
- **Input validation** — Pydantic v2 schemas on all request bodies; 422 on failure

### Transport security (production)

- Automatic TLS via Let's Encrypt (Caddy manages certificate rotation)
- HTTP → HTTPS permanent redirect
- `Strict-Transport-Security: max-age=31536000; includeSubDomains; preload`
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `X-XSS-Protection: 1; mode=block`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()`
- Swagger UI and ReDoc **disabled in production** (`APP_ENV=production`)

### CORS

Set `CORS_ORIGINS` to your exact frontend origin(s). Wildcard origins are not accepted in production:

```dotenv
# Development
CORS_ORIGINS=http://localhost:3000

# Production
CORS_ORIGINS=https://agents-orchestrator.example.com
```

### Optional Sentry integration

Install `sentry-sdk[fastapi]` and set `SENTRY_DSN` to enable automatic error capture with stack traces, without exposing them to clients:

```dotenv
SENTRY_DSN=https://your-key@sentry.io/your-project
```

---

## Development Guide

### Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12+, FastAPI, SQLAlchemy 2 (async), Alembic |
| Frontend | Next.js 15, TailwindCSS v4, shadcn/ui, Recharts, ReactFlow |
| Database | PostgreSQL 16-alpine, Redis 7-alpine |
| Runtime | Docker Engine 24+ |
| LLM | Ollama (llama3.2, mistral) |
| Observability | Prometheus, Grafana |
| Proxy | Caddy 2 (auto-TLS) |

### Project structure

```
agents-orchestrator/
├── apps/
│   ├── api/
│   │   ├── core/           # Config, DB, security, rate limiter, logging
│   │   ├── models/         # SQLAlchemy ORM models
│   │   ├── routers/        # API endpoint routers (15+ modules)
│   │   ├── schemas/        # Pydantic request/response schemas
│   │   ├── services/       # Business logic (agent mgr, pipeline, orchestrator, …)
│   │   ├── workers/        # Background tasks (worker pool, audit, maintenance)
│   │   └── channels/       # Channel adapters (Telegram, WhatsApp, CLI, WebSocket)
│   ├── dashboard/          # Next.js 15 frontend
│   └── whatsapp-sidecar/   # WhatsApp bridge (Node.js / Baileys)
├── docs/
│   ├── PRD.md
│   └── roadmap/            # Phase-by-phase implementation plans (phases 1–12)
├── infra/
│   ├── caddy/              # Caddyfile (auto-TLS, reverse proxy rules)
│   ├── docker/             # compose.dev.yml, compose.prod.yml
│   ├── grafana/            # Dashboard provisioning + JSON definitions
│   └── prometheus/         # prometheus.yml scrape config
├── plugins/                # Built-in plugins: file_ops, http_request, shell_exec, …
├── scripts/
│   ├── backup.sh           # Daily pg_dump + 7-day retention
│   ├── load_test.py        # Locust load test (20 concurrent agents)
│   └── seed.py             # Database seeding (admin user, default settings)
├── templates/
│   ├── agents/             # YAML agent template definitions
│   └── pipelines/          # YAML pipeline template definitions
└── tests/
    ├── unit/               # Unit tests (12 modules)
    └── integration/        # E2E integration tests
```

### Adding a plugin

1. Create `plugins/my_plugin.py`:

```python
from plugins.base import BasePlugin, PluginResult

class MyPlugin(BasePlugin):
    name = "my_plugin"
    description = "Does something useful"

    async def execute(self, **kwargs) -> PluginResult:
        # Access kwargs from the plugin call
        input_data = kwargs.get("input", "")
        return PluginResult(success=True, output=f"Processed: {input_data}")

plugin = MyPlugin()
```

2. The plugin is discovered and hot-reloaded within 100 ms (watchdog file watcher).
3. Enable via `POST /plugins/my_plugin/toggle`.
4. Execute manually via `POST /plugins/my_plugin/execute`.

### Adding a database migration

```bash
# Auto-generate from model changes
docker compose -f infra/docker/compose.dev.yml exec api \
  alembic revision --autogenerate -m "describe_your_change"

# Apply
docker compose -f infra/docker/compose.dev.yml exec api \
  alembic upgrade head
```

---

## Testing

### Running the test suite

```bash
# Install dependencies
pip install -r apps/api/requirements.txt pytest pytest-asyncio httpx

# Unit tests (no running services required)
pytest tests/unit/ -v

# Integration tests (requires running dev stack)
docker compose -f infra/docker/compose.dev.yml up -d
pytest tests/integration/ -v

# Phase 12 end-to-end test
pytest tests/integration/test_phase12.py -v

# Load test — 20 concurrent users, 2 minutes
pip install locust
locust -f scripts/load_test.py --host http://localhost:8000 \
       --headless -u 20 -r 5 -t 120s --html reports/load_test.html
```

### Test coverage

| Test file | What it covers |
|---|---|
| `tests/unit/test_agents.py` | Template parsing, Docker config, agent schemas |
| `tests/unit/test_auth.py` | JWT validation, role-based access |
| `tests/unit/test_pipeline_engine.py` | DAG decomposition, topological sort, result assembly |
| `tests/unit/test_orchestrator.py` | Intent classification, session CRUD |
| `tests/unit/test_metrics.py` | Resource collection, capacity analysis |
| `tests/unit/test_channels.py` | Webhook routing, HMAC verification |
| `tests/unit/test_plugin_system.py` | Plugin loading, execution, enable/disable |
| `tests/unit/test_telemetry.py` | Prometheus counters, alert engine rules |
| `tests/unit/test_agent_bus.py` | Redis pub/sub messaging |
| `tests/unit/test_connections.py` | Database + Redis connectivity |
| `tests/integration/test_phase09.py` | Dashboard API — filters, CSV export, WebSocket |
| `tests/integration/test_phase12.py` | Health, security headers, auth, rate limits, pipeline E2E |

---

## Roadmap

| Phase | Status | Description |
|---|---|---|
| 1 — Foundation | ✅ | FastAPI + PostgreSQL + Redis + Docker baseline |
| 2 — Agent Template System | ✅ | YAML templates, spawn/stop/upgrade/rollback |
| 3 — Resource Intelligence | ✅ | Pre-flight guards, 1 s metrics, capacity analysis |
| 4 — Intelligent Orchestrator | ✅ | Intent classification, NLP decomposition, session management |
| 5 — Dashboard Core Views | ✅ | Next.js dashboard, real-time WebSocket metric streams |
| 6 — Pipeline Engine | ✅ | DAG workflows, feedback loops, result assembly |
| 7 — Agent Communication Bus | ✅ | Redis Streams, per-agent task queues, dead-letter queue |
| 8 — Channel Integrations | ✅ | Telegram, WhatsApp, inbound webhooks, CLI adapter |
| 9 — Dashboard Advanced Views | ✅ | Filters, export, charts, pipeline visualiser |
| 10 — Telemetry & Observability | ✅ | Alert engine, report generator, event archiver |
| 11 — Plugin System | ✅ | Hot-reloadable plugins: file ops, HTTP, shell, email |
| **12 — Production Hardening** | ✅ | Graceful shutdown, worker recovery, rate limiting, Caddy auto-TLS, daily backups, VACUUM, security audit, structured JSON logs, Sentry, README |

---

## License

MIT © Agents Orchestrator Contributors


---

## Overview

Agents Orchestrator merges the orchestration engine of [mehaisi-swarm](https://github.com/O96a/mehaisi-swarm) with a monitoring-first control plane into one production-grade system. An **Ollama-powered intelligent orchestrator** lets you deploy and manage AI agents conversationally from the dashboard.

### Key Features

- **Template-Based Agent Deployment** — YAML-defined agent types (OpenClaw, Claude Code, Codex, Researcher, Custom). Add new types by dropping a YAML file.
- **Intelligent Orchestrator** — Conversational AI brain that recommends deployments, decomposes tasks, and manages agents.
- **Resource Intelligence** — 1-second telemetry for host + containers, spawn guards that block deployment when resources are tight.
- **Multi-Architecture** — Deploy agents in full Docker isolation or collaborative mode (shared network + message bus).
- **Pipeline Engine** — Visual DAG builder for multi-agent workflows with dependency resolution and feedback loops.
- **Multi-Channel** — Dashboard, WhatsApp, Telegram, CLI, Webhooks — with role-based access control.
- **Production Observability** — Prometheus + Grafana + heartbeat tracking + alerts + scheduled reports.
- **Plugin System** — Hot-reloadable plugins extending agent capabilities.

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│              Dashboard (Next.js 15)                      │
│  Orchestrator Chat · Agent Grid · Pipeline Builder       │
└────────────────────────┬────────────────────────────────┘
                         │ REST + WebSocket
                         ▼
┌─────────────────────────────────────────────────────────┐
│            Orchestrator API (FastAPI)                     │
│  AI Brain · Agent Lifecycle · Resource Guard · Pipelines │
└──────┬──────────┬──────────┬──────────┬─────────────────┘
       │          │          │          │
       ▼          ▼          ▼          ▼
  PostgreSQL    Redis     Docker    Channels
  (persist)   (pub/sub)  (agents)  (WA/TG/CLI)
```

