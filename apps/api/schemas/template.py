"""
schemas/template.py — Pydantic schemas for YAML agent templates.
Tasks 2.1, 2.12
"""

from typing import Any

from pydantic import BaseModel


# ── Sub-models (matching YAML spec) ──────────────────────────────────────────


class TemplateHealthCheck(BaseModel):
    command: list[str]
    interval: str = "10s"
    timeout: str = "5s"
    retries: int = 3


class TemplateContainer(BaseModel):
    image: str
    entrypoint: list[str] = []
    command: list[str] = []
    workingDir: str = "/agent"
    healthCheck: TemplateHealthCheck | None = None


class TemplateResources(BaseModel):
    memory: str = "512Mi"
    cpu: str = "0.5"
    disk: str = "1Gi"


class TemplateNetwork(BaseModel):
    defaultMode: str = "isolated"
    allowedEgress: list[str] = []
    exposePorts: list[int] = []


class TemplateSecurity(BaseModel):
    readOnlyRootfs: bool = True
    dropCapabilities: list[str] = ["ALL"]
    noNewPrivileges: bool = True
    seccompProfile: str = "default"
    runAsUser: int = 1000


class TemplateVolume(BaseModel):
    name: str
    mountPath: str
    purpose: str = ""


class TemplateLLM(BaseModel):
    provider: str = "ollama"
    defaultModel: str = "llama3.2"
    fallbackModel: str | None = None
    timeout: int = 30
    maxRetries: int = 3
    contextWindow: int = 4096


class TemplateSpec(BaseModel):
    container: TemplateContainer
    resources: TemplateResources = TemplateResources()
    network: TemplateNetwork = TemplateNetwork()
    security: TemplateSecurity = TemplateSecurity()
    volumes: list[TemplateVolume] = []
    llm: TemplateLLM | None = None
    capabilities: dict[str, Any] = {}
    systemPrompt: str = ""


class TemplateMetadata(BaseModel):
    name: str
    displayName: str
    description: str = ""
    icon: str = "bot"
    category: str = "general"
    version: str = "1.0.0"
    author: str = ""
    tags: list[str] = []


class AgentTemplate(BaseModel):
    """Full parsed YAML template — Task 2.1."""

    apiVersion: str = "agents-orchestrator/v1"
    kind: str = "AgentTemplate"
    metadata: TemplateMetadata
    spec: TemplateSpec


# ── API response shapes ───────────────────────────────────────────────────────


class TemplateResponse(BaseModel):
    name: str
    displayName: str
    description: str
    icon: str
    category: str
    version: str
    author: str
    tags: list[str]
    network_mode: str
    memory: str
    cpu: str


class TemplateDetailResponse(TemplateResponse):
    """Includes full YAML parsed to dict."""

    raw: dict[str, Any]


class TemplateValidateResponse(BaseModel):
    valid: bool
    name: str
    version: str
