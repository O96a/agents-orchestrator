"""
main.py — FastAPI app factory with lifespan events, CORS middleware, /health endpoint.
Task 1.2
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.config import settings
from core.database import engine
from core.docker_client import close_docker, get_docker
from core.redis_client import close_redis, get_redis
from routers import agent_streams, agents, auth, metrics, orchestrator, settings as settings_router, templates, users
from routers.pipelines import router as pipelines_router, templates_router as pipeline_templates_router, ws_router as pipelines_ws_router
from routers.plugins import router as plugins_router
from routers.tasks import router as tasks_router
from routers.webhooks import router as webhooks_router, internal_router as internal_webhooks_router
from schemas.common import HealthResponse
from services import metrics_collector, ollama_client, template_registry
from services import heartbeat_monitor, plugin_manager
from workers import agent_worker, pipeline_monitor, alert_engine, report_generator, event_archiver


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown hooks."""
    # Startup
    await get_redis()                              # warm up Redis pool
    get_docker()                                   # warm up Docker client
    template_registry.refresh_cache()             # load YAML templates
    template_registry.start_watcher(interval=30)  # watch for changes
    await plugin_manager.discover_and_load()      # Phase 11: load plugins
    plugin_manager.start_watcher()                # Phase 11: hot-reload watcher
    metrics_collector.start_collector()           # 1-second metric loop
    pipeline_monitor.start_monitor()              # 5-second pipeline poll
    await agent_worker.start_pool()               # Phase 7: agent worker pool
    # Phase 10: telemetry & observability
    heartbeat_monitor.start_monitor()             # heartbeat TTL monitor
    alert_engine.start_engine()                   # rule-based alert engine
    report_generator.start_generator()            # daily/weekly/hourly reports
    event_archiver.start_archiver()               # 90-day event auto-archival
    # Phase 8: channel integrations
    from channels.telegram_adapter import start_telegram_bot
    await start_telegram_bot()
    yield
    # Shutdown
    from channels.telegram_adapter import stop_telegram_bot
    await stop_telegram_bot()
    await agent_worker.stop_pool()
    # Phase 10 workers
    await event_archiver.stop_archiver()
    await report_generator.stop_generator()
    await alert_engine.stop_engine()
    await heartbeat_monitor.stop_monitor()
    await metrics_collector.stop_collector()
    await pipeline_monitor.stop_monitor()
    plugin_manager.stop_watcher()                # Phase 11
    await ollama_client.close_client()
    template_registry.stop_watcher()
    await close_redis()
    close_docker()
    await engine.dispose()


app = FastAPI(
    title="Agentic Lab API",
    description="Unified Agent Operations Platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── CORS ──────────────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────

app.include_router(auth.router)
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

# ── Health ────────────────────────────────────────────────────────────────────


@app.get("/health", response_model=HealthResponse, tags=["system"])
async def health_check() -> HealthResponse:
    """Public health endpoint — returns 200 when the API is running."""
    from core.docker_client import ping as docker_ping
    from core.redis_client import ping as redis_ping

    redis_ok = await redis_ping()
    docker_ok = docker_ping()

    return HealthResponse(
        status="ok",
        services={
            "api": "ok",
            "redis": "ok" if redis_ok else "unreachable",
            "docker": "ok" if docker_ok else "unreachable",
        },
    )


@app.get("/", include_in_schema=False)
async def root():
    return {"name": settings.app_name, "version": "1.0.0", "docs": "/docs"}
