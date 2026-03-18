"""
core/logging_config.py — Structured JSON logging with daily rotation.
Phase 12, Task 12.10
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import sys
from datetime import datetime, timezone
from pathlib import Path


class _JSONFormatter(logging.Formatter):
    """Emit each log record as a single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        obj: dict = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            obj["exc"] = self.formatException(record.exc_info)
        if record.stack_info:
            obj["stack"] = self.formatStack(record.stack_info)
        # Include any extra fields attached to the record
        for key, value in record.__dict__.items():
            if key not in {
                "name", "msg", "args", "levelname", "levelno", "pathname",
                "filename", "module", "exc_info", "exc_text", "stack_info",
                "lineno", "funcName", "created", "msecs", "relativeCreated",
                "thread", "threadName", "processName", "process", "taskName",
                "message",
            }:
                try:
                    json.dumps(value)  # ensure serialisable
                    obj[key] = value
                except (TypeError, ValueError):
                    obj[key] = str(value)
        return json.dumps(obj, default=str)


def configure_logging(
    log_level: str = "info",
    log_dir: str = "/var/log/agents-orchestrator",
    max_backup_days: int = 30,
    module_levels: str = "",
) -> None:
    """
    Configure the root logger with:
      * A stdout JSON stream handler (always active).
      * A daily-rotating JSON file handler (if ``log_dir`` is writable).
      * Per-module log levels from ``module_levels`` (``module:LEVEL,...``).

    Issue #30: Structured Logging with Log Levels Per Module.

    Call once at application startup before any loggers are used.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)
    formatter = _JSONFormatter()

    handlers: list[logging.Handler] = []

    # ── Stdout/stderr stream ──────────────────────────────────────────────────
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    handlers.append(stream_handler)

    # ── Rotating file handler (optional) ─────────────────────────────────────
    try:
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.TimedRotatingFileHandler(
            log_path / "api.log",
            when="midnight",
            utc=True,
            backupCount=max_backup_days,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)
    except (PermissionError, OSError) as exc:
        # Non-fatal: directory may not exist in dev or container without volume
        logging.getLogger(__name__).debug(
            "File logging disabled — cannot write to %s: %s", log_dir, exc
        )

    # ── Apply to root logger ──────────────────────────────────────────────────
    root = logging.getLogger()
    root.setLevel(level)
    for h in handlers:
        root.addHandler(h)

    # Suppress noisy third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.WARNING if log_level.lower() != "debug" else logging.DEBUG
    )

    # ── Per-module log levels (Issue #30) ─────────────────────────────────────
    # Format: "module.name:LEVEL,other.module:LEVEL"
    if module_levels:
        for entry in module_levels.split(","):
            entry = entry.strip()
            if not entry or ":" not in entry:
                continue
            module_name, raw_level = entry.rsplit(":", 1)
            module_name = module_name.strip()
            level_int = getattr(logging, raw_level.strip().upper(), None)
            if module_name and level_int is not None:
                logging.getLogger(module_name).setLevel(level_int)
                logging.getLogger(__name__).debug(
                    "Per-module log level: %s → %s", module_name, raw_level.upper()
                )
