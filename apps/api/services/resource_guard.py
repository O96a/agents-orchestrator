"""
services/resource_guard.py — Pre-flight resource checks and capacity analysis.
Phase 3, Tasks 3.5, 3.6
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

import httpx
import psutil
from docker.errors import DockerException

from core.config import settings
from core.docker_client import get_docker
from schemas.metrics import CapacityResponse, TemplateCapacity
from schemas.template import AgentTemplate

logger = logging.getLogger(__name__)


# ── Guard result ──────────────────────────────────────────────────────────────


@dataclass
class GuardResult:
    allowed: bool
    reason: str | None = None
    detail: dict = field(default_factory=dict)


# ── Pre-flight check (Task 3.5) ───────────────────────────────────────────────


async def pre_flight_check(template: AgentTemplate, count: int = 1) -> GuardResult:
    """
    Run all pre-flight checks before spawning `count` agents from `template`.

    Checks (in order):
      1. Free RAM >= min threshold + template RAM × count
      2. Current CPU load < max threshold
      3. Free disk >= min threshold
      4. Running agent count + count <= max agents
      5. Docker engine responsive
      6. Ollama endpoint reachable (2-second timeout)
    """
    # 1. RAM
    vm = psutil.virtual_memory()
    free_ram_mb = vm.available / 1_048_576
    required_mb = _template_ram_mb(template) * count + settings.guard_min_free_ram_mb
    if free_ram_mb < required_mb:
        return GuardResult(
            allowed=False,
            reason="Insufficient RAM",
            detail={
                "free_ram_mb": round(free_ram_mb, 1),
                "required_ram_mb": round(required_mb, 1),
            },
        )

    # 2. CPU load
    cpu_pct = await asyncio.to_thread(psutil.cpu_percent, 0.1)
    if cpu_pct > settings.guard_max_cpu_load_pct:
        return GuardResult(
            allowed=False,
            reason="CPU load too high",
            detail={"cpu_pct": round(cpu_pct, 1), "threshold_pct": settings.guard_max_cpu_load_pct},
        )

    # 3. Disk
    disk = psutil.disk_usage("/")
    free_disk_gb = disk.free / 1_073_741_824
    if free_disk_gb < settings.guard_min_free_disk_gb:
        return GuardResult(
            allowed=False,
            reason="Insufficient disk space",
            detail={
                "free_disk_gb": round(free_disk_gb, 2),
                "required_disk_gb": settings.guard_min_free_disk_gb,
            },
        )

    # 4. Max agent count
    def _count_running_agents() -> int:
        return len(get_docker().containers.list(filters={"label": "agentic-lab.agent-id"}))

    try:
        running = await asyncio.to_thread(_count_running_agents)
        if running + count > settings.guard_max_agents:
            return GuardResult(
                allowed=False,
                reason="Maximum agent count reached",
                detail={
                    "running": running,
                    "requested": count,
                    "max_agents": settings.guard_max_agents,
                },
            )
    except DockerException as exc:
        return GuardResult(
            allowed=False,
            reason="Docker engine unreachable",
            detail={"error": str(exc)},
        )

    # 5. Docker ping
    try:
        await asyncio.to_thread(get_docker().ping)
    except DockerException as exc:
        return GuardResult(
            allowed=False,
            reason="Docker engine unresponsive",
            detail={"error": str(exc)},
        )

    # 6. Ollama reachability
    if not await _check_ollama():
        return GuardResult(
            allowed=False,
            reason="Ollama endpoint unreachable",
            detail={"ollama_host": settings.ollama_host},
        )

    return GuardResult(allowed=True)


async def _check_ollama() -> bool:
    """Ping the Ollama API endpoint with a 2-second timeout."""
    url = f"{settings.ollama_host}/api/tags"
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(url)
            return resp.status_code < 500
    except Exception:
        return False


def _template_ram_mb(template: AgentTemplate) -> float:
    """Extract the template's RAM requirement and return it in MB."""
    v = template.spec.resources.memory.strip()
    if v.endswith("Mi"):
        return float(v[:-2])
    if v.endswith("Gi"):
        return float(v[:-2]) * 1024.0
    if v.endswith("M"):
        return float(v[:-1])
    if v.endswith("G"):
        return float(v[:-1]) * 1024.0
    return 512.0


# ── Capacity analyzer (Task 3.6) ──────────────────────────────────────────────


def compute_capacity(templates: list[AgentTemplate]) -> CapacityResponse:
    """
    Calculate how many agents of each template can be spawned given current
    resources and a 30% headroom reservation.
    """
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    cpu_pct = psutil.cpu_percent(interval=None)

    free_ram_mb = vm.available / 1_048_576
    free_disk_gb = disk.free / 1_073_741_824
    total_ram_gb = vm.total / 1_073_741_824
    used_ram_gb = vm.used / 1_073_741_824

    try:
        client = get_docker()
        running = len(client.containers.list(filters={"label": "agentic-lab.agent-id"}))
    except DockerException:
        running = 0

    headroom = settings.guard_headroom_pct / 100.0          # e.g. 0.30
    usable_ram_mb = free_ram_mb * (1.0 - headroom)          # 70% of available
    slots_remaining = settings.guard_max_agents - running   # agent-count ceiling

    recommendations: dict[str, TemplateCapacity] = {}
    for template in templates:
        ram_per = max(_template_ram_mb(template), 1.0)
        max_by_ram = int(usable_ram_mb / ram_per)
        max_spawnable = max(0, min(max_by_ram, slots_remaining))
        recommended = max(0, int(max_spawnable * (1.0 - headroom)))

        if max_by_ram >= slots_remaining:
            reason = (
                f"Capped at MAX_AGENTS={settings.guard_max_agents}, "
                f"minus {running} running"
            )
        else:
            reason = f"Leaving {int(headroom * 100)}% headroom for system processes"

        recommendations[template.metadata.name] = TemplateCapacity(
            max_spawnable=max_spawnable,
            recommended=recommended,
            reason=reason,
        )

    return CapacityResponse(
        server={
            "total_ram_gb": round(total_ram_gb, 2),
            "used_ram_gb": round(used_ram_gb, 2),
            "free_ram_gb": round(free_ram_mb / 1024.0, 2),
            "total_cores": psutil.cpu_count(logical=True),
            "cpu_load_pct": round(cpu_pct, 1),
            "free_disk_gb": round(free_disk_gb, 2),
        },
        running_agents=running,
        max_agents=settings.guard_max_agents,
        recommendations=recommendations,
    )
