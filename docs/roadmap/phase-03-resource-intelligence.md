# Phase 3 — Resource Intelligence Layer

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 3

**Goal:** 1-second resolution telemetry for host and containers, spawn guard with hard-block rules, capacity analyzer, WebSocket metric streaming.

**Blocks:** P4, P5

---

## Tasks

- [ ] **3.1** Metrics collector: `services/metrics_collector.py` — async loop using psutil every 1 second: CPU (total, per-core), RAM, disk, network
- [ ] **3.2** Docker stats collector: parallel async loop streaming Docker stats for all agent containers every 1 second
- [ ] **3.3** Redis publish: push combined metric frames (server + all agents) to Redis channel `metrics:live` every 1 second
- [ ] **3.4** Metric frame schema: implement the JSON schema from Section 6.5
- [ ] **3.5** Resource guard: `services/resource_guard.py` — pre-flight checks (RAM, CPU, disk, max agents, Ollama, Docker) against configurable thresholds
- [ ] **3.6** Capacity analyzer: given current resources and a template, calculate max spawnable count with 30% headroom recommendation
- [ ] **3.7** WebSocket endpoint: `routers/metrics.py` — `/ws/metrics` subscribes to Redis `metrics:live`, broadcasts to connected dashboard clients
- [ ] **3.8** Per-agent WebSocket: `/ws/agents/{id}` — single agent heartbeat + log stream
- [ ] **3.9** Server endpoints: `GET /server/resources`, `GET /server/capacity`, `GET /server/health`
- [ ] **3.10** Metrics history: store 1-minute aggregates in PostgreSQL, `GET /metrics/history` with time range query
- [ ] **3.11** Prometheus endpoint: `/metrics/prometheus` exposing key gauges and counters
- [ ] **3.12** Dashboard: Server resource strip component (CpuGauge, MemoryBar, DiskIndicator, NetworkSparkline)
- [ ] **3.13** Dashboard: CapacityBadge component showing headroom per template
- [ ] **3.14** Dashboard: `useWebSocket` hook connecting to `/ws/metrics`, parsing frames, updating Zustand store
- [ ] **3.15** Dashboard: `useServerMetrics` hook providing reactive server state
- [ ] **3.16** Unit tests: metric collection, spawn guard thresholds, capacity calculations

---

## Milestone

Dashboard shows live server CPU/RAM/disk/network updating every second. Attempt to spawn more agents than resources allow → API returns 409 with detailed reason → Spawn button shows disabled state with explanation.

---

## Validation Checklist

- [ ] Metric frames arrive via WebSocket at 1-second intervals
- [ ] Server resource strip shows accurate real-time data
- [ ] Spawn guard blocks when RAM, CPU, disk, or agent count threshold exceeded
- [ ] `GET /server/capacity` returns correct max-spawnable per template
- [ ] Prometheus endpoint returns scrapeable metrics
- [ ] Metrics history stores and retrieves 1-minute aggregates
