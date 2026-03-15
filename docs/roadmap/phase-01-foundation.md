# Phase 1 — Foundation

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 1

**Goal:** Establish the monorepo, core services, database, and dev infrastructure. Everything subsequent builds on this.

**Blocks:** All subsequent phases

**Status:** ✅ COMPLETE — 2026-03-15

---

## Tasks

- [x] **1.1** Initialize monorepo structure (`apps/api/`, `apps/dashboard/`, `infra/`, `templates/`, `plugins/`)
- [x] **1.2** FastAPI skeleton: `main.py` with app factory, lifespan events, CORS middleware, `/health` endpoint
- [x] **1.3** Pydantic settings: `core/config.py` — loads all env vars with defaults and validation
- [x] **1.4** PostgreSQL setup: `core/database.py` — SQLAlchemy async engine, session factory, connection pool
- [x] **1.5** Alembic init: `alembic.ini` + `migrations/env.py` — first migration creates all 14 tables from Section 12
- [x] **1.6** Redis client: `core/redis_client.py` — async singleton with pub/sub helper, connection pool
- [x] **1.7** Docker SDK: `core/docker_client.py` — singleton wrapping `docker.DockerClient`, test container create/start/stop
- [x] **1.8** JWT auth: `core/security.py` — password hashing (bcrypt), JWT encode/decode, API key validation
- [x] **1.9** Auth router: `routers/auth.py` — login, refresh, `/auth/me`, API key CRUD
- [x] **1.10** Dependency injection: `core/dependencies.py` — `get_db`, `get_current_user`, `require_admin`
- [x] **1.11** Next.js 15 shell: app router, root layout, TailwindCSS v4, login page
- [x] **1.12** Dashboard auth: `useAuth` hook, Bearer token in fetch wrapper, redirect on 401
- [x] **1.13** Docker Compose dev stack: `infra/docker/compose.dev.yml` — api, dashboard, postgres, redis, prometheus
- [x] **1.14** `.env.example` with all variables documented
- [x] **1.15** Seed script: `scripts/seed.py` — creates admin user and loads default system settings
- [x] **1.16** Unit tests: auth endpoints, database connection, Redis connection, Docker SDK connection

---

## Milestone

`docker compose up` starts all services. API `/health` returns 200. Admin can login via Dashboard and see empty shell. All 14 tables exist in PostgreSQL.

---

## Validation Checklist

- [x] `POST /auth/login` returns JWT for seeded admin
- [x] `GET /auth/me` returns admin profile with Bearer token
- [x] PostgreSQL has 14 tables with correct schema (migration `0001_initial`)
- [x] Redis PING returns PONG
- [x] Docker SDK can list containers
- [x] Dashboard renders login page, accepts token, shows empty layout

---

## Implementation Notes

### Files Created

**Backend (`apps/api/`)**
- `main.py` — FastAPI app with lifespan, CORS, `/health`
- `core/config.py` — Pydantic settings for all env vars
- `core/database.py` — Async SQLAlchemy engine + session
- `core/redis_client.py` — Async Redis singleton + pub/sub
- `core/docker_client.py` — Docker SDK singleton
- `core/security.py` — bcrypt + JWT + API key generation
- `core/dependencies.py` — `get_db`, `get_current_user`, `require_admin`, `require_operator`
- `routers/auth.py` — login, refresh, `/auth/me`, API key CRUD
- `models/` — All 15 ORM models (users, agents, agent_versions, pipelines, pipeline_templates, tasks, events, agent_metrics, schedules, messages, orchestrator_sessions, webhooks, tool_plugins, system_settings, api_keys)
- `schemas/auth.py`, `schemas/common.py` — Pydantic schemas
- `migrations/env.py` — Alembic async migration env
- `migrations/versions/0001_initial.py` — Creates all 14 tables

**Frontend (`apps/dashboard/`)**
- Next.js 15 with TypeScript, TailwindCSS, App Router
- `app/login/page.tsx` — Login form with JWT auth
- `app/page.tsx` — Protected dashboard overview shell
- `hooks/useAuth.ts` — Auth state + login/logout
- `lib/api.ts` — Fetch wrapper with Bearer token + 401 redirect
- `lib/types.ts` — Shared TypeScript types

**Infrastructure**
- `infra/docker/compose.dev.yml` — api, dashboard, postgres, redis, prometheus
- `infra/prometheus/prometheus.yml` — Scrape config
- `scripts/seed.py` — Admin user + system settings seed

**Tests**
- `tests/conftest.py` — Mock-based fixtures (no live services needed)
- `tests/unit/test_auth.py` — 12 tests: password, JWT, API keys, endpoints
- `tests/unit/test_connections.py` — 7 tests: modules, Docker mock, 15 tables
- **Result: 19/19 tests pass**
