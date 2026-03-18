"""
core/config.py — Pydantic settings: loads all env vars with defaults and validation.
Task 1.3
"""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- General ---
    app_name: str = "agents-orchestrator"
    app_env: Literal["development", "production"] = "development"
    debug: bool = True
    log_level: Literal["debug", "info", "warning", "error"] = "info"
    # Issue #30: per-module log levels (e.g. "services.agent_manager:DEBUG,core.database:WARNING")
    log_levels: str = ""

    # --- API Server ---
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_workers: int = 4
    cors_origins: str = "http://localhost:3000"

    @field_validator("cors_origins")
    @classmethod
    def parse_cors(cls, v: str) -> list[str]:
        return [origin.strip() for origin in v.split(",") if origin.strip()]

    # --- Authentication ---
    secret_key: str = "change-me-to-a-64-char-random-string"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440  # 24 hours
    admin_email: str = "admin@example.com"
    admin_password: str = "<set-secure-password>"

    # --- PostgreSQL ---
    database_url: str = "postgresql+asyncpg://agents:agents@postgres:5432/agents_orchestrator"
    db_pool_size: int = 20
    db_max_overflow: int = 10
    db_pool_timeout: int = 30          # seconds to wait for a connection
    db_pool_recycle: int = 1800        # recycle connections after 30 min
    db_pool_pre_ping: bool = True      # validate connections before use

    # --- Redis ---
    redis_url: str = "redis://redis:6379/0"
    redis_metrics_channel: str = "metrics:live"
    redis_task_queue: str = "tasks:queue"
    redis_session_ttl: int = 86400  # 24 hours
    # Phase 7 — Agent Communication Bus
    redis_task_stream: str = "tasks:stream"        # base name; per-role: {base}:{role}
    redis_dlq_stream: str = "tasks:dlq"            # dead letter queue stream
    redis_agent_status_channel: str = "agent:status"  # orchestrator status events
    # Phase 7 — Worker pool / rate limiting
    max_concurrent_agent_workers: int = 5          # cap on simultaneous agent worker loops
    agent_rate_limit_rpm: int = 60                 # default token-bucket RPM per agent

    # --- Docker ---
    docker_socket: str = "/var/run/docker.sock"
    agent_network_isolated: str = "agents-isolated"
    agent_network_collab: str = "agents-collab"
    agent_data_dir: str = "/var/lib/agents-orchestrator/agents"

    # --- Resource Guard Thresholds ---
    guard_max_agents: int = 20
    guard_min_free_ram_mb: int = 512
    guard_max_cpu_load_pct: float = 95.0
    guard_min_free_disk_gb: float = 1.0
    guard_headroom_pct: float = 30.0

    # --- Ollama ---
    ollama_host: str = "https://api.ollama.com"
    ollama_api_key: str = ""
    ollama_orchestrator_model: str = "llama3.2"
    ollama_agent_model: str = "llama3.2"
    ollama_fallback_model: str = "mistral"
    ollama_timeout: int = 30
    ollama_max_retries: int = 3

    # --- Channels ---
    whatsapp_enabled: bool = False
    whatsapp_sidecar_url: str = "http://whatsapp-sidecar:3002"
    whatsapp_admin_jid: str = ""
    whatsapp_trigger_word: str = "@agentic"

    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_admin_chat_id: str = ""

    webhook_secret: str = "change-me-webhook-secret"

    # --- Notifications ---
    notify_pipeline_complete: str = "dashboard,telegram"
    notify_pipeline_failed: str = "dashboard,telegram,whatsapp"
    notify_system_alert: str = "dashboard,telegram"
    quiet_hours_start: str = "22:00"
    quiet_hours_end: str = "07:00"

    # --- Email / SMTP (Issue #22) ---
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@agents-orchestrator.local"
    smtp_use_tls: bool = True
    alert_emails: str = ""  # comma-separated recipient addresses

    # --- Telemetry & Observability (Phase 10) ---
    event_retention_days: int = 90          # days before events are auto-deleted
    prometheus_port: int = 9090
    grafana_port: int = 3001
    grafana_admin_password: str = "change-me"

    # --- Dashboard ---
    next_public_api_url: str = "http://localhost:8000"
    next_public_ws_url: str = "ws://localhost:8000"

    # --- Production (Phase 12) ---
    domain: str = "agents-orchestrator.yourdomain.com"
    caddy_email: str = "admin@yourdomain.com"

    # Phase 12.4 — Rate limiting
    rate_limit_ip_rpm: int = 2000           # requests / minute per IP
    rate_limit_user_rpm: int = 1000          # requests / minute per authenticated user

    # Phase 12.5 — Database backups
    backup_dir: str = "/var/backups/agents-orchestrator"
    backup_retention_days: int = 7

    # Phase 12.9 — Environment hardening
    sentry_dsn: str = ""                    # empty = Sentry disabled
    log_dir: str = "/var/log/agents-orchestrator"

    @property
    def cors_origins_list(self) -> list[str]:
        """Return parsed CORS origins as a list."""
        if isinstance(self.cors_origins, list):
            return self.cors_origins
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
