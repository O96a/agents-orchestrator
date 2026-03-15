# Phase 4 — Intelligent Orchestrator

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 4

**Goal:** The AI brain — Ollama-powered orchestrator that converses with admin, guides deployment, decomposes tasks, manages sessions.

**Blocks:** P5, P6

---

## Tasks

- [ ] **4.1** Ollama client: `httpx`-based async client for Ollama cloud API — chat completions, model list, streaming
- [ ] **4.2** Orchestrator service: `services/orchestrator.py` — main `chat()` method implementing the conversational flow
- [ ] **4.3** Intent classification: parse admin messages into intents — deploy, task, query, manage, settings
- [ ] **4.4** Deployment flow: template selection → architecture mode → resource check → recommendation → confirmation → spawn (Section 5.2)
- [ ] **4.5** Task decomposition: prompt → Ollama meta-prompt → structured JSON pipeline plan → validation (no cycles, valid roles)
- [ ] **4.6** Agent selection: match task roles to available running agents. If no match, suggest spawning appropriate template
- [ ] **4.7** Model fallback: primary model fails → retry with fallback model → log which model succeeded
- [ ] **4.8** Session management: Redis-backed sessions with 24h TTL. PostgreSQL for long-term session history (`orchestrator_sessions` table)
- [ ] **4.9** Context awareness: orchestrator remembers in-session context ("You deployed 3 Claude Code agents earlier")
- [ ] **4.10** Orchestrator router: `routers/orchestrator.py` — `POST /orchestrator/chat`, session CRUD, `GET /orchestrator/recommendations`
- [ ] **4.11** WebSocket streaming: `/ws/orchestrator` — streams orchestrator responses token-by-token for typing effect
- [ ] **4.12** Dashboard: OrchestratorPanel component — slide-over chat with markdown rendering, session selector, quick actions
- [ ] **4.13** Dashboard: `useOrchestrator` hook + Zustand store for chat state
- [ ] **4.14** Dashboard: typing indicator, scrollback, "New Session" button
- [ ] **4.15** Unit tests: intent classification, deployment flow, task decomposition, session persistence

---

## Milestone

Admin opens orchestrator panel → Types "Deploy 2 researcher agents in collaborative mode" → Orchestrator checks resources → Recommends deployment → Admin confirms → Agents spawn → Orchestrator acknowledges with container details.

---

## Validation Checklist

- [ ] Orchestrator responds conversationally to deployment requests
- [ ] Resource check is performed before every deployment recommendation
- [ ] Task decomposition produces valid pipeline plans
- [ ] Session history persists across page refreshes
- [ ] Streaming responses render with typing effect
- [ ] Model fallback works when primary Ollama model is unavailable
