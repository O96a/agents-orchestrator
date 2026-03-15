# Phase 3 — Resource Intelligence Layer

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 3

**Goal:** 1-second resolution telemetry for host and containers, spawn guard with hard-block rules, capacity analyzer, WebSocket metric streaming.

**Blocks:** P4, P5

**Status:** ✅ COMPLETE — 2026-03-15

---

## Tasks

- [x] **3.1** Metrics collector: `services/metrics_collector.py` — async loop using psutil every 1 second: CPU (total, per-core), RAM, disk, network
- [x] **3.2** Docker stats collector: parallel async loop streaming Docker stats for all agent containers every 1 second
- [x] **3.3** Redis publish: push combined metric frames (server + all agents) to Redis channel `metrics:live` every 1 second
- [x] **3.4** Metric frame schema: implement the JSON schema from Section 6.5
- [x] **3.5** Resource guard: `services/resource_guard.py` — pre-flight checks (RAM, CPU, disk, max agents, Ollama, Docker) against configurable thresholds
- [x] **3.6** Capacity analyzer: given current resources and a template, calculate max spawnable count with 30% headroom recommendation
- [x] **3.7** WebSocket endpoint: `routers/metrics.py` — `/ws/metrics` subscribes to Redis `metrics:live`, broadcasts to connected dashboard clients
- [x] **3.8** Per-agent WebSocket: `/ws/agents/{id}` — single agent heartbeat + log stream
- [x] **3.9** Server endpoints: `GET /server/resources`, `GET /server/capacity`, `GET /server/health`
- [x] **3.10** Metrics history: store 1-minute aggregates in PostgreSQL, `GET /metrics/history` with time range query
- [x] **3.11** Prometheus endpoint: `/metrics/prometheus` exposing key gauges and counters
- [x] **3.12** Dashboard: Server resource strip component (CpuGauge, MemoryBar, DiskIndicator, NetworkSparkline)
- [x] **3.13** Dashboard: CapacityBadge component showing headroom per template
- [x] **3.14** Dashboard: `useWebSocket` hook connecting to `/ws/metrics`, parsing frames, updating Zustand store
- [x] **3.15** Dashboard: `useServerMetrics` hook providing reactive server state
- [x] **3.16** Unit tests: metric collection, spawn guard thresholds, capacity calculations

---

## Milestone

Dashboard shows live server CPU/RAM/disk/network updating every second. Attempt to spawn more agents than resources allow → API returns 409 with detailed reason → Spawn button shows disabled state with explanation.

---

## Validation Checklist

- [x] Metric frames arrive via WebSocket at 1-second intervals
- [x] Server resource strip shows accurate real-time data
- [x] Spawn guard blocks when RAM, CPU, disk, or agent count threshold exceeded
- [x] `GET /server/capacity` returns correct max-spawnable per template
- [x] Prometheus endpoint returns scrapeable metrics
- [x] Metrics history stores and retrieves 1-minute aggregates

---

## Implementation Notes

### Files Created

**Backend (`apps/api/`)**
- `schemas/metrics.py` — Pydantic models: `MetricFrame`, `CpuMetric`, `MemoryMetric`, `DiskMetric`, `NetworkMetric`, `ServerMetric`, `AgentMetricFrame`, `ServerResourcesResponse`, `CapacityResponse`, `TemplateCapacity`, `MetricAggregateResponse`
- `models/metric.py` — `MetricAggregate` ORM (bucket_time, cpu_avg_pct, ram_used_gb, disk_free_gb, net_sent_mbs, net_recv_mbs, agents_running)
- `services/metrics_collector.py` — 1-second psutil + Docker stats async loop, Redis pub, 1-minute aggregate writer (`start_collector`, `stop_collector`)
- `services/resource_guard.py` — `pre_flight_check()` (6 guard conditions), `compute_capacity()` with 30% headroom, `_template_ram_mb()` parser
- `routers/metrics.py` — `GET /server/resources`, `GET /server/capacity`, `GET /server/health`, `GET /metrics/history`, `GET /metrics/prometheus`, `WS /ws/metrics`, `WS /ws/agents/{id}`
- `migrations/versions/0002_metric_aggregates.py` — Creates `metric_aggregates` table

**Updated (`apps/api/`)**
- `main.py` — Added `metrics_collector.start_collector()` on startup, `stop_collector()` on shutdown; included `metrics.router`
- `models/__init__.py` — Added `MetricAggregate` to imports and `__all__`
- `routers/agents.py` — `POST /agents` now calls `resource_guard.pre_flight_check()` and returns HTTP 409 with reason when blocked

**Frontend (`apps/dashboard/`)**
- `lib/types.ts` — Added `CpuMetric`, `MemoryMetric`, `DiskMetric`, `NetworkMetric`, `ServerMetric`, `AgentMetricFrame`, `MetricFrame`, `TemplateCapacity`, `CapacityResponse`, `MetricAggregateResponse`
- `hooks/useWebSocket.ts` — `useWebSocket()` hook + `useMetricsStore` Zustand store; auto-reconnects on disconnect
- `hooks/useServerMetrics.ts` — `useServerMetrics()`, `useAgentMetrics()`, `useLatestFrame()`, `useMetricsConnected()` selectors
- `app/metrics/page.tsx` — Full metrics dashboard: `CpuGauge`, `MemoryBar`, `DiskIndicator`, `NetworkSparkline`, `CapacityBadge`, agent table, 1-minute history table
- `app/page.tsx` — Updated homepage to embed live `ServerResourceStrip` with `useWebSocket` + mini resource bars

**Tests**
- `tests/unit/test_metrics.py` — 24 tests covering:
  - Metric frame schema parsing and serialization (`TestMetricFrameSchema` — 5 tests)
  - Server metrics collection and Docker stats parsing (`TestMetricsCollector` — 5 tests)
  - Resource guard blocking for RAM/CPU/disk/agent-count thresholds (`TestResourceGuard` — 5 tests)
  - Capacity analyzer headroom, agent-count cap, running-agent awareness (`TestCapacityAnalyzer` — 3 tests)
  - Server endpoint auth guards and Prometheus text output (`TestServerEndpoints` — 5 tests)
  - Spawn guard 409 integration test (`TestSpawnGuardIntegration` — 1 test)
- **Result: 77/77 tests pass (19 P1 + 34 P2 + 24 P3)**
