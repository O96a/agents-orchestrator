# Phase 7 — Agent Communication Bus

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 7

**Goal:** Redis-backed task queue enabling agents to process tasks, share context, and communicate in collaborative mode.

**Blocks:** P8

---

## Tasks

- [ ] **7.1** Task queue: `services/task_queue.py` — Redis Streams-based queue. Producers enqueue tasks, consumers pull by agent role
- [ ] **7.2** Agent worker: `workers/agent_worker.py` — polls tasks from Redis queue, executes inside agent Docker container via `docker exec`, records metrics
- [ ] **7.3** Worker pool: manage concurrent agent workers. Respect `MAX_CONCURRENT_AGENTS` limit
- [ ] **7.4** Context builder: inject dependency results, feedback, agent memory, and conversation history into task prompt
- [ ] **7.5** Rate limiter: token-bucket per agent to prevent API overload (configurable rate from template)
- [ ] **7.6** Inter-agent messaging (collaborative mode): agents on shared bridge can send/receive messages via Redis pub/sub channels
- [ ] **7.7** Agent-to-orchestrator reporting: agents send status updates (task started, progress, completed, failed) via Redis
- [ ] **7.8** Dead letter queue: tasks that fail after max_attempts go to DLQ for admin review
- [ ] **7.9** Metric recording: `agent_metrics` table — duration, tokens, model used, success/failure per task
- [ ] **7.10** Unit tests: queue operations, worker execution, rate limiting, inter-agent messaging

---

## Milestone

Orchestrator dispatches a multi-agent pipeline → Agent workers pull tasks from Redis queue → Execute in Docker containers → Results flow back through the bus → Context from completed tasks feeds into subsequent tasks.

---

## Validation Checklist

- [ ] Tasks queued in Redis and picked up by appropriate agent workers
- [ ] Worker respects concurrency limits
- [ ] Context builder correctly injects predecessor results
- [ ] Rate limiter prevents API overload
- [ ] Dead letter queue captures permanently failed tasks
- [ ] Collaborative agents can exchange messages via Redis
