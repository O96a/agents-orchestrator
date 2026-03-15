# Phase 2 — Agent Template System

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 2

**Goal:** Implement the YAML-based template registry and agent CRUD with Docker container provisioning.

**Blocks:** P3, P4, P7

---

## Tasks

- [ ] **2.1** Template schema: Pydantic model for the YAML template format (Section 4.1)
- [ ] **2.2** Template registry service: `services/template_registry.py` — discover, load, validate, cache YAML templates from `templates/agents/`
- [ ] **2.3** File watcher: auto-discover new/updated templates (watchdog or polling)
- [ ] **2.4** Built-in templates: Create 8 YAML files (openclaw, nanoclaw, claude-code, codex, researcher, writer, analyst, generic)
- [ ] **2.5** Agent manager service: `services/agent_manager.py` — spawn, stop, pause, resume, clone, upgrade, rollback
- [ ] **2.6** Docker container provisioning: translate YAML template → Docker container config (image, resources, network, volumes, security)
- [ ] **2.7** Architecture modes: implement `isolated` (network=none + egress rules) and `collaborative` (shared bridge) network policies
- [ ] **2.8** Agent version history: on config change, save previous version to `agent_versions` table
- [ ] **2.9** Template router: `routers/templates.py` — list, get, create, update, delete, validate
- [ ] **2.10** Agent router: `routers/agents.py` — CRUD, spawn, stop, pause, resume, clone, upgrade, rollback, history
- [ ] **2.11** SQLAlchemy models: `models/agent.py` (Agent + AgentVersion ORM)
- [ ] **2.12** Pydantic schemas: `schemas/agent.py`, `schemas/template.py`
- [ ] **2.13** Dashboard: Template browser page — card grid with category filter, click to view YAML
- [ ] **2.14** Dashboard: Agent management page — table with status badges, spawn dialog (template picker → count → mode → confirm)
- [ ] **2.15** Unit tests: template parsing, agent spawn/stop, Docker container lifecycle, version history

---

## Milestone

Admin opens Dashboard → Template browser shows 8 templates → Clicks "Spawn" → Selects Claude Code template → Chooses isolated mode → Container runs with correct Docker config → Agent appears in agent table with "Running" status.

---

## Validation Checklist

- [ ] All 8 YAML templates load and validate without error
- [ ] `POST /agents` with a valid template spawns a Docker container
- [ ] Container has correct resource limits, network mode, security constraints
- [ ] `DELETE /agents/{id}` stops and removes the container
- [ ] `POST /agents/{id}/pause` and `/resume` work correctly
- [ ] Agent version history records changes
- [ ] Dashboard template browser renders all templates
- [ ] Dashboard spawn dialog creates agent end-to-end
