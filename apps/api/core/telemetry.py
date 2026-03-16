"""
core/telemetry.py — Central Prometheus metrics registry.
Phase 10, Task 10.1

All gauges and counters are defined here once.  Import the objects you need
from any module to set / increment them without risking duplicate-registration
errors.
"""

from prometheus_client import Counter, Gauge

# ── Host-level Gauges ────────────────────────────────────────────────────────

prom_cpu = Gauge("agentic_lab_cpu_pct", "Host CPU usage percent")
prom_ram_used_gb = Gauge("agentic_lab_ram_used_gb", "Host RAM used in GB")
prom_ram_free_gb = Gauge("agentic_lab_ram_free_gb", "Host RAM free in GB")
prom_disk_free_gb = Gauge("agentic_lab_disk_free_gb", "Host disk free in GB")
prom_net_sent_mbs = Gauge("agentic_lab_net_sent_mbs", "Network bytes sent MB/s")
prom_net_recv_mbs = Gauge("agentic_lab_net_recv_mbs", "Network bytes received MB/s")

# ── Agent Gauges ─────────────────────────────────────────────────────────────

prom_agents_running = Gauge("agentic_lab_agents_running", "Running agent containers count")
prom_queue_depth = Gauge("agentic_lab_queue_depth", "Pending tasks waiting in all role queues")

# ── Task / Token Counters ─────────────────────────────────────────────────────

prom_tasks_completed = Counter(
    "agentic_lab_tasks_completed_total",
    "Total number of tasks completed successfully",
)
prom_tasks_failed = Counter(
    "agentic_lab_tasks_failed_total",
    "Total number of tasks that failed or exhausted retries",
)
prom_tokens_used = Counter(
    "agentic_lab_tokens_used_total",
    "Total tokens consumed across all agent tasks (input + output)",
)
