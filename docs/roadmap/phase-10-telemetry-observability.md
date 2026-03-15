# Phase 10 — Telemetry & Observability

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 10

**Goal:** Production-grade monitoring with Prometheus, Grafana, heartbeat tracking, alerts, and scheduled reports.

---

## Tasks

- [ ] **10.1** Prometheus metrics: `prometheus-client` exposing gauges (cpu, ram, agent count, queue depth) and counters (tasks completed, failed, tokens used)
- [ ] **10.2** Prometheus config: `infra/prometheus/prometheus.yml` scrape config targeting FastAPI `/metrics/prometheus`
- [ ] **10.3** Grafana dashboards: 3 pre-built JSONs — host overview, agent metrics, pipeline metrics
- [ ] **10.4** Grafana alerts: high CPU, high RAM, agent error rate, queue depth threshold
- [ ] **10.5** Heartbeat monitor: `services/heartbeat_monitor.py` — tracks Redis TTL keys per agent (Section 6.6): 30s warning, 60s auto-stop
- [ ] **10.6** Alert engine: `workers/alert_engine.py` — evaluates rules: consecutive failures, agent down, queue depth, token budget
- [ ] **10.7** Report generator: `workers/report_generator.py` — daily summary, weekly performance, error digest
- [ ] **10.8** Report delivery: send reports via configured channels (Telegram, email)
- [ ] **10.9** Event archival: auto-delete events older than 90 days (configurable)
- [ ] **10.10** Audit log export: `GET /events/export` with date range, CSV/JSON format
- [ ] **10.11** Docker Compose: add Grafana service to `compose.dev.yml` and `compose.prod.yml`
- [ ] **10.12** Unit tests: heartbeat escalation, alert rules, report generation

---

## Milestone

Grafana dashboards show live data. Kill an agent container → heartbeat monitor detects → dashboard shows alert → agent marked ERROR → auto-stop after 60s.

---

## Validation Checklist

- [ ] Prometheus scrapes metrics successfully
- [ ] All 3 Grafana dashboards render with live data
- [ ] Heartbeat timeout triggers warning at 30s and auto-stop at 60s
- [ ] Alert engine fires on consecutive failures
- [ ] Daily report generated and delivered via Telegram
