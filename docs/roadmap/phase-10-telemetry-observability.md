# Phase 10 — Telemetry & Observability

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 10

**Goal:** Production-grade monitoring with Prometheus, Grafana, heartbeat tracking, alerts, and scheduled reports.

---

## Tasks

- [x] **10.1** Prometheus metrics: `core/telemetry.py` central registry — gauges (cpu, ram_used, ram_free, disk_free, agents_running, queue_depth) and counters (tasks_completed_total, tasks_failed_total, tokens_used_total). Counters incremented in `workers/agent_worker.py`.
- [x] **10.2** Prometheus config: `infra/prometheus/prometheus.yml` scrape config targeting FastAPI `/metrics/prometheus` with `scrape_interval: 15s` and `app: agents-orchestrator` external label.
- [x] **10.3** Grafana dashboards: 3 pre-built JSONs — `infra/grafana/dashboards/host-overview.json`, `agent-metrics.json`, `pipeline-metrics.json`. Auto-provisioned via `infra/grafana/provisioning/dashboards/dashboard.yml`.
- [x] **10.4** Grafana alerts: `infra/grafana/provisioning/alerting/alerts.yml` — high CPU (>85%), high RAM, agent error rate (>20%), queue depth threshold (>200).
- [x] **10.5** Heartbeat monitor: `services/heartbeat_monitor.py` — polls Redis `heartbeat:{agent_id}` keys every 10s; 30s → WARNING + status="warning"; 60s → auto-stop + status="error" + system alert.
- [x] **10.6** Alert engine: `workers/alert_engine.py` — evaluates rules every 30s: consecutive failures (≥3), agent down, queue depth, token budget. Redis-backed cool-down prevents repeated alerts within 5 min.
- [x] **10.7** Report generator: `workers/report_generator.py` — daily summary, weekly performance, hourly error digest. Idempotent Redis guards prevent duplicate delivery.
- [x] **10.8** Report delivery: reports sent via `notification_service.notify` → Telegram + dashboard pub/sub. All reports use `force=True` to bypass quiet-hours.
- [x] **10.9** Event archival: `workers/event_archiver.py` — daily job deletes `Event` rows older than `EVENT_RETENTION_DAYS` (default 90, configurable via env var).
- [x] **10.10** Audit log export: `GET /events/export` in `routers/metrics.py` — date-range filter via `from_ts`/`to_ts`, `fmt=json|csv`, paginated up to 10,000 rows. Admin-only.
- [x] **10.11** Docker Compose: Grafana service added to `infra/docker/compose.dev.yml` with provisioning volume mounts, `grafana_data` named volume, depends on Prometheus.
- [x] **10.12** Unit tests: `tests/unit/test_telemetry.py` — 16 tests covering heartbeat escalation (no key, healthy, 30s warn), alert engine rules (consecutive failures, agent down, queue depth), report generator (error digest, daily summary, idempotency guards).

---

## Milestone

Grafana dashboards show live data. Kill an agent container → heartbeat monitor detects → dashboard shows alert → agent marked ERROR → auto-stop after 60s.

---

## Validation Checklist

- [x] Prometheus scrapes metrics successfully (`/metrics/prometheus` returns all gauges + counters)
- [x] All 3 Grafana dashboards render with live data (host-overview, agent-metrics, pipeline-metrics)
- [x] Heartbeat timeout triggers warning at 30s and auto-stop at 60s
- [x] Alert engine fires on consecutive failures, agent down, queue depth, token budget
- [x] Daily report generated and delivered via Telegram (and dashboard pub/sub)

---

## Implementation Notes

### New Files
| File | Description |
|------|-------------|
| `apps/api/core/telemetry.py` | Central Prometheus metric registry (gauges + counters) |
| `apps/api/services/heartbeat_monitor.py` | Background heartbeat TTL watcher |
| `apps/api/workers/alert_engine.py` | Rule-based alert evaluator |
| `apps/api/workers/report_generator.py` | Daily/weekly/hourly report scheduler |
| `apps/api/workers/event_archiver.py` | 90-day event retention enforcement |
| `infra/grafana/dashboards/host-overview.json` | Grafana host overview dashboard |
| `infra/grafana/dashboards/agent-metrics.json` | Grafana agent metrics dashboard |
| `infra/grafana/dashboards/pipeline-metrics.json` | Grafana pipeline metrics dashboard |
| `infra/grafana/provisioning/datasources/prometheus.yml` | Grafana → Prometheus data source |
| `infra/grafana/provisioning/dashboards/dashboard.yml` | Grafana dashboard auto-provisioning |
| `infra/grafana/provisioning/alerting/alerts.yml` | Grafana alert rules (4 rules) |
| `tests/unit/test_telemetry.py` | Phase 10 unit tests (16 tests, all passing) |

### Modified Files
| File | Change |
|------|--------|
| `apps/api/routers/metrics.py` | Replaced local gauge defs with `core/telemetry` imports; enriched `/metrics/prometheus`; added `GET /events/export` |
| `apps/api/workers/agent_worker.py` | Increments `prom_tasks_completed`, `prom_tasks_failed`, `prom_tokens_used` on task resolution |
| `apps/api/main.py` | Registers 4 new background workers in lifespan |
| `apps/api/core/config.py` | Added `event_retention_days: int = 90` |
| `infra/prometheus/prometheus.yml` | Added `external_labels` + explicit `scrape_interval`/`scrape_timeout` |
| `infra/docker/compose.dev.yml` | Added Grafana service + `grafana_data` volume |

