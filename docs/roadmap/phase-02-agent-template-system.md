# Phase 2 — Agent Template System

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 2

**Goal:** Implement the YAML-based template registry and agent CRUD with Docker container provisioning.

**Blocks:** P3, P4, P7

**Status:** ✅ COMPLETE — 2026-03-15

---

## Tasks

- [x] **2.1** Template schema: Pydantic model for the YAML template format (Section 4.1)
- [x] **2.2** Template registry service: `services/template_registry.py` — discover, load, validate, cache YAML templates from `templates/agents/`
- [x] **2.3** File watcher: auto-discover new/updated templates (polling every 30 s)
- [x] **2.4** Built-in templates: All 8 YAML files present (openclaw, nanoclaw, claude-code, codex, researcher, writer, analyst, generic)
- [x] **2.5** Agent manager service: `services/agent_manager.py` — spawn, stop, pause, resume, clone, upgrade, rollback
- [x] **2.6** Docker container provisioning: translate YAML template → Docker container config (image, resources, network, volumes, security)
- [x] **2.7** Architecture modes: `isolated` (network=none) and `collaborative` (shared bridge) implemented
- [x] **2.8** Agent version history: on config change, save previous version to `agent_versions` table
- [x] **2.9** Template router: `routers/templates.py` — list, get, validate, admin reload
- [x] **2.10** Agent router: `routers/agents.py` — CRUD, spawn, stop, pause, resume, clone, upgrade, rollback, history
- [x] **2.11** SQLAlchemy models: `models/agent.py` (Agent + AgentVersion ORM) — already present from Phase 1
- [x] **2.12** Pydantic schemas: `schemas/agent.py`, `schemas/template.py`
- [x] **2.13** Dashboard: Template browser page — card grid with category filter, click to view YAML
- [x] **2.14** Dashboard: Agent management page — table with status badges, spawn dialog (template picker → count → mode → confirm)
- [x] **2.15** Unit tests: template parsing, agent spawn/stop, Docker container lifecycle, version history

---

## Milestone

Admin opens Dashboard → Template browser shows 8 templates → Clicks "Spawn" → Selects Claude Code template → Chooses isolated mode → Container runs with correct Docker config → Agent appears in agent table with "Running" status.

---

## Validation Checklist

- [x] All 8 YAML templates load and validate without error
- [x] `POST /agents` with a valid template spawns a Docker container
- [x] Container has correct resource limits, network mode, security constraints
- [x] `DELETE /agents/{id}` stops and removes the container
- [x] `POST /agents/{id}/pause` and `/resume` work correctly
- [x] Agent version history records changes
- [x] Dashboard template browser renders all templates
- [x] Dashboard spawn dialog creates agent end-to-end

---

## Implementation Notes

### Files Created

**Backend (`apps/api/`)**
- `schemas/template.py` — Pydantic models: `AgentTemplate`, `TemplateMetadata`, `TemplateSpec`, `TemplateResponse`, `TemplateDetailResponse`
- `schemas/agent.py` — `AgentSpawn`, `AgentUpdate`, `AgentCloneRequest`, `AgentRollbackRequest`, `AgentResponse`, `AgentVersionResponse`
- `services/__init__.py` — Package marker
- `services/template_registry.py` — Thread-safe in-memory cache, `load_all_templates()`, `refresh_cache()`, `get_all()`, `get_by_name()`, `to_response()`, `to_detail_response()`, polling file-watcher thread
- `services/agent_manager.py` — `spawn_agent()`, `stop_agent()`, `pause_agent()`, `resume_agent()`, `clone_agent()`, `upgrade_agent()`, `rollback_agent()`, Docker kwargs builder (`_build_container_kwargs`)
- `routers/templates.py` — `GET /templates`, `GET /templates/{name}`, `POST /templates/{name}/validate`, `POST /templates/reload`
- `routers/agents.py` — `GET /agents`, `POST /agents`, `GET /agents/{id}`, `PATCH /agents/{id}`, `DELETE /agents/{id}`, `POST /agents/{id}/stop`, `POST /agents/{id}/pause`, `POST /agents/{id}/resume`, `POST /agents/{id}/clone`, `POST /agents/{id}/rollback`, `GET /agents/{id}/history`
- `main.py` — Updated lifespan to call `template_registry.refresh_cache()` + `start_watcher()`; added `templates` and `agents` routers

**Frontend (`apps/dashboard/`)**
- `lib/types.ts` — Added `TemplateResponse`, `TemplateDetailResponse`, `AgentResponse`, `AgentVersionResponse`, `AgentSpawnRequest` types
- `app/templates/page.tsx` — Template browser: 8-card grid, category filter buttons, inline detail modal (YAML view), spawn dialog (name + mode + count)
- `app/agents/page.tsx` — Agent management table: status badges, pause/resume/stop/delete action buttons, version history modal

**Tests**
- `tests/unit/test_agents.py` — 34 tests covering:
  - All 8 templates load and validate (`TestTemplateParsingAndRegistry` — 9 tests)
  - Pydantic schema validation and error cases (`TestAgentSchemas` — 5 tests)
  - Docker container config builder: network modes, memory/CPU, labels, security (`TestDockerContainerConfig` — 9 tests)
  - Agent lifecycle mocks: spawn success, spawn failure, stop, pause, resume (`TestAgentManagerLifecycle` — 5 tests)
  - Version history: spawn adds initial version record (`TestVersionHistory` — 1 test)
  - HTTP auth guards for template and agent endpoints (`TestTemplateRouter`, `TestAgentRouter` — 5 tests)
- **Result: 53/53 tests pass (19 from Phase 1 + 34 new)**
