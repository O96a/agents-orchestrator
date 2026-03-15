# Phase 6 — Pipeline Engine

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 6

**Goal:** Multi-agent workflow execution with DAG dependencies, result assembly, and pipeline templates.

**Blocks:** P7

---

## Tasks

- [ ] **6.1** Pipeline engine service: `services/pipeline_engine.py` — decompose, dispatch, monitor, assemble
- [ ] **6.2** Task decomposition: call orchestrator's Ollama-powered decomposition with structured output parsing
- [ ] **6.3** Pipeline dispatch: create pipeline + task records in PostgreSQL. Queue ready tasks (no unmet deps) to Redis
- [ ] **6.4** Dependency resolver: topological sort, readiness check, circular dependency detection
- [ ] **6.5** Context builder: when task dependencies complete, inject predecessor results + any feedback into the task prompt
- [ ] **6.6** Feedback loops: if `is_feedback=true`, route result back to source task for revision (max 2 feedback iterations)
- [ ] **6.7** Pipeline monitor: `workers/pipeline_monitor.py` — polls every 5 seconds, updates pipeline status, broadcasts via WebSocket
- [ ] **6.8** Result assembler: collects all task results in dependency order → calls Ollama to produce cohesive final output
- [ ] **6.9** Pipeline template support: load YAML pipeline templates with variable substitution
- [ ] **6.10** Pipeline router: `routers/pipelines.py` — CRUD, `POST /pipelines/from-dag`, rerun, result
- [ ] **6.11** Task router: `routers/tasks.py` — list, detail, retry
- [ ] **6.12** Pipeline models + schemas: SQLAlchemy models, Pydantic schemas
- [ ] **6.13** Dashboard: Pipeline list page — status tabs, progress bars, cancel/rerun
- [ ] **6.14** Dashboard: Pipeline detail page — DAG visualization, task status dots, info panel, token/duration stats
- [ ] **6.15** Unit tests: decomposition, dispatch, dependency resolution, feedback, assembly

---

## Milestone

Admin types "Research quantum computing and write an article with code examples" → Orchestrator decomposes into 3-task pipeline → Tasks execute in dependency order → Results assembled → Final article delivered.

---

## Validation Checklist

- [ ] Pipeline created from natural language prompt with correct DAG structure
- [ ] Tasks execute in dependency order — blocked tasks wait for predecessors
- [ ] Feedback loops revise tasks up to configurable max iterations
- [ ] Assembled result is coherent and combines all task outputs
- [ ] Pipeline status updates broadcast via WebSocket
- [ ] Pipeline templates load and substitute variables correctly
- [ ] Dashboard shows pipeline list and detail with DAG visualization
