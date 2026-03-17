"""
models/__init__.py — Import all models so Alembic autogenerate detects them.
"""

from models.agent import Agent, AgentMemory, AgentState, AgentStatusHistory, AgentVersion
from models.event import Event
from models.metric import MetricAggregate
from models.message import Message
from models.orchestrator import AgentMetric, OrchestratorSession
from models.pipeline import Pipeline, PipelineTemplate
from models.plugin import SystemSetting, ToolPlugin
from models.schedule import Schedule
from models.task import Task
from models.user import APIKey, User
from models.webhook import Webhook

__all__ = [
    "User",
    "APIKey",
    "Agent",
    "AgentVersion",
    "AgentMemory",
    "AgentState",
    "AgentStatusHistory",
    "Pipeline",
    "PipelineTemplate",
    "Task",
    "Event",
    "AgentMetric",
    "Schedule",
    "Message",
    "OrchestratorSession",
    "Webhook",
    "ToolPlugin",
    "SystemSetting",
    "MetricAggregate",
]
