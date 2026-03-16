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
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import get_db
from core.dependencies import get_current_user, require_admin
from core.docker_client import get_docker
from core.redis_client import get_redis
from core.security import decode_access_token
from core.telemetry import (
    prom_agents_running,
    prom_cpu,
    prom_disk_free_gb,
    prom_queue_depth,
    prom_ram_free_gb,
    prom_ram_used_gb,
    prom_tasks_completed,
    prom_tasks_failed,
    prom_tokens_used,
)
from models.event import Event
from models.metric import MetricAggregate
from models.task import Task
from schemas.metrics import (
    CapacityResponse,
    MetricAggregateResponse,
    ServerResourcesResponse,
)
from services import resource_guard, template_registry

logger = logging.getLogger(__name__)
router = APIRouter(tags=["metrics"])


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


def _sync_collect_server_resources() -> dict:
    """Blocking helper – runs in a thread to avoid stalling the event loop."""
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

    return dict(
        cpu_total_pct=psutil.cpu_percent(interval=None),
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


@router.get("/server/resources", response_model=ServerResourcesResponse, tags=["system"])
async def get_server_resources(
    _: Annotated[object, Depends(require_admin)],
) -> ServerResourcesResponse:
    """Current host CPU, RAM, disk, and network snapshot."""
    data = await asyncio.to_thread(_sync_collect_server_resources)
    return ServerResourcesResponse(**data)


@router.get("/server/capacity", response_model=CapacityResponse, tags=["system"])
async def get_server_capacity(
    _: Annotated[object, Depends(require_admin)],
) -> CapacityResponse:
    """Headroom analysis and max spawnable count per template."""
    templates = template_registry.get_all()
    return await asyncio.to_thread(resource_guard.compute_capacity, templates)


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
async def prometheus_metrics(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PlainTextResponse:
    """Prometheus-compatible scrape endpoint (Phase 10: gauges + counters)."""
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    prom_cpu.set(psutil.cpu_percent(interval=None))
    prom_ram_used_gb.set(round(vm.used / 1_073_741_824, 2))
    prom_ram_free_gb.set(round(vm.available / 1_073_741_824, 2))
    prom_disk_free_gb.set(round(disk.free / 1_073_741_824, 2))

    try:
        client = get_docker()
        running = len(client.containers.list(filters={"label": "agentic-lab.agent-id"}))
        prom_agents_running.set(running)
    except Exception:
        pass

    # Queue depth: count pending tasks across all role streams
    try:
        redis = await get_redis()
        from core.config import settings as _s
        keys = await redis.keys(f"{_s.redis_task_stream}:*")
        depth = 0
        for key in keys:
            depth += await redis.xlen(key)
        prom_queue_depth.set(depth)
    except Exception:
        pass

    return PlainTextResponse(
        content=generate_latest().decode("utf-8"),
        media_type=CONTENT_TYPE_LATEST,
    )


# ── Audit log export (Task 10.10) ─────────────────────────────────────────────

import csv
import io
import json as _json


@router.get("/events/export", tags=["events"])
async def export_events(
    _: Annotated[object, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    from_ts: float = Query(default=0.0, description="Start Unix timestamp"),
    to_ts: float = Query(default=0.0, description="End Unix timestamp (0=now)"),
    fmt: str = Query(default="json", description="Output format: json or csv"),
    limit: int = Query(default=1000, ge=1, le=10000),
):
    """Export audit log events in JSON or CSV format with optional date-range filter."""
    q = select(Event).order_by(Event.ts.asc()).limit(limit)
    if from_ts:
        q = q.where(Event.ts >= datetime.fromtimestamp(from_ts, tz=timezone.utc))
    if to_ts:
        q = q.where(Event.ts <= datetime.fromtimestamp(to_ts, tz=timezone.utc))

    rows = list((await db.execute(q)).scalars().all())

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "event_type", "source", "pipeline_id", "task_id", "agent_id", "user_id", "ts", "data"])
        for r in rows:
            writer.writerow([
                r.id, r.event_type, r.source,
                str(r.pipeline_id) if r.pipeline_id else "",
                str(r.task_id) if r.task_id else "",
                str(r.agent_id) if r.agent_id else "",
                str(r.user_id) if r.user_id else "",
                r.ts.isoformat() if r.ts else "",
                _json.dumps(r.data),
            ])
        from fastapi.responses import Response
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=events.csv"},
        )

    # Default: JSON
    return [
        {
            "id": r.id,
            "event_type": r.event_type,
            "source": r.source,
            "pipeline_id": str(r.pipeline_id) if r.pipeline_id else None,
            "task_id": str(r.task_id) if r.task_id else None,
            "agent_id": str(r.agent_id) if r.agent_id else None,
            "user_id": str(r.user_id) if r.user_id else None,
            "ts": r.ts.isoformat() if r.ts else None,
            "data": r.data,
        }
        for r in rows
    ]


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
