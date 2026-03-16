# Phase 12 — Production Hardening

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 12

**Goal:** Make the system resilient, secure, and deployable in production with zero-downtime capability.

---

## Tasks

- [x] **12.1** Graceful shutdown: on SIGTERM, stop accepting new requests, drain active tasks, persist in-flight task state to PostgreSQL
- [x] **12.2** Worker recovery: on startup, check for interrupted tasks in PostgreSQL, resume or mark as failed
- [x] **12.3** Container security audit: verify all agent containers enforce cap-drop ALL, read-only rootfs, no-new-privileges, non-root user
- [x] **12.4** Rate limiting: per-IP and per-user rate limits on all API endpoints (custom Redis middleware, 200 rpm IP / 100 rpm user)
- [x] **12.5** Database backups: `scripts/backup.sh` — automated daily pg_dump with gzip, 7-day retention, configurable backup path
- [x] **12.6** Database maintenance: scheduled VACUUM ANALYZE, connection pool health checks
- [x] **12.7** Production Docker Compose: `compose.prod.yml` — Caddy reverse proxy (auto TLS), health checks, restart policies (`unless-stopped`), resource limits
- [x] **12.8** Caddyfile: reverse proxy rules — `/api/*` → FastAPI, `/*` → Next.js, `/ws/*` → WebSocket upgrade, automatic HTTPS
- [x] **12.9** Environment hardening: no debug mode in production, secure cookie flags, HSTS headers, CORS strict origin, docs disabled in prod
- [x] **12.10** Log rotation: structured JSON logging with daily rotation, 30-day retention (`core/logging_config.py`)
- [x] **12.11** Error handling: global exception handlers, structured error responses, optional Sentry integration
- [x] **12.12** Comprehensive README.md: project overview, architecture diagram, quick start guide, deployment instructions, template authoring guide, API reference, security docs
- [x] **12.13** Integration test suite: end-to-end flow — login → deploy agent → send task → pipeline executes → result returned (`tests/integration/test_phase12.py`)
- [x] **12.14** Load testing: Locust load test verifying 20 concurrent agents (`scripts/load_test.py`)

---

## Milestone

System deployed on production VPS via `docker compose -f compose.prod.yml up -d`. Auto-TLS via Caddy. 20 agents running simultaneously with stable metric streaming. Restart API service → workers recover interrupted tasks.

---

## Validation Checklist

- [x] Graceful shutdown persists in-flight tasks
- [x] Worker recovery resumes tasks after restart
- [x] All containers pass security audit (no root, no caps, read-only fs)
- [x] Rate limiting blocks excessive requests
- [x] Automated backups run daily with 7-day retention
- [x] Production compose starts all services with health checks
- [x] Caddy terminates TLS and proxies correctly
- [x] System stable under load with 20 concurrent agents

---

## Implementation Notes

### Files created / modified

| File | Task | Description |
|---|---|---|
| `apps/api/core/shutdown.py` | 12.1 | SIGTERM/SIGINT handler, global shutdown event |
| `apps/api/core/logging_config.py` | 12.10 | Structured JSON logging with daily rotation |
| `apps/api/core/rate_limiter.py` | 12.4 | Per-IP (200 rpm) + per-user (100 rpm) Redis middleware |
| `apps/api/core/security_headers.py` | 12.9 | HSTS, X-Frame-Options, X-Content-Type-Options middleware |
| `apps/api/core/error_handlers.py` | 12.11 | Global HTTP/validation/unhandled exception handlers + Sentry |
| `apps/api/workers/security_auditor.py` | 12.3 | Container security audit every 5 minutes |
| `apps/api/workers/db_maintenance.py` | 12.6 | VACUUM ANALYZE daily + connection pool health check |
| `apps/api/workers/agent_worker.py` | 12.2 | Added `recover_interrupted_tasks()` startup function |
| `apps/api/main.py` | 12.1/12.9/12.11 | Integrated shutdown handler, all middleware, error handlers |
| `apps/api/core/config.py` | 12.4/12.9 | Added rate limit, Sentry, log dir, backup config fields |
| `apps/api/requirements.txt` | 12.14 | Added `sentry-sdk[fastapi]`, `locust` |
| `infra/caddy/Caddyfile` | 12.8 | Full reverse proxy config with WS support, TLS, headers |
| `infra/docker/compose.prod.yml` | 12.7 | Production compose with health checks, limits, backup cron |
| `scripts/backup.sh` | 12.5 | pg_dump + gzip + 7-day retention + logging |
| `scripts/load_test.py` | 12.14 | Locust load test — 20 concurrent users, validation thresholds |
| `tests/integration/test_phase12.py` | 12.13 | E2E test: health, auth, security headers, pipeline flow |
| `README.md` | 12.12 | Comprehensive docs: overview, architecture, quick start, production, authoring guide |
