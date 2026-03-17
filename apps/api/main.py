"""
main.py — FastAPI app factory with lifespan events, CORS middleware, /health endpoint.
Task 1.2 — Phase 12: production hardening additions.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.config import settings
from core.database import AsyncSessionLocal, engine
from core.docker_client import close_docker, get_docker
from core.error_handlers import (
    http_exception_handler,
    init_sentry,
    unhandled_exception_handler,
    validation_exception_handler,
)
from core.https_redirect import HTTPSRedirectMiddleware
from core.logging_config import configure_logging
from core.middleware import AuditMiddleware, DrainMiddleware, RequestSizeLimitMiddleware
from core.rate_limiter import RateLimitMiddleware
from core.redis_client import close_redis, get_redis
from core.security_headers import SecurityHeadersMiddleware
from core.shutdown import install_shutdown_handler
from core.tracing import TraceIDMiddleware
from routers import agent_streams, agents, auth, metrics, orchestrator, settings as settings_router, templates, users
from routers.audit import router as audit_router
from routers.pipelines import router as pipelines_router, templates_router as pipeline_templates_router, ws_router as pipelines_ws_router
from routers.plugins import router as plugins_router
from routers.tasks import router as tasks_router
from routers.webhooks import router as webhooks_router, internal_router as internal_webhooks_router
from routers.admin import router as admin_router
from schemas.common import HealthResponse
from services import metrics_collector, ollama_client, template_registry
from services import heartbeat_monitor, plugin_manager
from workers import agent_worker, db_maintenance, pipeline_monitor, alert_engine, report_generator, event_archiver
from workers import security_auditor

# ── Logging — configure before any module imports that use loggers ─────────────
configure_logging(
    log_level=settings.log_level,
    log_dir="/var/log/agentic-lab",
    module_levels=settings.log_levels,
)

import logging  # noqa: E402  (after configure_logging)
logger = logging.getLogger(__name__)


async def _persist_interrupted_tasks() -> None:
    """
    Task 12.1 — Persist in-flight task state on graceful shutdown.

    Marks any tasks still in 'running' status as 'interrupted' so operators
    can see exactly which tasks were dropped and worker recovery (12.2) can
    decide whether to retry them on the next startup.
    """
    from sqlalchemy import select
    from models.task import Task  # local import to avoid circular at top-level

    try:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Task).where(Task.status == "running")
            )
            running: list[Task] = list(result.scalars().all())
            if running:
                now = datetime.now(timezone.utc)
                for task in running:
                    task.status = "interrupted"
                    task.completed_at = now
                await db.commit()
                logger.warning(
                    "Graceful shutdown: persisted %d in-flight task(s) as 'interrupted'",
                    len(running),
                )
    except Exception as exc:
        logger.error("Failed to persist interrupted tasks: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown hooks."""
    # ── Phase 12.1: Install SIGTERM / SIGINT graceful-shutdown handler ────────
    install_shutdown_handler()

    # ── Phase 12.11: Optional Sentry initialisation ───────────────────────────
    init_sentry(
        dsn=getattr(settings, "sentry_dsn", ""),
        environment=settings.app_env,
    )

    # ── Startup ───────────────────────────────────────────────────────────────
    await get_redis()                              # warm up Redis pool
    get_docker()                                   # warm up Docker client
    template_registry.refresh_cache()             # load YAML templates
    template_registry.start_watcher(interval=30)  # watch for changes
    await plugin_manager.discover_and_load()      # Phase 11: load plugins
    plugin_manager.start_watcher()                # Phase 11: hot-reload watcher
    metrics_collector.start_collector()           # 1-second metric loop
    pipeline_monitor.start_monitor()              # 5-second pipeline poll
    # Phase 12.2: Recover interrupted tasks before starting workers
    await agent_worker.recover_interrupted_tasks()
    await agent_worker.start_pool()               # Phase 7: agent worker pool
    # Phase 10: telemetry & observability
    heartbeat_monitor.start_monitor()             # heartbeat TTL monitor
    alert_engine.start_engine()                   # rule-based alert engine
    report_generator.start_generator()            # daily/weekly/hourly reports
    event_archiver.start_archiver()               # 90-day event auto-archival
    # Phase 12.6: Database maintenance (VACUUM ANALYZE)
    db_maintenance.start_maintenance()
    # Phase 12.3: Container security auditor
    security_auditor.start_auditor()
    # Phase 8: channel integrations
    from channels.telegram_adapter import start_telegram_bot
    await start_telegram_bot()

    logger.info(
        "Agentic Lab API started (env=%s, debug=%s)",
        settings.app_env, settings.debug,
    )

    yield

    # ── Shutdown ──────────────────────────────────────────────────────────────
    logger.info("Agentic Lab API shutting down — draining active tasks...")
    from channels.telegram_adapter import stop_telegram_bot
    await stop_telegram_bot()
    # Stop worker pool (waits for current tasks to finish)
    await agent_worker.stop_pool()
    # Phase 12.1: Persist any remaining in-flight tasks to PostgreSQL
    await _persist_interrupted_tasks()
    # Phase 10 workers
    await event_archiver.stop_archiver()
    await report_generator.stop_generator()
    await alert_engine.stop_engine()
    await heartbeat_monitor.stop_monitor()
    # Phase 12.6: Stop DB maintenance
    await db_maintenance.stop_maintenance()
    # Phase 12.3: Stop security auditor
    await security_auditor.stop_auditor()
    await metrics_collector.stop_collector()
    await pipeline_monitor.stop_monitor()
    plugin_manager.stop_watcher()                # Phase 11
    await ollama_client.close_client()
    template_registry.stop_watcher()
    await close_redis()
    close_docker()
    await engine.dispose()
    logger.info("Agentic Lab API shutdown complete")


_is_production = settings.app_env == "production"

app = FastAPI(
    title="Agentic Lab API",
    description="Unified Agent Operations Platform",
    version="1.0.0",
    lifespan=lifespan,
    # Disable interactive docs in production (12.9)
    docs_url=None if _is_production else "/docs",
    redoc_url=None if _is_production else "/redoc",
    openapi_url=None if _is_production else "/openapi.json",
    debug=False,  # Never expose debug tracebacks in responses (12.9)
)

# ── Global exception handlers (12.11) ────────────────────────────────────────
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

# ── Middleware stack (applied in reverse order — last added = outermost) ──────

# Phase 12.9: Security response headers (HSTS only in production)
app.add_middleware(SecurityHeadersMiddleware, production=_is_production)

# Issue #40: HTTP→HTTPS redirect (production only — no-op in dev)
app.add_middleware(HTTPSRedirectMiddleware, production=_is_production)

# Issue #28: Drain middleware — 503 for new requests during graceful shutdown
app.add_middleware(DrainMiddleware)

# Issue #32: Request body size limit (10 MB default)
app.add_middleware(RequestSizeLimitMiddleware, max_body_bytes=10 * 1024 * 1024)

# Issue #9: Audit logging for mutating API calls
app.add_middleware(AuditMiddleware)

# Issue #29: Distributed trace IDs on every request/response
app.add_middleware(TraceIDMiddleware)

# Phase 12.4: Per-IP and per-user/role rate limiting (configurable via env vars)
app.add_middleware(
    RateLimitMiddleware,
    ip_rpm=settings.rate_limit_ip_rpm,
    user_rpm=settings.rate_limit_user_rpm,
)

# CORS — strict origins in production (12.9)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
    # Expose headers useful for rate-limit feedback
    expose_headers=["X-RateLimit-Limit", "Retry-After"],
)

# ── Routers ───────────────────────────────────────────────────────────────────

app.include_router(auth.router)
app.include_router(audit_router)
app.include_router(pipelines_router)
app.include_router(pipeline_templates_router)
app.include_router(pipelines_ws_router)
app.include_router(tasks_router)
app.include_router(templates.router)
app.include_router(agents.router)
app.include_router(agent_streams.router)
app.include_router(metrics.router)
app.include_router(orchestrator.router)
app.include_router(users.router)
app.include_router(settings_router.router)
app.include_router(plugins_router)
app.include_router(webhooks_router)
app.include_router(internal_webhooks_router)
app.include_router(admin_router)

# ── Health ────────────────────────────────────────────────────────────────────


@app.get("/health", response_model=HealthResponse, tags=["system"])
async def health_check() -> HealthResponse:
    """Public health endpoint — returns 200 when OK, 503 while draining."""
    from core.docker_client import ping as docker_ping
    from core.redis_client import ping as redis_ping
    from core.shutdown import is_shutting_down

    draining = is_shutting_down()
    redis_ok = await redis_ping()
    docker_ok = docker_ping()

    status = "draining" if draining else "ok"
    response = HealthResponse(
        status=status,
        services={
            "api": status,
            "redis": "ok" if redis_ok else "unreachable",
            "docker": "ok" if docker_ok else "unreachable",
        },
    )
    if draining:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content=response.model_dump())
    return response


@app.get("/", include_in_schema=False)
async def root():
    return {"name": settings.app_name, "version": "1.0.0", "docs": "/docs"}
