# Phase 12 — Production Hardening

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 12

**Goal:** Make the system resilient, secure, and deployable in production with zero-downtime capability.

---

## Tasks

- [ ] **12.1** Graceful shutdown: on SIGTERM, stop accepting new requests, drain active tasks, persist in-flight task state to PostgreSQL
- [ ] **12.2** Worker recovery: on startup, check for interrupted tasks in PostgreSQL, resume or mark as failed
- [ ] **12.3** Container security audit: verify all agent containers enforce cap-drop ALL, read-only rootfs, no-new-privileges, non-root user
- [ ] **12.4** Rate limiting: per-IP and per-user rate limits on all API endpoints (slowapi or custom middleware)
- [ ] **12.5** Database backups: `scripts/backup.sh` — automated daily pg_dump with gzip, 7-day retention, configurable backup path
- [ ] **12.6** Database maintenance: scheduled VACUUM ANALYZE, connection pool tuning
- [ ] **12.7** Production Docker Compose: `compose.prod.yml` — Caddy reverse proxy (auto TLS), health checks, restart policies (`unless-stopped`), resource limits
- [ ] **12.8** Caddyfile: reverse proxy rules — `/api/*` → FastAPI, `/*` → Next.js, `/ws/*` → WebSocket upgrade, automatic HTTPS
- [ ] **12.9** Environment hardening: no debug mode, secure cookie flags, HSTS headers, CORS strict origin
- [ ] **12.10** Log rotation: structured JSON logging with daily rotation, 30-day retention
- [ ] **12.11** Error handling: global exception handlers, structured error responses, Sentry integration (optional)
- [ ] **12.12** Comprehensive README.md: project overview, architecture diagram, quick start guide, deployment instructions, template authoring guide
- [ ] **12.13** Integration test suite: end-to-end flow — login → deploy agent → send task → pipeline executes → result returned
- [ ] **12.14** Load testing: verify system handles 20 concurrent agents with metric streaming

---

## Milestone

System deployed on production VPS via `docker compose -f compose.prod.yml up -d`. Auto-TLS via Caddy. 20 agents running simultaneously with stable metric streaming. Restart API service → workers recover interrupted tasks.

---

## Validation Checklist

- [ ] Graceful shutdown persists in-flight tasks
- [ ] Worker recovery resumes tasks after restart
- [ ] All containers pass security audit (no root, no caps, read-only fs)
- [ ] Rate limiting blocks excessive requests
- [ ] Automated backups run daily with 7-day retention
- [ ] Production compose starts all services with health checks
- [ ] Caddy terminates TLS and proxies correctly
- [ ] System stable under load with 20 concurrent agents
