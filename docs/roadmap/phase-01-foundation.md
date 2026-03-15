# Phase 1 — Foundation

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 1

**Goal:** Establish the monorepo, core services, database, and dev infrastructure. Everything subsequent builds on this.

**Blocks:** All subsequent phases

---

## Tasks

- [ ] **1.1** Initialize monorepo structure (`apps/api/`, `apps/dashboard/`, `infra/`, `templates/`, `plugins/`)
- [ ] **1.2** FastAPI skeleton: `main.py` with app factory, lifespan events, CORS middleware, `/health` endpoint
- [ ] **1.3** Pydantic settings: `core/config.py` — loads all env vars with defaults and validation
- [ ] **1.4** PostgreSQL setup: `core/database.py` — SQLAlchemy async engine, session factory, connection pool
- [ ] **1.5** Alembic init: `alembic.ini` + `migrations/env.py` — first migration creates all 14 tables from Section 12
- [ ] **1.6** Redis client: `core/redis_client.py` — async singleton with pub/sub helper, connection pool
- [ ] **1.7** Docker SDK: `core/docker_client.py` — singleton wrapping `docker.DockerClient`, test container create/start/stop
- [ ] **1.8** JWT auth: `core/security.py` — password hashing (bcrypt), JWT encode/decode, API key validation
- [ ] **1.9** Auth router: `routers/auth.py` — login, refresh, `/auth/me`, API key CRUD
- [ ] **1.10** Dependency injection: `core/dependencies.py` — `get_db`, `get_current_user`, `require_admin`
- [ ] **1.11** Next.js 15 shell: app router, root layout, TailwindCSS v4, shadcn/ui init, login page
- [ ] **1.12** Dashboard auth: `useAuth` hook, Bearer token in fetch wrapper, redirect on 401
- [ ] **1.13** Docker Compose dev stack: `compose.dev.yml` — api, dashboard, postgres, redis, prometheus
- [ ] **1.14** `.env.example` with all variables documented
- [ ] **1.15** Seed script: `scripts/seed.py` — creates admin user and loads default agent templates
- [ ] **1.16** Unit tests: auth endpoints, database connection, Redis connection, Docker SDK connection

---

## Milestone

`docker compose up` starts all services. API `/health` returns 200. Admin can login via Dashboard and see empty shell. All 14 tables exist in PostgreSQL.

---

## Validation Checklist

- [ ] `POST /auth/login` returns JWT for seeded admin
- [ ] `GET /auth/me` returns admin profile with Bearer token
- [ ] PostgreSQL has 14 tables with correct schema
- [ ] Redis PING returns PONG
- [ ] Docker SDK can list containers
- [ ] Dashboard renders login page, accepts token, shows empty layout
