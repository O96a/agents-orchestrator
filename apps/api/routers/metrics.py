"""
routers/metrics.py — Server metrics REST endpoints, Prometheus scrape, and WebSocket streams.
Phase 3, Tasks 3.7, 3.8, 3.9, 3.10, 3.11
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Annotated

import psutil
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.responses import PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import get_db
from core.dependencies import get_current_user, require_admin
from core.docker_client import get_docker
from core.redis_client import get_redis
from core.security import decode_access_token
from models.metric import MetricAggregate
from schemas.metrics import (
    CapacityResponse,
    MetricAggregateResponse,
    ServerResourcesResponse,
)
from services import resource_guard, template_registry

logger = logging.getLogger(__name__)
router = APIRouter(tags=["metrics"])

# ── Prometheus Gauges (Task 3.11) ─────────────────────────────────────────────

_prom_cpu = Gauge("agentic_lab_cpu_pct", "Host CPU usage percent")
_prom_ram_used_gb = Gauge("agentic_lab_ram_used_gb", "Host RAM used in GB")
_prom_ram_free_gb = Gauge("agentic_lab_ram_free_gb", "Host RAM free in GB")
_prom_disk_free_gb = Gauge("agentic_lab_disk_free_gb", "Host disk free in GB")
_prom_net_sent_mbs = Gauge("agentic_lab_net_sent_mbs", "Network bytes sent MB/s")
_prom_net_recv_mbs = Gauge("agentic_lab_net_recv_mbs", "Network bytes received MB/s")
_prom_agents_running = Gauge("agentic_lab_agents_running", "Running agent containers count")


# ── WebSocket auth helper ─────────────────────────────────────────────────────


async def _ws_authenticate(token: str | None) -> bool:
    """Validate a JWT passed as query param for WebSocket upgrade."""
    if not token:
        return False
    try:
        decode_access_token(token)
        return True
    except Exception:
        return False


# ── Server REST endpoints (Task 3.9) ─────────────────────────────────────────


@router.get("/server/resources", response_model=ServerResourcesResponse, tags=["system"])
async def get_server_resources(
    _: Annotated[object, Depends(require_admin)],
) -> ServerResourcesResponse:
    """Current host CPU, RAM, disk, and network snapshot."""
    vm = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    disk_io = psutil.disk_io_counters()

    try:
        client = get_docker()
        agents_running = len(client.containers.list(filters={"label": "agentic-lab.agent-id"}))
    except Exception:
        agents_running = 0

    return ServerResourcesResponse(
        cpu_total_pct=psutil.cpu_percent(interval=0.1),
        cpu_per_core=psutil.cpu_percent(interval=None, percpu=True) or [],
        ram_total_gb=round(vm.total / 1_073_741_824, 2),
        ram_used_gb=round(vm.used / 1_073_741_824, 2),
        ram_free_gb=round(vm.available / 1_073_741_824, 2),
        swap_pct=round(swap.percent, 1),
        disk_total_gb=round(disk.total / 1_073_741_824, 2),
        disk_used_gb=round(disk.used / 1_073_741_824, 2),
        disk_free_gb=round(disk.free / 1_073_741_824, 2),
        disk_read_mbs=round(disk_io.read_bytes / 1_048_576 if disk_io else 0, 2),
        disk_write_mbs=round(disk_io.write_bytes / 1_048_576 if disk_io else 0, 2),
        net_sent_mbs=round(net.bytes_sent / 1_048_576 if net else 0, 2),
        net_recv_mbs=round(net.bytes_recv / 1_048_576 if net else 0, 2),
        agents_running=agents_running,
        agents_max=settings.guard_max_agents,
    )


@router.get("/server/capacity", response_model=CapacityResponse, tags=["system"])
async def get_server_capacity(
    _: Annotated[object, Depends(require_admin)],
) -> CapacityResponse:
    """Headroom analysis and max spawnable count per template."""
    templates = template_registry.get_all()
    return resource_guard.compute_capacity(templates)


@router.get("/server/health", tags=["system"])
async def server_health() -> dict:
    """Public system health check including Redis, Docker, and host resources."""
    from core.docker_client import ping as docker_ping
    from core.redis_client import ping as redis_ping

    redis_ok = await redis_ping()
    docker_ok = docker_ping()
    vm = psutil.virtual_memory()

    return {
        "status": "ok",
        "redis": "ok" if redis_ok else "unreachable",
        "docker": "ok" if docker_ok else "unreachable",
        "ram_free_gb": round(vm.available / 1_073_741_824, 2),
        "cpu_pct": psutil.cpu_percent(interval=None),
    }


# ── Metrics history (Task 3.10) ───────────────────────────────────────────────


@router.get("/metrics/history", response_model=list[MetricAggregateResponse], tags=["metrics"])
async def get_metrics_history(
    _: Annotated[object, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    from_ts: float = Query(default=0.0, description="Start Unix timestamp (0 = no lower bound)"),
    to_ts: float = Query(default=0.0, description="End Unix timestamp (0 = now)"),
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[MetricAggregateResponse]:
    """1-minute metric aggregates with optional time-range filter."""
    q = select(MetricAggregate).order_by(MetricAggregate.bucket_time.desc()).limit(limit)

    if from_ts:
        t_from = datetime.fromtimestamp(from_ts, tz=timezone.utc)
        q = q.where(MetricAggregate.bucket_time >= t_from)
    if to_ts:
        t_to = datetime.fromtimestamp(to_ts, tz=timezone.utc)
        q = q.where(MetricAggregate.bucket_time <= t_to)

    result = await db.execute(q)
    rows = result.scalars().all()

    return [
        MetricAggregateResponse(
            id=str(r.id),
            bucket_time=r.bucket_time.isoformat(),
            cpu_avg_pct=r.cpu_avg_pct,
            ram_used_gb=r.ram_used_gb,
            disk_free_gb=r.disk_free_gb,
            net_sent_mbs=r.net_sent_mbs,
            net_recv_mbs=r.net_recv_mbs,
            agents_running=r.agents_running,
        )
        for r in rows
    ]


# ── Prometheus scrape endpoint (Task 3.11) ────────────────────────────────────


@router.get("/metrics/prometheus", response_class=PlainTextResponse, tags=["metrics"])
async def prometheus_metrics() -> PlainTextResponse:
    """Prometheus-compatible scrape endpoint exposing host and agent gauges."""
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    _prom_cpu.set(psutil.cpu_percent(interval=None))
    _prom_ram_used_gb.set(round(vm.used / 1_073_741_824, 2))
    _prom_ram_free_gb.set(round(vm.available / 1_073_741_824, 2))
    _prom_disk_free_gb.set(round(disk.free / 1_073_741_824, 2))

    try:
        client = get_docker()
        running = len(client.containers.list(filters={"label": "agentic-lab.agent-id"}))
        _prom_agents_running.set(running)
    except Exception:
        pass

    return PlainTextResponse(
        content=generate_latest().decode("utf-8"),
        media_type=CONTENT_TYPE_LATEST,
    )


# ── WebSocket: /ws/metrics (Task 3.7) ─────────────────────────────────────────


@router.websocket("/ws/metrics")
async def ws_metrics(
    websocket: WebSocket,
    token: str | None = Query(default=None),
) -> None:
    """
    Subscribe to Redis metrics:live channel and forward 1-second frames to the client.
    Authentication: pass JWT via ?token= query parameter.
    """
    if not await _ws_authenticate(token):
        await websocket.close(code=4001)
        return

    await websocket.accept()
    redis = await get_redis()
    ps = redis.pubsub()
    await ps.subscribe(settings.redis_metrics_channel)

    try:
        while True:
            message = await ps.get_message(ignore_subscribe_messages=True, timeout=1.5)
            if message and message.get("type") == "message":
                await websocket.send_text(message["data"])
            else:
                # Keepalive ping to prevent idle disconnects
                await websocket.send_text('{"type":"ping"}')
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("ws_metrics disconnected: %s", exc)
    finally:
        await ps.unsubscribe(settings.redis_metrics_channel)
        await ps.aclose()


# ── WebSocket: /ws/agents/{id} (Task 3.8) ────────────────────────────────────


@router.websocket("/ws/agents/{agent_id}")
async def ws_agent(
    websocket: WebSocket,
    agent_id: str,
    token: str | None = Query(default=None),
) -> None:
    """
    Single-agent heartbeat + container log stream.
    Heartbeat emitted every 5 seconds; log lines forwarded in real time.
    """
    if not await _ws_authenticate(token):
        await websocket.close(code=4001)
        return

    await websocket.accept()

    # Resolve container (best-effort)
    container = None
    try:
        client = get_docker()
        matches = client.containers.list(filters={"label": f"agentic-lab.agent-id={agent_id}"})
        container = matches[0] if matches else None
    except Exception:
        pass

    async def _heartbeat_loop() -> None:
        redis = await get_redis()
        while True:
            try:
                ts_str = await redis.get(f"heartbeat:{agent_id}")
                heartbeat_ts = float(ts_str) if ts_str else None
                hb_status = "healthy" if heartbeat_ts else "unknown"
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "heartbeat",
                            "agent_id": agent_id,
                            "status": hb_status,
                            "ts": heartbeat_ts,
                        }
                    )
                )
            except Exception:
                break
            await asyncio.sleep(5)

    async def _log_stream() -> None:
        if container is None:
            return
        try:
            for chunk in container.logs(stream=True, follow=True, tail=50):
                line = chunk.decode("utf-8", errors="replace").strip()
                if line:
                    await websocket.send_text(
                        json.dumps({"type": "log", "agent_id": agent_id, "line": line})
                    )
        except Exception:
            pass

    hb_task = asyncio.create_task(_heartbeat_loop(), name=f"hb-{agent_id}")
    log_task = asyncio.create_task(_log_stream(), name=f"logs-{agent_id}")

    try:
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                # Send keepalive
                await websocket.send_text('{"type":"ping"}')
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("ws_agent[%s] disconnected: %s", agent_id, exc)
    finally:
        hb_task.cancel()
        log_task.cancel()
        for t in (hb_task, log_task):
            try:
                await t
            except asyncio.CancelledError:
                pass
