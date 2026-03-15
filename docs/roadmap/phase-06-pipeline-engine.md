# Phase 6 — Pipeline Engine

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 6

**Goal:** Multi-agent workflow execution with DAG dependencies, result assembly, and pipeline templates.

**Blocks:** P7

---

## Tasks

- [x] **6.1** Pipeline engine service: `services/pipeline_engine.py` — decompose, dispatch, monitor, assemble
- [x] **6.2** Task decomposition: call orchestrator's Ollama-powered decomposition with structured output parsing
- [x] **6.3** Pipeline dispatch: create pipeline + task records in PostgreSQL. Queue ready tasks (no unmet deps) to Redis
- [x] **6.4** Dependency resolver: topological sort, readiness check, circular dependency detection
- [x] **6.5** Context builder: when task dependencies complete, inject predecessor results + any feedback into the task prompt
- [x] **6.6** Feedback loops: if `is_feedback=true`, route result back to source task for revision (max 2 feedback iterations)
- [x] **6.7** Pipeline monitor: `workers/pipeline_monitor.py` — polls every 5 seconds, updates pipeline status, broadcasts via WebSocket
- [x] **6.8** Result assembler: collects all task results in dependency order → calls Ollama to produce cohesive final output
- [x] **6.9** Pipeline template support: load YAML pipeline templates with variable substitution
- [x] **6.10** Pipeline router: `routers/pipelines.py` — CRUD, `POST /pipelines/from-dag`, rerun, result
- [x] **6.11** Task router: `routers/tasks.py` — list, detail, retry
- [x] **6.12** Pipeline models + schemas: SQLAlchemy models, Pydantic schemas
- [x] **6.13** Dashboard: Pipeline list page — status tabs, progress bars, cancel/rerun
- [x] **6.14** Dashboard: Pipeline detail page — DAG visualization, task status dots, info panel, token/duration stats
- [x] **6.15** Unit tests: decomposition, dispatch, dependency resolution, feedback, assembly

---

## Milestone

Admin types "Research quantum computing and write an article with code examples" → Orchestrator decomposes into 3-task pipeline → Tasks execute in dependency order → Results assembled → Final article delivered.

---

## Validation Checklist

- [x] Pipeline created from natural language prompt with correct DAG structure
- [x] Tasks execute in dependency order — blocked tasks wait for predecessors
- [x] Feedback loops revise tasks up to configurable max iterations
- [x] Assembled result is coherent and combines all task outputs
- [x] Pipeline status updates broadcast via WebSocket
- [x] Pipeline templates load and substitute variables correctly
- [x] Dashboard shows pipeline list and detail with DAG visualization

---

## Implementation Notes

### Files Created
- `apps/api/schemas/pipeline.py` — Pydantic schemas: `PipelineCreate`, `PipelineFromDagRequest`, `PipelineResponse`, `PipelineSummaryResponse`, `TaskResponse`, `PipelineTemplateCreate/Response`, `PipelineUpdateEvent`
- `apps/api/services/pipeline_engine.py` — Core engine: topological sort (Kahn's algorithm), context builder, task executor (Ollama), feedback loops (max 2 iterations), result assembler, YAML template loader, variable substitution, background runner via `asyncio.create_task()`
- `apps/api/workers/pipeline_monitor.py` — 5-second poll loop: detects stale pipelines, broadcasts Redis pub/sub updates
- `apps/api/workers/__init__.py` — Package init
- `apps/api/routers/pipelines.py` — REST CRUD + WebSocket (`/ws/pipelines/{id}`) + pipeline template endpoints
- `apps/api/routers/tasks.py` — Task list, detail, retry endpoints
- `templates/pipelines/research_and_write.yaml` — Sample 3-step pipeline template (researcher → analyst → writer)
- `apps/dashboard/app/pipelines/page.tsx` — Pipeline list with status tabs, stats strip, create modal
- `apps/dashboard/app/pipelines/[id]/page.tsx` — Pipeline detail with DAG visualization, task panel, assembled result viewer
- `tests/unit/test_pipeline_engine.py` — 20 unit tests (all passing)

### Files Modified
- `apps/api/main.py` — Registered pipeline/task routers, wired pipeline monitor startup/shutdown
- `apps/dashboard/lib/types.ts` — Added pipeline/task TypeScript types
- `apps/dashboard/lib/api.ts` — Added `getWsUrl()` helper for WebSocket connections

### Architecture Decisions
- **Async background execution**: Pipelines run via `asyncio.create_task()` with a dedicated DB session (`AsyncSessionLocal`), keeping the HTTP response fast
- **Topological sort**: Kahn's algorithm — tasks in the same "level" execute in parallel via `asyncio.gather()`
- **Feedback loops**: Feedback tasks (is_feedback=True) are linked via `feedback_for` UUID; the engine applies up to `_MAX_FEEDBACK_ITERATIONS=2` revisions and updates the primary task's result
- **Result assembly**: For multi-task pipelines, calls Ollama with all task outputs to produce a coherent final document; single-task pipelines skip the assembly LLM call
- **WebSocket broadcasting**: Pipeline status events published to `pipeline:{id}:updates` Redis channel; `/ws/pipelines/{id}` endpoint subscribes and forwards to the browser
- **Pipeline monitor**: Separate background loop detects pipelines that ran too long (>30 min) without activity and marks them failed

