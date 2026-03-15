# Phase 7 — Agent Communication Bus

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 7

**Goal:** Redis-backed task queue enabling agents to process tasks, share context, and communicate in collaborative mode.

**Blocks:** P8

---

## Tasks

- [x] **7.1** Task queue: `services/task_queue.py` — Redis Streams-based queue. Producers enqueue tasks, consumers pull by agent role
- [x] **7.2** Agent worker: `workers/agent_worker.py` — polls tasks from Redis queue, executes inside agent Docker container via `docker exec`, records metrics
- [x] **7.3** Worker pool: manage concurrent agent workers. Respect `MAX_CONCURRENT_AGENTS` limit
- [x] **7.4** Context builder: inject dependency results, feedback, agent memory, and conversation history into task prompt
- [x] **7.5** Rate limiter: token-bucket per agent to prevent API overload (configurable rate from template)
- [x] **7.6** Inter-agent messaging (collaborative mode): agents on shared bridge can send/receive messages via Redis pub/sub channels
- [x] **7.7** Agent-to-orchestrator reporting: agents send status updates (task started, progress, completed, failed) via Redis
- [x] **7.8** Dead letter queue: tasks that fail after max_attempts go to DLQ for admin review
- [x] **7.9** Metric recording: `agent_metrics` table — duration, tokens, model used, success/failure per task
- [x] **7.10** Unit tests: queue operations, worker execution, rate limiting, inter-agent messaging

---

## Implementation Notes

### Files Introduced
| File | Purpose |
|------|---------|
| `apps/api/services/task_queue.py` | Redis Streams producer/consumer, token-bucket rate limiter, DLQ |
| `apps/api/services/agent_bus.py` | Inter-agent pub/sub messaging, agent-to-orchestrator status reporting |
| `apps/api/workers/agent_worker.py` | `AgentWorker` loop, `WorkerPool` reconciler, context builder, docker exec, metric recording |
| `tests/unit/test_agent_bus.py` | 34 unit tests covering all Phase 7 components |

### Config additions (`core/config.py`)
| Key | Default | Description |
|-----|---------|-------------|
| `redis_task_stream` | `tasks:stream` | Base stream name (per-role: `tasks:stream:{role}`) |
| `redis_dlq_stream` | `tasks:dlq` | Dead letter queue stream |
| `redis_agent_status_channel` | `agent:status` | Shared orchestrator event channel |
| `max_concurrent_agent_workers` | `5` | Cap on simultaneous worker loops |
| `agent_rate_limit_rpm` | `60` | Default token-bucket RPM per agent |

### Redis key schema (Phase 7)
| Key pattern | Type | Purpose |
|-------------|------|---------|
| `tasks:stream:{role}` | Stream | Per-role task queue (XREADGROUP consumer group `workers`) |
| `tasks:dlq` | Stream | Dead letter queue |
| `rate:{agent_id}` | Hash (`tokens`, `last_refill`) | Token-bucket state (120s TTL) |
| `agent:msg:{agent_id}` | Pub/sub channel | Point-to-point inter-agent messages |
| `agent:status` | Pub/sub channel | Agent lifecycle events to orchestrator |

### Architecture decisions
- **Per-role streams** — each role (template name) has its own Redis Stream, eliminating cross-role competition and simplifying consumer group management.
- **Token-bucket via Lua** — atomic Lua script ensures rate limiting is race-condition-free even with multiple concurrent workers.
- **WorkerPool reconciliation** — a lightweight 10-second polling loop keeps the worker set in sync with the DB without requiring an external process manager.
- **Graceful DLQ** — on failure the message is ACKed from the pending-entries list and either re-enqueued (retries remain) or written to `tasks:dlq` (exhausted), so the stream never accumulates stale PEL entries.

---

## Milestone

Orchestrator dispatches a multi-agent pipeline → Agent workers pull tasks from Redis queue → Execute in Docker containers → Results flow back through the bus → Context from completed tasks feeds into subsequent tasks.

---

## Validation Checklist

- [x] Tasks queued in Redis and picked up by appropriate agent workers
- [x] Worker respects concurrency limits
- [x] Context builder correctly injects predecessor results
- [x] Rate limiter prevents API overload
- [x] Dead letter queue captures permanently failed tasks
- [x] Collaborative agents can exchange messages via Redis
