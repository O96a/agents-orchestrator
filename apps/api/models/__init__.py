"""
models/__init__.py — Import all models so Alembic autogenerate detects them.
"""

from models.agent import Agent
from models.audit_log import AuditLog
from models.event import Event
from models.message import Message
from models.metric import MetricAggregate
from models.orchestrator import AgentMetric, OrchestratorSession
from models.plugin import SystemSetting, ToolPlugin
from models.schedule import Schedule
from models.template import Template
from models.user import APIKey, User
from models.webhook import Webhook

__all__ = [
    "User",
    "APIKey",
    "Agent",
    "Template",
    "Event",
    "AgentMetric",
    "Schedule",
    "Message",
    "OrchestratorSession",
    "Webhook",
    "ToolPlugin",
    "SystemSetting",
    "MetricAggregate",
    "AuditLog",
]
