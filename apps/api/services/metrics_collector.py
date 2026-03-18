"""
services/metrics_collector.py — 1-second psutil + Docker container metrics with Redis publish.
Phase 3, Tasks 3.1, 3.2, 3.3, 3.10
"""

import asyncio
import logging
import time
from datetime import datetime, timezone

import psutil

from core.config import settings
from core.database import AsyncSessionLocal, engine as db_engine
from core.docker_client import get_docker
from core.redis_client import get_redis
from core.telemetry import update_pool_metrics
from models.metric import MetricAggregate
from schemas.metrics import (
    AgentMetricFrame,
    CpuMetric,
    DiskMetric,
    MemoryMetric,
    MetricFrame,
    NetworkMetric,
    ServerMetric,
)

logger = logging.getLogger(__name__)

_task: asyncio.Task | None = None
_running: bool = False

# Track previous I/O counters for delta rates
_prev_net = None
_prev_disk_io = None
_prev_ts: float | None = None

# 1-minute bucket accumulation
_bucket_samples: list[MetricFrame] = []
_bucket_start: float = 0.0


# ── Server metrics (Task 3.1) ─────────────────────────────────────────────────


def _collect_server_metrics(agents_running: int) -> ServerMetric:
    """Collect host-level metrics using psutil. Uses deltas for I/O rates."""
    global _prev_net, _prev_disk_io, _prev_ts

    now = time.time()
    dt = now - (_prev_ts or now - 1.0)

    cpu_total = psutil.cpu_percent(interval=None)
    cpu_cores: list[float] = psutil.cpu_percent(interval=None, percpu=True) or [cpu_total]

    vm = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage("/")
    disk_io = psutil.disk_io_counters()
    net_io = psutil.net_io_counters()

    # Delta-based MB/s rates
    read_mbs = write_mbs = sent_mbs = recv_mbs = 0.0
    if dt > 0:
        if _prev_disk_io and disk_io:
            read_mbs = (disk_io.read_bytes - _prev_disk_io.read_bytes) / dt / 1_048_576
            write_mbs = (disk_io.write_bytes - _prev_disk_io.write_bytes) / dt / 1_048_576
        if _prev_net and net_io:
            sent_mbs = (net_io.bytes_sent - _prev_net.bytes_sent) / dt / 1_048_576
            recv_mbs = (net_io.bytes_recv - _prev_net.bytes_recv) / dt / 1_048_576

    _prev_net = net_io
    _prev_disk_io = disk_io
    _prev_ts = now

    return ServerMetric(
        cpu=CpuMetric(total=cpu_total, cores=cpu_cores),
        memory=MemoryMetric(
            total_gb=round(vm.total / 1_073_741_824, 2),
            used_gb=round(vm.used / 1_073_741_824, 2),
            free_gb=round(vm.available / 1_073_741_824, 2),
            swap_pct=round(swap.percent, 1),
        ),
        disk=DiskMetric(
            total_gb=round(disk.total / 1_073_741_824, 2),
            used_gb=round(disk.used / 1_073_741_824, 2),
            free_gb=round(disk.free / 1_073_741_824, 2),
            read_mbs=round(max(read_mbs, 0.0), 2),
            write_mbs=round(max(write_mbs, 0.0), 2),
        ),
        network=NetworkMetric(
            sent_mbs=round(max(sent_mbs, 0.0), 2),
            recv_mbs=round(max(recv_mbs, 0.0), 2),
            errors=0,
        ),
        agents_running=agents_running,
        agents_max=settings.guard_max_agents,
    )


# ── Docker container stats (Task 3.2) ─────────────────────────────────────────


def _parse_docker_stats(container, stats: dict) -> AgentMetricFrame:
    """Parse a Docker stats dict into an AgentMetricFrame."""
    labels = container.labels or {}

    # CPU %
    cpu_usage = stats.get("cpu_stats", {}).get("cpu_usage", {})
    precpu_usage = stats.get("precpu_stats", {}).get("cpu_usage", {})
    cpu_delta = cpu_usage.get("total_usage", 0) - precpu_usage.get("total_usage", 0)
    system_delta = stats.get("cpu_stats", {}).get("system_cpu_usage", 0) - stats.get(
        "precpu_stats", {}
    ).get("system_cpu_usage", 0)
    num_cpus = stats.get("cpu_stats", {}).get("online_cpus") or len(
        cpu_usage.get("percpu_usage", [1])
    )
    cpu_pct = (cpu_delta / system_delta * num_cpus * 100.0) if system_delta > 0 else 0.0

    # Memory
    mem_stats = stats.get("memory_stats", {})
    mem_mb = mem_stats.get("usage", 0) / 1_048_576
    mem_limit_mb = max(mem_stats.get("limit", 1), 1) / 1_048_576

    # Network (cumulative totals in kB)
    net_in_kb = net_out_kb = 0.0
    for iface in stats.get("networks", {}).values():
        net_in_kb += iface.get("rx_bytes", 0) / 1024
        net_out_kb += iface.get("tx_bytes", 0) / 1024

    # Uptime
    started_str = container.attrs.get("State", {}).get("StartedAt", "")
    uptime_s = 0
    if started_str:
        try:
            started = datetime.fromisoformat(started_str.replace("Z", "+00:00"))
            uptime_s = max(0, int((datetime.now(timezone.utc) - started).total_seconds()))
        except Exception:
            pass

    return AgentMetricFrame(
        id=labels.get("agents-orchestrator.agent-id", container.id[:12]),
        name=labels.get("agents-orchestrator.agent-name", container.name),
        template=labels.get("agents-orchestrator.template", "unknown"),
        status="running",
        mode=labels.get("agents-orchestrator.mode", "isolated"),
        cpu_pct=round(max(cpu_pct, 0.0), 2),
        mem_mb=round(mem_mb, 1),
        mem_limit_mb=round(mem_limit_mb, 1),
        net_in_kbs=round(net_in_kb, 1),
        net_out_kbs=round(net_out_kb, 1),
        last_heartbeat=None,
        uptime_seconds=uptime_s,
        task_count=0,
        current_task=None,
    )


async def _collect_docker_agent_metrics() -> list[AgentMetricFrame]:
    """Collect per-container stats for all agents-orchestrator agent containers (Task 3.2)."""
    try:
        client = get_docker()
        containers = client.containers.list(filters={"label": "agents-orchestrator.agent-id"})
    except Exception as exc:
        logger.debug("Docker container list failed: %s", exc)
        return []

    async def _stat_one(container):
        try:
            # Skip paused containers — stats() blocks indefinitely on them
            if container.status == "paused":
                return None
            stats = await asyncio.to_thread(container.stats, stream=False)
            return _parse_docker_stats(container, stats)
        except Exception as exc:
            logger.debug("Docker stats failed for %s: %s", container.name, exc)
            return None

    results = await asyncio.gather(*[_stat_one(c) for c in containers])
    return [r for r in results if r is not None]


# ── 1-minute aggregate persistence (Task 3.10) ────────────────────────────────


async def _store_aggregate(samples: list[MetricFrame]) -> None:
    """Average the 1-minute bucket and persist to PostgreSQL."""
    if not samples:
        return
    n = len(samples)
    last = samples[-1]
    aggregate = MetricAggregate(
        bucket_time=datetime.fromtimestamp(last.ts, tz=timezone.utc),
        cpu_avg_pct=round(sum(f.server.cpu.total for f in samples) / n, 2),
        ram_used_gb=round(sum(f.server.memory.used_gb for f in samples) / n, 2),
        disk_free_gb=round(last.server.disk.free_gb, 2),
        net_sent_mbs=round(sum(f.server.network.sent_mbs for f in samples) / n, 3),
        net_recv_mbs=round(sum(f.server.network.recv_mbs for f in samples) / n, 3),
        agents_running=round(sum(f.server.agents_running for f in samples) / n),
    )
    try:
        async with AsyncSessionLocal() as session:
            session.add(aggregate)
            await session.commit()
    except Exception as exc:
        logger.exception("Failed to store metric aggregate: %s", exc)


# ── Collection loop (Tasks 3.3, 3.10) ────────────────────────────────────────


async def _collector_loop() -> None:
    """Main 1-second collection and publish loop."""
    global _bucket_samples, _bucket_start

    # Warm up psutil CPU counters (first reading is always 0)
    psutil.cpu_percent(interval=None)
    psutil.cpu_percent(interval=None, percpu=True)
    await asyncio.sleep(0.1)

    _bucket_start = time.time()

    redis = await get_redis()

    while _running:
        loop_start = time.time()
        try:
            # Gather agent stats first (network I/O), then server
            agent_metrics = await _collect_docker_agent_metrics()
            server_metric = _collect_server_metrics(len(agent_metrics))

            frame = MetricFrame(
                ts=loop_start,
                server=server_metric,
                agents=agent_metrics,
            )

            # Publish to Redis metrics:live (Task 3.3)
            await redis.publish(settings.redis_metrics_channel, frame.model_dump_json())

            # Update DB pool Prometheus gauges (Issue #16)
            update_pool_metrics(db_engine)

            # Accumulate for 1-minute storage (Task 3.10)
            _bucket_samples.append(frame)
            if loop_start - _bucket_start >= 60.0:
                await _store_aggregate(_bucket_samples)
                _bucket_samples = []
                _bucket_start = loop_start

        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.exception("Metrics collector loop error: %s", exc)

        elapsed = time.time() - loop_start
        await asyncio.sleep(max(0.0, 1.0 - elapsed))


# ── Public API ────────────────────────────────────────────────────────────────


def start_collector() -> None:
    """Start the background metrics collection asyncio task."""
    global _task, _running
    _running = True
    loop = asyncio.get_event_loop()
    _task = loop.create_task(_collector_loop(), name="metrics-collector")
    logger.info("Metrics collector started")


async def stop_collector() -> None:
    """Cancel the background task and wait for it to finish."""
    global _task, _running
    _running = False
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    logger.info("Metrics collector stopped")
