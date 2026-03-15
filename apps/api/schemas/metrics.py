"""
schemas/metrics.py — Pydantic schemas for metric frames, server resources, and capacity.
Phase 3, Tasks 3.4, 3.9, 3.10
"""

from __future__ import annotations

from pydantic import BaseModel


# ── Metric Frame Sub-schemas (Task 3.4) ───────────────────────────────────────


class CpuMetric(BaseModel):
    total: float
    cores: list[float]


class MemoryMetric(BaseModel):
    total_gb: float
    used_gb: float
    free_gb: float
    swap_pct: float


class DiskMetric(BaseModel):
    total_gb: float
    used_gb: float
    free_gb: float
    read_mbs: float
    write_mbs: float


class NetworkMetric(BaseModel):
    sent_mbs: float
    recv_mbs: float
    errors: int


class ServerMetric(BaseModel):
    cpu: CpuMetric
    memory: MemoryMetric
    disk: DiskMetric
    network: NetworkMetric
    agents_running: int
    agents_max: int


class AgentMetricFrame(BaseModel):
    id: str
    name: str
    template: str
    status: str
    mode: str
    cpu_pct: float
    mem_mb: float
    mem_limit_mb: float
    net_in_kbs: float
    net_out_kbs: float
    last_heartbeat: float | None
    uptime_seconds: int
    task_count: int
    current_task: str | None = None


class MetricFrame(BaseModel):
    """Full 1-second metric frame pushed to Redis metrics:live and streamed over WebSocket."""

    type: str = "metric_frame"
    ts: float
    server: ServerMetric
    agents: list[AgentMetricFrame]


# ── Server Resources (Task 3.9) ───────────────────────────────────────────────


class ServerResourcesResponse(BaseModel):
    cpu_total_pct: float
    cpu_per_core: list[float]
    ram_total_gb: float
    ram_used_gb: float
    ram_free_gb: float
    swap_pct: float
    disk_total_gb: float
    disk_used_gb: float
    disk_free_gb: float
    disk_read_mbs: float
    disk_write_mbs: float
    net_sent_mbs: float
    net_recv_mbs: float
    agents_running: int
    agents_max: int


# ── Capacity (Tasks 3.6, 3.9) ─────────────────────────────────────────────────


class TemplateCapacity(BaseModel):
    max_spawnable: int
    recommended: int
    reason: str


class CapacityResponse(BaseModel):
    server: dict
    running_agents: int
    max_agents: int
    recommendations: dict[str, TemplateCapacity]


# ── Metrics History (Task 3.10) ───────────────────────────────────────────────


class MetricAggregateResponse(BaseModel):
    id: str
    bucket_time: str
    cpu_avg_pct: float
    ram_used_gb: float
    disk_free_gb: float
    net_sent_mbs: float
    net_recv_mbs: float
    agents_running: int

    model_config = {"from_attributes": True}
