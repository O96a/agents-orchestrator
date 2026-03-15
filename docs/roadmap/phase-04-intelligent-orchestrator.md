# Phase 4 — Intelligent Orchestrator

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 4

**Goal:** The AI brain — Ollama-powered orchestrator that converses with admin, guides deployment, decomposes tasks, manages sessions.

**Blocks:** P5, P6

**Status:** ✅ COMPLETE — 2026-03-15

---

## Tasks

- [x] **4.1** Ollama client: `httpx`-based async client for Ollama cloud API — chat completions, model list, streaming
- [x] **4.2** Orchestrator service: `services/orchestrator.py` — main `chat()` method implementing the conversational flow
- [x] **4.3** Intent classification: parse admin messages into intents — deploy, task, query, manage, settings
- [x] **4.4** Deployment flow: template selection → architecture mode → resource check → recommendation → confirmation → spawn (Section 5.2)
- [x] **4.5** Task decomposition: prompt → Ollama meta-prompt → structured JSON pipeline plan → validation (no cycles, valid roles)
- [x] **4.6** Agent selection: match task roles to available running agents. If no match, suggest spawning appropriate template
- [x] **4.7** Model fallback: primary model fails → retry with fallback model → log which model succeeded
- [x] **4.8** Session management: Redis-backed sessions with 24h TTL. PostgreSQL for long-term session history (`orchestrator_sessions` table)
- [x] **4.9** Context awareness: orchestrator remembers in-session context ("You deployed 3 Claude Code agents earlier")
- [x] **4.10** Orchestrator router: `routers/orchestrator.py` — `POST /orchestrator/chat`, session CRUD, `GET /orchestrator/recommendations`
- [x] **4.11** WebSocket streaming: `/ws/orchestrator` — streams orchestrator responses token-by-token for typing effect
- [x] **4.12** Dashboard: OrchestratorPanel component — slide-over chat with markdown rendering, session selector, quick actions
- [x] **4.13** Dashboard: `useOrchestrator` hook + Zustand store for chat state
- [x] **4.14** Dashboard: typing indicator, scrollback, "New Session" button
- [x] **4.15** Unit tests: intent classification, deployment flow, task decomposition, session persistence

---

## Milestone

Admin opens orchestrator panel → Types "Deploy 2 researcher agents in collaborative mode" → Orchestrator checks resources → Recommends deployment → Admin confirms → Agents spawn → Orchestrator acknowledges with container details.

---

## Validation Checklist

- [x] Orchestrator responds conversationally to deployment requests
- [x] Resource check is performed before every deployment recommendation
- [x] Task decomposition produces valid pipeline plans
- [x] Session history persists across page refreshes
- [x] Streaming responses render with typing effect
- [x] Model fallback works when primary Ollama model is unavailable

---

## Implementation Notes

### Files Created

**Backend (`apps/api/`)**
- `services/ollama_client.py` — async httpx client: `chat()`, `stream_chat()`, `list_models()`, `chat_with_fallback()`, `stream_chat_with_fallback()` (Task 4.1, 4.7)
- `services/orchestrator.py` — main orchestrator: `chat()` entrypoint, `classify_intent()`, `decompose_task()`, `_validate_pipeline()`, `select_agents_for_roles()`, `_build_context_summary()`, `create/get/list/delete_session()`, `_load/save_session_to_redis()`, deployment flow + task + query handlers (Tasks 4.2–4.9)
- `schemas/orchestrator.py` — Pydantic models: `IntentType`, `Intent`, `ChatMessage`, `PipelineStep`, `TaskPlan`, `OrchestratorChatRequest`, `OrchestratorChatResponse`, `SessionResponse`, `SessionDetailResponse`, `RecommendationResponse`
- `routers/orchestrator.py` — `POST /orchestrator/chat`, `GET /orchestrator/sessions`, `GET /orchestrator/sessions/{id}`, `DELETE /orchestrator/sessions/{id}`, `GET /orchestrator/recommendations`, `WS /ws/orchestrator` (Tasks 4.10, 4.11)
- `migrations/versions/0003_orchestrator_sessions.py` — Creates `orchestrator_sessions` and `agent_metrics` tables

**Updated (`apps/api/`)**
- `core/config.py` — Added `ollama_api_key` setting for Ollama cloud authentication
- `main.py` — Included `orchestrator.router`; added `ollama_client.close_client()` to shutdown lifespan

**Frontend (`apps/dashboard/`)**
- `lib/types.ts` — Added `IntentType`, `ChatMessage`, `OrchestratorIntent`, `OrchestratorChatResponse`, `OrchestratorSessionSummary`, `OrchestratorSessionDetail`, `RecommendationResponse`, `WsTokenEvent`, `WsDoneEvent`, `WsErrorEvent`, `WsOrchestratorEvent`
- `hooks/useOrchestrator.ts` — `useOrchestratorStore` Zustand store + `useOrchestrator()` hook: WebSocket streaming, REST chat fallback, session CRUD (`newSession`, `switchSession`, `deleteSession`, `refreshSessions`) (Tasks 4.13, 4.14)
- `app/orchestrator/page.tsx` — Full orchestrator chat UI: `MessageBubble`, `TypingIndicator`, `SessionItem`, markdown rendering, auto-scroll, typing-effect cursor, session sidebar, quick-action suggestions (Task 4.12, 4.14)
- `app/page.tsx` — Added Orchestrator card to dashboard grid; Phase 4 status banner

**Tests**
- `tests/unit/test_orchestrator.py` — 30 tests covering:
  - Intent classification — keyword and LLM-fallback paths (`TestIntentClassification` — 8 tests)
  - Deployment flow — no-template, unknown-template, resource-blocked, successful recommendation (`TestDeploymentFlow` — 4 tests)
  - Task decomposition — valid plan parse, cycle detection, unknown dependency, no-JSON LLM response (`TestTaskDecomposition` — 4 tests)
  - Session persistence — Redis seed on create, cache hit/miss, delete cleans Redis, non-existent returns false (`TestSessionPersistence` — 5 tests)
  - Model fallback — primary success, primary fail triggers fallback, both fail raises (`TestModelFallback` — 3 tests)
  - Agent selection — matching and no-match cases (`TestAgentSelection` — 2 tests)
  - Context awareness — empty, deployed agents, pending deploy, last pipeline (`TestContextAwareness` — 4 tests)
- **Result: 107/107 tests pass (19 P1 + 34 P2 + 24 P3 + 30 P4)**
