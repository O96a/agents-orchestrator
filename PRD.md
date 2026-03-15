# AGENTIC LAB — Product Requirements Document

### Unified Agent Operations Platform

> Full-lifecycle platform for deploying, monitoring, orchestrating, and communicating with template-based AI agents — powered by an Ollama-driven intelligent orchestrator, real-time telemetry, and multi-channel access control.

| Field | Detail |
|---|---|
| **Version** | 1.0 — Initial PRD |
| **Stack** | FastAPI · Next.js 15 · PostgreSQL · Redis · Docker · Prometheus · Ollama |
| **Author** | Aamer — AI Engineer & Solutions Architect |
| **Status** | Ready for Implementation |
| **Repo** | [github.com/O96a/agentic-lab](https://github.com/O96a/agentic-lab) |
| **Lineage** | Merges [mehaisi-swarm](https://github.com/O96a/mehaisi-swarm) + Agetic-Lab Blueprint v1.0 |

---

## Table of Contents

1. [Project Overview & Vision](#1-project-overview--vision)
2. [System Architecture](#2-system-architecture)
3. [Technology Stack](#3-technology-stack)
4. [Agent Template System](#4-agent-template-system)
5. [Intelligent Orchestrator](#5-intelligent-orchestrator)
6. [Resource Intelligence Layer](#6-resource-intelligence-layer)
7. [API Contract](#7-api-contract)
8. [Dashboard Design](#8-dashboard-design)
9. [Agent Lifecycle](#9-agent-lifecycle)
10. [Pipeline Engine](#10-pipeline-engine)
11. [Channel Integrations](#11-channel-integrations)
12. [Database Schema](#12-database-schema)
13. [Plugin System](#13-plugin-system)
14. [Project Folder Structure](#14-project-folder-structure)
15. [Build Roadmap — 12 Phases](#15-build-roadmap--12-phases)
16. [Environment Configuration](#16-environment-configuration)
17. [Security & Access Control Model](#17-security--access-control-model)
18. [Risks & Mitigations](#18-risks--mitigations)

---

## 1. Project Overview & Vision

Agentic Lab is a **unified Agent Operations Platform (AgentOps)** that merges two proven systems into one:

- **mehaisi-swarm** — A fully implemented multi-agent orchestration engine with 12 completed phases, 432 passing tests, 5 channel integrations (WhatsApp, Telegram, CLI, Web, Webhooks), visual pipeline builder, plugin system, and production hardening.
- **Agetic-Lab Blueprint** — A monitoring-first architecture with 1-second telemetry resolution, resource-intelligent spawn guards, strict Docker isolation, Prometheus/Grafana observability, and heartbeat-based health tracking.

The result is a platform where **one admin (you)** controls the entire system — Docker hosts, agents inside containers, inter-agent communication, and user access — through an **intelligent Ollama-powered orchestrator** accessible from the dashboard. External users can interact with deployed agents through WhatsApp, Telegram, and webhooks, but the admin retains full control.

### 1.1 Core Mission

> Provide a production-grade, template-driven control plane for deploying AI agents of any type — with an intelligent orchestrator that converses with the admin, recommends deployments based on real-time server resources, and manages the full agent lifecycle from a single dashboard.

### 1.2 Key Capabilities

| Capability | Description |
|---|---|
| **Template-Based Agent Deployment** | YAML-defined agent templates (OpenClaw, Claude Code, Codex, Researcher, Custom, etc.) — add new types without code changes |
| **Intelligent Orchestrator** | Ollama-powered AI brain that guides deployment decisions, decomposes tasks, manages agents conversationally |
| **Resource Intelligence** | 1-second resolution server + container telemetry with spawn guards that block deployment when resources are insufficient |
| **Multi-Architecture Modes** | Deploy agents in full Docker isolation (`--network=none`) or collaborative mode (shared bridge + message bus) |
| **Multi-Channel Access** | Dashboard (admin), WhatsApp, Telegram, CLI, Webhooks — with role-based access control per channel |
| **Pipeline Orchestration** | Visual DAG builder for multi-agent workflows with dependency resolution and feedback loops |
| **Real-Time Telemetry** | Host + per-container CPU/RAM/disk/network metrics streamed at 1-second intervals via WebSocket |
| **Production Observability** | Prometheus metrics, Grafana dashboards, heartbeat system, scheduled reports, alert rules |
| **Plugin Extensibility** | Hot-reloadable plugin system for extending agent capabilities (HTTP, email, JSON transforms, custom) |

### 1.3 Design Principles

| Principle | Explanation |
|---|---|
| **Admin-First Control** | The admin controls the entire system from the dashboard orchestrator. No file-based control (no gemini.md, no CLAUDE.md). Everything is UI-driven. |
| **Template-Driven Modularity** | Agent types are YAML templates. Adding a new agent type = adding a YAML file. No code changes required. |
| **Resource-Aware Deployment** | The orchestrator never deploys an agent without checking server headroom first. It recommends optimal configurations. |
| **Isolation by Default** | Every agent runs in a Docker container with strict security constraints. Collaborative mode is opt-in. |
| **Observable by Default** | Every agent emits structured logs, metrics, and heartbeats. Silence = problem. |
| **Conversation-Driven Operations** | The orchestrator speaks to the admin conversationally: "You have headroom for 3 more agents. Which template?" |
| **Ephemeral + Stateful Agents** | Some agents are temporary (spin up, execute, destroy). Others persist with conversation history and memory. The system handles both. |

### 1.4 Access Control Model — Three Tiers

| Tier | Actor | Access | Channel |
|---|---|---|---|
| **Admin** | Platform owner (you) | Full system control: Docker hosts, all agents, orchestrator, settings, metrics, user management | Dashboard, CLI |
| **Operator** | Trusted team members | Agent interaction, pipeline submission, view metrics. Cannot spawn/destroy agents or change settings | Dashboard (limited), Telegram, WhatsApp |
| **User** | External consumers | Interact with specific published agents only. No system visibility. Rate-limited. | Telegram, WhatsApp, Webhooks |

---

## 2. System Architecture

Agentic Lab is composed of seven interconnected layers. Each layer has a single responsibility and communicates with adjacent layers through well-defined contracts.

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│                           CONTROL PLANE (Next.js 15)                             │
│  Dashboard UI · Orchestrator Chat Panel · Agent Grid · Pipeline Builder          │
│  Metrics Charts · Template Manager · Settings · User Management                  │
└────────────────────────────────────┬─────────────────────────────────────────────┘
                                     │ REST + WebSocket
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│                         ORCHESTRATOR API (FastAPI)                                │
│  Intelligent Orchestrator · Agent Lifecycle · Resource Guard · Pipeline Engine    │
│  Auth (JWT + API Keys) · Channel Router · Template Registry · Plugin Manager     │
└───────┬──────────────┬──────────────┬──────────────┬────────────────────────────┘
        │              │              │              │
        ▼              ▼              ▼              ▼
┌────────────┐  ┌────────────┐  ┌────────────┐  ┌────────────────────────────────┐
│ PostgreSQL │  │   Redis    │  │   Docker   │  │       Channel Adapters         │
│            │  │            │  │   Engine   │  │                                │
│ Agents     │  │ Pub/Sub    │  │            │  │ WhatsApp (Baileys)             │
│ Pipelines  │  │ Metrics    │  │ Containers │  │ Telegram (grammy/pyrogram)     │
│ Tasks      │  │ Task Queue │  │ per Agent  │  │ CLI (Typer)                    │
│ Events     │  │ Sessions   │  │            │  │ Webhooks (HMAC)                │
│ Templates  │  │ Cache      │  │            │  │                                │
│ Users      │  │            │  │            │  │                                │
└────────────┘  └────────────┘  └─────┬──────┘  └────────────────────────────────┘
                                      │
                                      ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│                          AGENT RUNTIME LAYER                                     │
│                                                                                  │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐     │
│  │  OpenClaw    │  │ Claude Code  │  │   Codex      │  │  Custom Agent    │     │
│  │  Agent       │  │   Agent      │  │   Agent      │  │  (from YAML)    │     │
│  │  (isolated)  │  │ (collabor.)  │  │  (isolated)  │  │  (any mode)     │     │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────┘     │
│                                                                                  │
│  Each container: Ollama API access · Heartbeat emitter · Metric reporter         │
└──────────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│                        OBSERVABILITY LAYER                                       │
│  Prometheus (scrape /metrics every 15s) · Grafana (dashboards + alerts)          │
│  Heartbeat Tracker (5s ping / 30s warn / 60s auto-stop)                          │
│  Scheduled Reports (daily summary · weekly performance · error digest)            │
└──────────────────────────────────────────────────────────────────────────────────┘
```

### 2.1 Data Flow

1. **Admin opens Dashboard** → Next.js loads, authenticates via JWT, connects WebSocket
2. **Admin chats with Orchestrator** → "Deploy a Claude Code agent in isolated mode"
3. **Orchestrator checks resources** → psutil snapshot + Docker stats → "You have 8GB free, 4 cores at 30%. Recommended: up to 3 agents at 2GB each."
4. **Orchestrator selects template** → Loads `claude-code.yaml` template definition
5. **Orchestrator spawns container** → Docker SDK creates container with template constraints
6. **Agent starts, registers** → Internal heartbeat begins (every 5 seconds to Redis)
7. **Metrics flow** → Host + container metrics published to Redis every 1 second
8. **Dashboard updates** → WebSocket receives metric frames, charts update in real time
9. **External user messages agent** → Telegram message → Channel Router → Agent container → Response → Telegram reply
10. **Prometheus scrapes** → `/metrics` endpoint every 15 seconds for long-term storage

### 2.2 Architecture Modes for Agents

| Mode | Docker Config | Use Case |
|---|---|---|
| **Isolated** | `--network=none`, `--read-only`, `--cap-drop ALL`, egress only to Ollama endpoint | Security-critical agents, untrusted workloads, marketplace agents |
| **Collaborative** | Shared Docker bridge network `agentic-lab-collab`, inter-container messaging via Redis | Multi-agent pipelines, research teams, agents that need to share data |

The orchestrator recommends the appropriate mode based on the template and user intent.

---

## 3. Technology Stack

### 3.1 Backend — FastAPI (Python 3.12+)

| Package | Purpose |
|---|---|
| `fastapi` | Async API framework with automatic OpenAPI docs |
| `uvicorn` | ASGI server with hot reload |
| `sqlalchemy[asyncio]` + `asyncpg` | Async PostgreSQL ORM |
| `alembic` | Database migration management |
| `redis[asyncio]` (`redis-py`) | Async Redis for pub/sub, caching, task queues |
| `docker` (Docker SDK for Python) | Container lifecycle: create, start, stop, inspect, stats |
| `psutil` | Host-level CPU, RAM, disk, network metrics at 1-second resolution |
| `httpx` | Async HTTP client for Ollama API calls |
| `pydantic v2` | Request/response validation, settings management, template schema |
| `python-jose[cryptography]` | JWT token generation and validation |
| `passlib[bcrypt]` | Password hashing for user accounts |
| `prometheus-client` | Expose `/metrics` endpoint for Prometheus scraping |
| `celery` + `redis` | Background task processing (reports, maintenance, alerts) |
| `pyyaml` | Agent template parsing |
| `websockets` | Native WebSocket support for metric streaming |

### 3.2 Frontend — Next.js 15

| Package | Purpose |
|---|---|
| `next@15` | App Router, RSC, SSR, API routes (BFF layer) |
| `tailwindcss@4` | Utility-first styling |
| `@shadcn/ui` | Accessible component primitives (Button, Dialog, Table, etc.) |
| `recharts` | Real-time metric charts, gauges, heatmaps |
| `zustand` | Lightweight global state (agents, metrics, orchestrator chat) |
| `@tanstack/react-query` | REST data fetching with caching and background refresh |
| `socket.io-client` | WebSocket connection for real-time metric frames |
| `@xyflow/react` (ReactFlow) | Visual pipeline DAG builder |
| `lucide-react` | Icon set |
| `sonner` | Toast notifications |
| `date-fns` | Date/time formatting |
| `monaco-editor` | YAML template editor, agent log viewer |

### 3.3 Infrastructure

| Component | Technology | Role |
|---|---|---|
| Container Runtime | Docker Engine 24+ | Agent sandboxes + dev stack |
| Database | PostgreSQL 16 | Primary persistence (agents, pipelines, tasks, events, users) |
| Cache / Message Bus | Redis 7 | Pub/sub metrics, task queue, session cache, heartbeat tracking |
| Metric Persistence | Prometheus | Scrapes and stores time-series metrics |
| Visualization | Grafana | Historical dashboards and alerting |
| Reverse Proxy | Caddy | Automatic TLS, routes Next.js + FastAPI |
| LLM Provider | Ollama Cloud | Intelligence layer for orchestrator and agents |
| Process Manager | Docker Compose | Orchestrates all services |

### 3.4 Channel Adapters

| Channel | Library | Language |
|---|---|---|
| WhatsApp | `baileys` (via Node.js sidecar) | TypeScript |
| Telegram | `pyrogram` or `python-telegram-bot` | Python |
| CLI | `typer` + `rich` | Python |
| Webhooks | FastAPI routes + `hmac` | Python |

> **Note:** WhatsApp uses a lightweight Node.js sidecar container (Baileys requires Node.js). It communicates with the FastAPI backend via internal HTTP/Redis. All other channels are native Python.

---

## 4. Agent Template System

The Agent Template System is the core extensibility mechanism of Agentic Lab. Every agent type is defined by a YAML template file. Adding a new agent type requires zero code changes — just drop a YAML file into `templates/agents/`.

### 4.1 Template Schema

```yaml
# templates/agents/claude-code.yaml
apiVersion: agentic-lab/v1
kind: AgentTemplate
metadata:
  name: claude-code
  displayName: "Claude Code Agent"
  description: "Code generation, review, debugging, and refactoring agent powered by Claude CLI"
  icon: "terminal"                    # lucide-react icon name
  category: "development"            # For template browser grouping
  version: "1.0.0"
  author: "Aamer"
  tags: ["code", "development", "review", "debugging"]

spec:
  # Docker configuration
  container:
    image: "node:20-bookworm-slim"
    entrypoint: ["/bin/bash", "-c"]
    command: ["node /agent/bootstrap.js"]
    workingDir: "/agent"
    healthCheck:
      command: ["node", "-e", "process.exit(0)"]
      interval: 10s
      timeout: 5s
      retries: 3

  # Resource defaults (admin can override at spawn time)
  resources:
    memory: "2048Mi"                  # 2 GB RAM
    cpu: "1.0"                        # 1 CPU core
    disk: "5Gi"                       # 5 GB writable space

  # Network policy
  network:
    defaultMode: "isolated"           # "isolated" | "collaborative"
    allowedEgress:
      - "ollama-cloud"                # Resolved from OLLAMA_HOST env
    exposePorts: []                    # No inbound ports by default

  # Security constraints
  security:
    readOnlyRootfs: true
    dropCapabilities: ["ALL"]
    noNewPrivileges: true
    seccompProfile: "default"
    runAsUser: 1000                   # Non-root

  # Volumes (relative to agent data directory)
  volumes:
    - name: "workspace"
      mountPath: "/agent/workspace"
      purpose: "Agent working files"
    - name: "output"
      mountPath: "/agent/output"
      purpose: "Results readable by other agents or the orchestrator"
    - name: "memory"
      mountPath: "/agent/memory"
      purpose: "Persistent memory files"

  # LLM configuration
  llm:
    provider: "ollama"
    defaultModel: "llama3.2"
    fallbackModel: "mistral"
    timeout: 30
    maxRetries: 3
    contextWindow: 8192

  # Agent capabilities and tools
  capabilities:
    tools:
      - "file_read"
      - "file_write"
      - "bash"
      - "web_search"
    plugins: []                       # Names of plugins this agent can invoke
    maxConcurrentTasks: 3

  # System prompt template (supports {{variable}} substitution)
  systemPrompt: |
    You are a Claude Code Agent deployed in Agentic Lab.
    Your workspace is at /agent/workspace.
    Your outputs should be written to /agent/output.

    Your capabilities:
    - Read and write files in your workspace
    - Execute bash commands in your container
    - Search the web for information
    - Communicate with the orchestrator via the message bus

    Current task context:
    {{task_context}}

    Instructions:
    {{task_instructions}}

  # Lifecycle hooks
  hooks:
    onSpawn: "scripts/setup.sh"       # Run after container starts
    onStop: "scripts/cleanup.sh"      # Run before container stops
    onHealthFail: "scripts/recover.sh" # Run on health check failure

  # Persistence mode
  persistence:
    mode: "stateful"                  # "ephemeral" | "stateful"
    conversationHistory: true         # Maintain chat history per session
    memoryFile: "MEMORY.md"           # Persistent memory document
    maxHistoryMessages: 200           # Trim oldest messages beyond this
```

### 4.2 Built-in Templates

| Template | File | Image | Default Mode | RAM | Use Case |
|---|---|---|---|---|---|
| `openclaw` | `openclaw.yaml` | `openclaw/agent:latest` | isolated | 1024Mi | Marketplace browsing, transactions |
| `nanoclaw` | `nanoclaw.yaml` | `nanoclaw/agent:latest` | isolated | 512Mi | Lightweight task execution |
| `claude-code` | `claude-code.yaml` | `node:20-bookworm-slim` | collaborative | 2048Mi | Code generation, debugging |
| `codex` | `codex.yaml` | `python:3.12-slim` | isolated | 2048Mi | Code analysis, completion |
| `researcher` | `researcher.yaml` | `python:3.12-slim` | collaborative | 1024Mi | Web research, summarization |
| `writer` | `writer.yaml` | `python:3.12-slim` | collaborative | 1024Mi | Documents, reports, articles |
| `analyst` | `analyst.yaml` | `python:3.12-slim` | collaborative | 1024Mi | Data analysis, metrics |
| `generic` | `generic.yaml` | `python:3.12-slim` | isolated | 512Mi | Minimal base for custom prompts |

### 4.3 Custom Template Workflow

1. Admin creates a YAML file (or uses the Dashboard template editor with Monaco)
2. Places it in `templates/agents/` or uploads via the Dashboard
3. Template registry auto-discovers it (file watcher) or admin triggers reload
4. Template appears in the orchestrator's template picker
5. Orchestrator can now deploy agents of this type

### 4.4 Template Versioning

- Templates are versioned via `metadata.version` (semver)
- When a template is updated, existing running agents continue on the old version
- Admin can choose to "upgrade" running agents to the new template version (triggers container recreation)
- Version history is stored in PostgreSQL for rollback

---

## 5. Intelligent Orchestrator

The Intelligent Orchestrator is the AI brain of Agentic Lab. It replaces file-based control (gemini.md, CLAUDE.md) with a **conversational, dashboard-native intelligence layer** powered by Ollama cloud models.

### 5.1 Core Responsibilities

| Function | Description |
|---|---|
| **Conversational Deployment** | Guides admin through agent deployment: template selection → architecture mode → resource check → recommendation → confirmation → deploy |
| **Task Decomposition** | Breaks complex user requests into DAG pipelines of sub-tasks assigned to specialized agents |
| **Agent Selection** | Matches tasks to the best available agent based on role, capabilities, load, and availability |
| **Resource Recommendation** | Analyzes server headroom and recommends optimal agent count, memory allocation, and CPU quotas |
| **Result Assembly** | Collects outputs from multi-agent pipelines and produces cohesive final responses |
| **Health Monitoring** | Watches agent heartbeats, detects failures, auto-restarts or alerts admin |
| **User Request Routing** | Routes incoming messages from external channels to appropriate agents |
| **Session Management** | Maintains conversation history per user session — some agents are ephemeral, others are stateful |

### 5.2 Conversational Flow — Agent Deployment

```
Admin: "I need to deploy some coding agents"

Orchestrator: "I have these development templates available:
  1. 🖥️ Claude Code Agent — Code generation, review, debugging (2GB RAM, 1 CPU)
  2. 🔧 Codex Agent — Code analysis, completion (2GB RAM, 1 CPU)
  3. ⚙️ Generic — Minimal base, configure with custom prompt (512MB RAM, 0.5 CPU)

  Which template would you like to deploy?"

Admin: "Claude Code, give me 3 of them"

Orchestrator: "Architecture mode for these 3 Claude Code agents:
  🔒 Isolated — Each agent runs independently, no inter-agent communication
  🤝 Collaborative — Agents share a network, can exchange data via message bus

  Which mode?"

Admin: "Collaborative"

Orchestrator: "📊 Resource Check:
  • Server: 32GB RAM, 8 cores
  • Currently used: 12GB RAM, 2.4 cores (3 agents running)
  • Available: 20GB RAM, 5.6 cores
  • 3× Claude Code agents need: 6GB RAM, 3 CPU cores
  
  ✅ Recommended: Deploy all 3. You'll still have 14GB RAM and 2.6 cores free.
  
  Shall I proceed?"

Admin: "Yes"

Orchestrator: "✅ Deploying 3 Claude Code agents in collaborative mode...
  • claude-code-01: ✅ Running (container abc123)
  • claude-code-02: ✅ Running (container def456)
  • claude-code-03: ✅ Running (container ghi789)
  
  All 3 agents are healthy and emitting heartbeats. They can communicate
  with each other via the collaborative network.
  
  What would you like them to work on?"
```

### 5.3 Conversational Flow — Task Execution

```
Admin: "Research quantum computing breakthroughs in 2025, then write a 2000-word
        article with code examples"

Orchestrator: "I'll create a pipeline for this:
  📋 Pipeline: quantum-computing-article
  
  Stage 1: 🔍 Researcher agent — Search and summarize quantum computing
           breakthroughs from 2025
  Stage 2: 💻 Claude Code agent — Generate relevant code examples
           (depends on Stage 1)
  Stage 3: ✍️ Writer agent — Compose 2000-word article integrating research
           and code examples (depends on Stages 1 & 2)
  
  Estimated time: 8-12 minutes
  
  Shall I dispatch?"

Admin: "Go"

Orchestrator: "Pipeline dispatched. I'll notify you when it's complete.
  📡 Track progress: Dashboard → Pipelines → quantum-computing-article"

[8 minutes later]

Orchestrator: "✅ Pipeline 'quantum-computing-article' complete!
  
  📄 Final article: 2,147 words with 3 code examples
  📊 Tokens used: 12,400 input / 8,200 output
  ⏱️ Duration: 7m 42s
  
  View the full result in Dashboard → Pipelines → quantum-computing-article
  or I can paste it here."
```

### 5.4 Session & Memory Management

| Agent Persistence | Behavior |
|---|---|
| **Ephemeral** (`persistence.mode: "ephemeral"`) | Container destroyed after task completion. No conversation history retained. Ideal for one-shot tasks. |
| **Stateful** (`persistence.mode: "stateful"`) | Container persists. Conversation history maintained per user session in PostgreSQL. Memory file (`MEMORY.md`) preserved across restarts. Ideal for long-running assistants. |

**Orchestrator's own session management:**
- Maintains a conversation thread per admin session
- Remembers context within a session: "You deployed 3 Claude Code agents earlier. Want me to assign them to this task?"
- Session history stored in Redis with configurable TTL (default: 24 hours)
- Long-term orchestrator memory stored in PostgreSQL (decisions made, patterns learned)

### 5.5 Ollama Cloud Integration

| Setting | Description | Default |
|---|---|---|
| `OLLAMA_HOST` | Cloud endpoint URL for the orchestrator's own LLM | `https://api.ollama.com` |
| `OLLAMA_ORCHESTRATOR_MODEL` | Model used by the orchestrator for reasoning | `llama3.2` |
| `OLLAMA_AGENT_MODEL` | Default model injected into agent containers | `llama3.2` |
| `OLLAMA_FALLBACK_MODEL` | Fallback model on primary failure | `mistral` |
| `OLLAMA_TIMEOUT` | Request timeout in seconds | `30` |
| `OLLAMA_MAX_RETRIES` | Max retry attempts on timeout or 5xx | `3` |

### 5.6 Orchestrator Technical Architecture

```python
# Simplified orchestrator service structure
class OrchestratorService:
    """
    The intelligent brain of Agentic Lab.
    Processes admin commands, decomposes tasks, manages agents.
    """

    async def chat(self, session_id: str, message: str) -> OrchestratorResponse:
        """Main entry point — process an admin message."""
        # 1. Load session context from Redis
        # 2. Classify intent (deploy, task, query, manage)
        # 3. Execute appropriate handler
        # 4. Update session context
        # 5. Return response

    async def deploy_agents(self, template: str, count: int, mode: str) -> list[Agent]:
        """Deploy agents after resource check."""
        # 1. Load template from registry
        # 2. Run resource guard pre-flight
        # 3. Create containers via Docker SDK
        # 4. Wait for health checks
        # 5. Register in PostgreSQL
        # 6. Start heartbeat monitoring

    async def decompose_task(self, prompt: str) -> Pipeline:
        """Break a complex prompt into a pipeline of sub-tasks."""
        # 1. Call Ollama with decomposition meta-prompt
        # 2. Parse JSON pipeline plan
        # 3. Validate dependencies (no cycles)
        # 4. Match tasks to available agents
        # 5. Create pipeline + task records

    async def route_external_message(self, channel: str, user_id: str, message: str):
        """Route messages from external channels to appropriate agents."""
        # 1. Identify target agent (from conversation context or explicit routing)
        # 2. Check user permissions
        # 3. Forward to agent container
        # 4. Return response via originating channel
```

---

## 6. Resource Intelligence Layer

The Resource Intelligence Layer is the operational guardian of Agentic Lab. It continuously observes the host server and every running container, enforces spawn guards, and streams live data to the dashboard at **1-second resolution**.

### 6.1 Host Metrics (psutil — every 1 second)

| Category | Metrics | Source |
|---|---|---|
| **CPU** | Total %, per-core %, frequency, load average (1/5/15 min) | `psutil.cpu_percent`, `cpu_freq`, `getloadavg` |
| **Memory** | Total, used, free, available, swap used, swap % | `psutil.virtual_memory`, `swap_memory` |
| **Disk** | Total, used, free, read/write bytes/s, IOPS | `psutil.disk_usage`, `disk_io_counters` |
| **Network** | Bytes sent/recv per second, packets, errors | `psutil.net_io_counters` |
| **System** | Uptime, process count, open file descriptors | `psutil.boot_time`, `pids` |

### 6.2 Per-Container Metrics (Docker Stats API — every 1 second)

| Metric | Description |
|---|---|
| Container CPU % | Relative to allocated CPU limit |
| Container RAM | Usage vs. allocated limit (MB) |
| Network I/O | Bytes in/out per second |
| Block I/O | Read/write bytes per second |
| Container Status | `running`, `paused`, `stopped`, `OOM-killed` |
| Heartbeat Timestamp | Last time agent sent a ping |
| Template | Which YAML template this container was spawned from |

### 6.3 Spawn Guard — Hard-Block Rules

> **Critical Rule:** If ANY threshold is exceeded when a spawn is requested, the API returns `HTTP 409 Conflict` with a detailed reason and the orchestrator explains why. The container is never created. No override exists (except admin adjusting thresholds in Settings).

| Check | Default Threshold | Block Condition |
|---|---|---|
| Available RAM | Template `resources.memory` + 256MB buffer per agent | Free RAM < sum of requested + buffer |
| CPU Load Average | 1-min load < (core_count × 0.80) | Load average exceeds 80% capacity |
| Disk Space | Template image size + `resources.disk` + 1GB overhead | Available disk insufficient |
| Max Agent Count | Configurable (default: 20) | Running containers >= `MAX_AGENTS` |
| Ollama Reachability | Must respond within 2 seconds | Ollama cloud endpoint unreachable |
| Docker Engine | Docker daemon must be responsive | Docker socket unresponsive |

### 6.4 Smart Capacity Analyzer

The orchestrator uses the capacity analyzer to make recommendations:

```json
{
  "server": {
    "total_ram_gb": 32,
    "used_ram_gb": 12,
    "free_ram_gb": 20,
    "total_cores": 8,
    "cpu_load_pct": 30,
    "free_disk_gb": 280
  },
  "running_agents": 3,
  "max_agents": 20,
  "recommendations": {
    "claude-code": {
      "max_spawnable": 8,
      "recommended": 5,
      "reason": "Leaving 30% headroom for system processes"
    },
    "researcher": {
      "max_spawnable": 16,
      "recommended": 10,
      "reason": "Leaving 30% headroom for system processes"
    },
    "generic": {
      "max_spawnable": 30,
      "recommended": 15,
      "reason": "Capped at MAX_AGENTS=20, minus 3 running"
    }
  }
}
```

### 6.5 Metric Frame Schema (WebSocket — every 1 second)

```json
{
  "type": "metric_frame",
  "ts": 1718000000.123,
  "server": {
    "cpu": { "total": 34.2, "cores": [28.1, 40.3, 30.0, 38.5, 25.0, 42.1, 33.7, 29.8] },
    "memory": { "total_gb": 32, "used_gb": 18.4, "free_gb": 13.6, "swap_pct": 2.1 },
    "disk": { "total_gb": 500, "used_gb": 210, "free_gb": 290, "read_mbs": 12.4, "write_mbs": 8.1 },
    "network": { "sent_mbs": 5.2, "recv_mbs": 11.8, "errors": 0 },
    "agents_running": 6,
    "agents_max": 20
  },
  "agents": [
    {
      "id": "agent_abc123",
      "name": "claude-code-01",
      "template": "claude-code",
      "status": "running",
      "mode": "collaborative",
      "cpu_pct": 12.3,
      "mem_mb": 312,
      "mem_limit_mb": 2048,
      "net_in_kbs": 45.2,
      "net_out_kbs": 12.8,
      "last_heartbeat": 1718000000.001,
      "uptime_seconds": 3621,
      "task_count": 7,
      "current_task": "Reviewing pull request #42"
    }
  ]
}
```

### 6.6 Heartbeat System

Each agent container sends a heartbeat ping to the orchestrator every **5 seconds** via Redis.

| Timeout | Action |
|---|---|
| 0–5s | Normal — heartbeat expected |
| 5–30s | Grace period — heartbeat missed, no action |
| 30s | ⚠️ Warning — agent marked `UNHEALTHY`, alert shown on dashboard |
| 60s | 🛑 Critical — agent marked `ERROR`, container automatically stopped, incident logged |

Heartbeat tracking uses Redis keys with TTL:
```
heartbeat:{agent_id} → timestamp (TTL 30s)
```

When the key expires, the heartbeat monitor triggers the escalation chain.

---

## 7. API Contract

All REST endpoints return JSON. Authentication uses Bearer JWT tokens (admin/operator) or API keys (webhooks/external). OpenAPI docs auto-generated at `/docs`.

### 7.1 Authentication Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `POST` | `/auth/login` | Login with email + password, returns JWT | Public |
| `POST` | `/auth/refresh` | Refresh an expiring JWT | Authenticated |
| `GET` | `/auth/me` | Get current user profile and permissions | Authenticated |
| `POST` | `/auth/api-keys` | Generate an API key for webhook/external access | Admin |
| `DELETE` | `/auth/api-keys/{id}` | Revoke an API key | Admin |

### 7.2 Orchestrator Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `POST` | `/orchestrator/chat` | Send a message to the orchestrator, get AI response | Admin |
| `GET` | `/orchestrator/sessions` | List orchestrator conversation sessions | Admin |
| `GET` | `/orchestrator/sessions/{id}` | Get full conversation history for a session | Admin |
| `DELETE` | `/orchestrator/sessions/{id}` | Delete a session and its history | Admin |
| `POST` | `/orchestrator/deploy` | Direct deploy (skip conversational flow) | Admin |
| `GET` | `/orchestrator/recommendations` | Get deployment recommendations based on current resources | Admin |

### 7.3 Agent Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `GET` | `/agents` | List all agents with status and resource usage | Admin, Operator |
| `POST` | `/agents` | Spawn a new agent (triggers resource guard) | Admin |
| `GET` | `/agents/{id}` | Get single agent details | Admin, Operator |
| `DELETE` | `/agents/{id}` | Stop and remove agent container | Admin |
| `POST` | `/agents/{id}/pause` | Pause a running agent | Admin |
| `POST` | `/agents/{id}/resume` | Resume a paused agent | Admin |
| `POST` | `/agents/{id}/message` | Send a message to an agent and get response | Admin, Operator, User |
| `GET` | `/agents/{id}/logs` | Stream agent container logs (SSE) | Admin |
| `GET` | `/agents/{id}/metrics` | Per-agent performance metrics | Admin, Operator |
| `GET` | `/agents/{id}/memory` | Read agent's persistent memory | Admin |
| `PUT` | `/agents/{id}/memory` | Update agent's persistent memory | Admin |
| `POST` | `/agents/{id}/clone` | Clone an agent with same config | Admin |
| `POST` | `/agents/{id}/upgrade` | Upgrade agent to latest template version | Admin |
| `POST` | `/agents/{id}/rollback` | Rollback agent to previous version | Admin |
| `GET` | `/agents/{id}/history` | Agent version history | Admin |

### 7.4 Template Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `GET` | `/templates` | List all agent templates | Admin, Operator |
| `GET` | `/templates/{name}` | Get single template YAML | Admin |
| `POST` | `/templates` | Upload a new template (YAML body) | Admin |
| `PUT` | `/templates/{name}` | Update an existing template | Admin |
| `DELETE` | `/templates/{name}` | Remove a template | Admin |
| `POST` | `/templates/{name}/validate` | Validate template YAML without saving | Admin |
| `GET` | `/templates/{name}/agents` | List agents spawned from this template | Admin |

### 7.5 Pipeline Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `GET` | `/pipelines` | List all pipelines with status | Admin, Operator |
| `POST` | `/pipelines` | Create a pipeline from a prompt (orchestrator decomposes) | Admin |
| `POST` | `/pipelines/from-dag` | Create a pipeline from an explicit DAG definition | Admin |
| `GET` | `/pipelines/{id}` | Get pipeline details with task graph | Admin, Operator |
| `DELETE` | `/pipelines/{id}` | Cancel a running pipeline | Admin |
| `POST` | `/pipelines/{id}/rerun` | Re-run a completed/failed pipeline | Admin |
| `GET` | `/pipelines/{id}/tasks` | List tasks in a pipeline | Admin, Operator |
| `GET` | `/pipelines/{id}/result` | Get assembled pipeline result | Admin, Operator |

### 7.6 Task Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `GET` | `/tasks` | List tasks (filterable by status, agent, pipeline) | Admin, Operator |
| `GET` | `/tasks/{id}` | Get task details and result | Admin, Operator |
| `POST` | `/tasks/{id}/retry` | Retry a failed task | Admin |

### 7.7 Server & Metrics Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `GET` | `/server/resources` | Current host CPU, RAM, disk, network snapshot | Admin |
| `GET` | `/server/capacity` | Headroom analysis and max spawnable per template | Admin |
| `GET` | `/server/health` | System health check | Public |
| `GET` | `/metrics/history` | Historical metric data (query by time range) | Admin |
| `GET` | `/metrics/prometheus` | Prometheus-compatible scrape endpoint | Internal |
| `WS` | `/ws/metrics` | WebSocket — 1-second metric frames for all agents + server | Admin |
| `WS` | `/ws/agents/{id}` | WebSocket — single agent heartbeat + logs | Admin, Operator |
| `WS` | `/ws/orchestrator` | WebSocket — orchestrator chat (streaming responses) | Admin |

### 7.8 User Management Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `GET` | `/users` | List all users | Admin |
| `POST` | `/users` | Create a new user (operator or external user) | Admin |
| `GET` | `/users/{id}` | Get user details and permissions | Admin |
| `PUT` | `/users/{id}` | Update user role, permissions, or status | Admin |
| `DELETE` | `/users/{id}` | Deactivate a user | Admin |
| `GET` | `/users/{id}/sessions` | List user's conversation sessions | Admin |

### 7.9 Schedule, Webhook, Plugin, & Event Endpoints

| Method | Endpoint | Description | Access |
|---|---|---|---|
| `GET` | `/schedules` | List all scheduled tasks | Admin |
| `POST` | `/schedules` | Create a cron schedule | Admin |
| `PUT` | `/schedules/{id}` | Update a schedule | Admin |
| `DELETE` | `/schedules/{id}` | Delete a schedule | Admin |
| `PATCH` | `/schedules/{id}/toggle` | Enable/disable a schedule | Admin |
| `GET` | `/webhooks` | List webhooks | Admin |
| `POST` | `/webhooks` | Register a webhook | Admin |
| `PUT` | `/webhooks/{id}` | Update webhook | Admin |
| `DELETE` | `/webhooks/{id}` | Delete webhook | Admin |
| `POST` | `/webhooks/{id}/test` | Send a test payload | Admin |
| `POST` | `/webhooks/incoming/{id}` | Receive an incoming webhook (HMAC verified) | External |
| `GET` | `/plugins` | List available plugins | Admin |
| `PATCH` | `/plugins/{name}/toggle` | Enable/disable a plugin | Admin |
| `GET` | `/events` | List system events (filterable) | Admin, Operator |
| `GET` | `/events/export` | Export events as CSV/JSON (date range) | Admin |

---

## 8. Dashboard Design

The Next.js 15 dashboard is the primary control surface for Agentic Lab. It is organized into distinct views, each serving a specific operational concern. The orchestrator chat panel is accessible as a slide-over from every page.

### 8.1 Layout

- **Sidebar** (collapsible): Navigation links to all pages, user avatar, theme toggle
- **Top Bar**: Search, notification bell, capacity indicator badge
- **Orchestrator Panel**: Slide-over chat panel accessible via a floating "AI" button on every page
- **Content Area**: Page-specific content

### 8.2 Overview Page — Command Center

| Component | Description |
|---|---|
| **Server Resource Strip** | Full-width panel: CPU gauge, RAM bar, disk indicator, network sparklines (all real-time) |
| **Capacity Badge** | "Headroom: ~5 more Claude Code agents" with color coding (green/yellow/red) |
| **Agent Grid** | Card-per-agent: name, template icon, status badge, CPU%, RAM usage, heartbeat indicator, current task |
| **Quick Actions** | Spawn Agent button (disabled if resource guard blocks), Bulk Stop, Pause All |
| **Active Pipelines** | Mini timeline of running pipelines with progress bars |
| **System Alerts** | Toast notifications for OOM kills, heartbeat timeouts, spawn blocks, pipeline completions |
| **Recent Events** | Scrolling event feed (last 50 events) |

### 8.3 Agent Management Page

| Feature | Description |
|---|---|
| **Agent Table** | Sortable/filterable table: name, template, status, mode, CPU%, RAM, uptime, tasks completed |
| **Spawn Dialog** | Step-by-step: Template picker → Count selector → Architecture mode → Resource check → Confirm |
| **Bulk Actions** | Select multiple agents → Pause All, Stop All, Upgrade All |
| **Search & Filter** | Filter by template, status, mode, date range |
| **Status Badges** | Color-coded: 🟢 Running, 🟡 Paused, 🔴 Error, ⚪ Stopped, 🔵 Provisioning |

### 8.4 Agent Detail Page

| Section | Description |
|---|---|
| **Header** | Agent name, template badge, status, uptime, container ID |
| **Live Terminal** | Real-time log stream from the container via SSE |
| **Chat Interface** | Send messages to the agent and see responses inline (supports markdown rendering) |
| **Resource Timeline** | Per-agent CPU and RAM charts for configurable time range (5min / 1h / 6h / 24h) |
| **Container Info** | Image, Docker ID, PID count, network mode, allocated limits, volumes |
| **Memory Viewer** | Read/edit the agent's `MEMORY.md` file with preview |
| **Task History** | Table of tasks this agent has executed with status, duration, token usage |
| **Version History** | Previous versions with rollback buttons |

### 8.5 Pipeline Pages

| Page | Description |
|---|---|
| **Pipeline List** | Status tabs (Active / Completed / Failed), progress bars, cancel/rerun buttons |
| **Pipeline Detail** | DAG visualization of tasks with status dots, info panel, token/duration stats, retry failed tasks |
| **Pipeline Builder** | ReactFlow visual editor: drag agent nodes from palette → connect with edges → configure prompts → dispatch |
| **Collaboration View** | Chat-style timeline showing agent-to-agent communication within a pipeline |

### 8.6 Metrics & Monitoring Page

| Feature | Description |
|---|---|
| **Historical Charts** | Recharts line charts with range selectors: 1h / 6h / 24h / 7d for all server metrics |
| **Per-Agent Breakdown** | Sortable table: CPU avg, RAM peak, task count, error rate, uptime |
| **Heatmap** | Agents × time showing CPU intensity (color gradient) |
| **Export** | Download metrics as CSV for a selected time range |

### 8.7 Template Manager Page

| Feature | Description |
|---|---|
| **Template Browser** | Card grid grouped by category, with icon, description, resource defaults |
| **Template Editor** | Monaco YAML editor with validation, preview panel showing parsed config |
| **Upload** | Drag-and-drop YAML upload |
| **Template Stats** | How many agents spawned from each template, avg resource usage |

### 8.8 Settings Page

| Section | Description |
|---|---|
| **Spawn Defaults** | Override default memory, CPU quota, network policy per template |
| **Resource Thresholds** | Configurable guard triggers (RAM headroom, CPU load limit, max agents, disk minimum) |
| **Ollama Config** | Cloud endpoint URL, orchestrator model, agent default model, timeout, retries |
| **Channel Config** | WhatsApp/Telegram enable/disable, bot tokens, admin IDs |
| **User Management** | Create/edit users, assign roles (admin/operator/user), manage API keys |
| **Theme** | Dark/light mode toggle, accent color |
| **Backup** | Manual backup trigger, backup schedule config, restore from backup |

### 8.9 Orchestrator Chat Panel (Slide-Over)

- Accessible from every page via floating "🤖" button in bottom-right
- Full conversational interface with the orchestrator
- Supports markdown rendering, code blocks, tables
- Shows typing indicator during LLM generation
- Session selector dropdown (switch between conversation threads)
- "New Session" button to start fresh context
- Scrollback through conversation history
- Quick action buttons: "Deploy Agent", "Create Pipeline", "System Status"

---

## 9. Agent Lifecycle

Every agent moves through a defined lifecycle managed by the Orchestrator service.

### 9.1 State Machine

```
                    ┌──────────┐
                    │ PENDING  │◄──── POST /agents (spawn requested)
                    └────┬─────┘
                         │ Resource guard passes
                         ▼
                    ┌──────────────┐
                    │ PROVISIONING │◄──── Docker image pull + container create
                    └────┬─────────┘
                         │ Container created
                         ▼
                    ┌──────────┐
                    │ STARTING │◄──── Container started, awaiting health check
                    └────┬─────┘
                         │ Health check passes
                         ▼
              ┌─────►┌─────────┐
              │      │ RUNNING │◄──── Agent healthy, emitting heartbeats
              │      └────┬────┘
              │           │
              │     ┌─────┴──────┐
              │     │            │
              │     ▼            ▼
              │ ┌────────┐  ┌──────────┐
              │ │ PAUSED │  │ STOPPING │──── DELETE /agents/{id}
              │ └───┬────┘  └────┬─────┘
              │     │            │ SIGTERM handled
              │     │            ▼
              └─────┘       ┌─────────┐
                (resume)    │ STOPPED │──── Metadata retained
                            └────┬────┘
                                 │ Cleanup job
                                 ▼
                            ┌─────────┐
                            │ REMOVED │──── Container + data deleted
                            └─────────┘

  ERROR state: entered on OOM kill, heartbeat timeout, or crash
  Can transition to STOPPING (admin stops) or STARTING (auto-restart if configured)
```

### 9.2 State Definitions

| State | Description | Trigger |
|---|---|---|
| `PENDING` | Spawn requested, resource guard check in progress | `POST /agents` |
| `PROVISIONING` | Docker image pulled, container being created | Resource guard passed |
| `STARTING` | Container started, waiting for first health check | Container created |
| `RUNNING` | Agent healthy, emitting heartbeats, ready for tasks | Health check passes |
| `PAUSED` | Container paused (CPU frozen, RAM retained) | `POST /agents/{id}/pause` |
| `STOPPING` | Graceful shutdown signal sent (SIGTERM, 10s grace) | `DELETE /agents/{id}` |
| `STOPPED` | Container exited cleanly, metadata and data retained | SIGTERM handled |
| `ERROR` | Container crashed, OOM killed, or heartbeat timeout exceeded | Runtime failure |
| `REMOVED` | Container and optionally data fully deleted | Cleanup job or explicit removal |

### 9.3 Ephemeral vs. Stateful Lifecycle

| Aspect | Ephemeral Agent | Stateful Agent |
|---|---|---|
| Template setting | `persistence.mode: "ephemeral"` | `persistence.mode: "stateful"` |
| After task completion | Automatically transitions to STOPPING → STOPPED → REMOVED | Remains RUNNING, awaits next task |
| Conversation history | Not retained | Stored in PostgreSQL per user session |
| Memory file | Not used | `MEMORY.md` persisted across restarts |
| Restart on crash | No — container removed | Yes — auto-restart with state recovery |
| Idle timeout | 5 minutes (configurable) → auto-stop | No timeout — runs until admin stops |

---

## 10. Pipeline Engine

The Pipeline Engine enables multi-agent workflows where a complex task is decomposed into a directed acyclic graph (DAG) of sub-tasks, each assigned to a specialized agent.

### 10.1 Pipeline Data Model

```
Pipeline
├── id: UUID
├── name: string
├── user_input: string (original prompt)
├── status: pending | running | completed | failed | cancelled
├── created_by: user_id
├── channel: dashboard | whatsapp | telegram | cli | webhook
├── tasks: Task[]
│   ├── id: UUID
│   ├── pipeline_id: FK
│   ├── agent_id: FK (assigned agent)
│   ├── role: string (required agent role/template)
│   ├── prompt: string (task-specific prompt)
│   ├── depends_on: UUID[] (predecessor task IDs)
│   ├── is_feedback: boolean
│   ├── feedback_for_task: UUID | null
│   ├── status: pending | queued | running | done | failed | skipped
│   ├── result: text | null
│   ├── token_usage: { input: int, output: int }
│   ├── duration_ms: int | null
│   ├── attempts: int
│   └── max_attempts: int (default 3)
├── result: text (assembled final output)
├── template_id: FK | null (if created from template)
└── timestamps: created_at, started_at, completed_at
```

### 10.2 Pipeline Execution Flow

1. **Decomposition**: Orchestrator takes user prompt → calls Ollama with decomposition meta-prompt → returns structured JSON plan
2. **Validation**: Plan validated for cycles (topological sort), valid agent roles, reasonable task count
3. **Dispatch**: Pipeline + task records created in PostgreSQL. Ready tasks (no unmet dependencies) queued to Redis
4. **Execution**: Agent workers pull tasks from Redis queue, execute in Docker containers, write results
5. **Context Building**: When a task's dependencies complete, the context builder injects predecessor results into the task prompt
6. **Feedback Loops**: If a task is marked `is_feedback`, its result is injected back into the source task for revision
7. **Monitoring**: Pipeline monitor polls every 5 seconds. Updates status. Broadcasts progress via WebSocket
8. **Assembly**: When all tasks complete, the assembler collects results in dependency order, calls Ollama to produce cohesive output
9. **Notification**: Final result delivered to admin via originating channel + dashboard notification

### 10.3 Pipeline Templates

Reusable pipeline blueprints with variable substitution:

```yaml
# templates/pipelines/research-article.yaml
apiVersion: agentic-lab/v1
kind: PipelineTemplate
metadata:
  name: research-article
  description: "Research a topic and write an article with code examples"
  category: "content"

spec:
  variables:
    - name: topic
      description: "Research topic"
      required: true
    - name: word_count
      description: "Target word count"
      default: "2000"

  tasks:
    - id: research
      role: researcher
      prompt: "Research {{topic}}. Gather key findings, breakthroughs, and expert opinions."

    - id: code_examples
      role: coder
      prompt: "Based on the research findings, create relevant code examples for {{topic}}."
      dependsOn: [research]

    - id: write_article
      role: writer
      prompt: "Write a {{word_count}}-word article about {{topic}} integrating the research and code examples."
      dependsOn: [research, code_examples]

    - id: review
      role: analyst
      prompt: "Review the article for accuracy, clarity, and completeness. Suggest improvements."
      dependsOn: [write_article]
      isFeedback: true
      feedbackFor: write_article
```

### 10.4 Visual DAG Builder

The dashboard includes a ReactFlow-based visual pipeline builder:

1. **Node Palette** (left sidebar): Draggable agent role nodes (Researcher, Coder, Writer, Analyst, Custom)
2. **Canvas**: Drop nodes, connect them with edges (drag from output handle → input handle)
3. **Node Config Panel** (right sidebar): Click a node → configure prompt, select specific agent, set priority
4. **Feedback Edges**: Hold Shift + drag to create feedback/revision edges (dashed lines)
5. **Validation**: Real-time cycle detection (highlight problematic edges in red)
6. **Test Run**: Click "Dispatch" to execute the pipeline immediately
7. **Save as Template**: Save the visual pipeline as a reusable YAML template

---

## 11. Channel Integrations

Agentic Lab supports 5 input channels. The admin controls the system primarily from the Dashboard, but external operators and users can interact with published agents through messaging channels.

### 11.1 Channel Architecture

```
┌─────────────────────────────────────────────────────────┐
│  WhatsApp │ Telegram │ CLI │ Web Dashboard │ Webhooks   │
└──────────────────────┬──────────────────────────────────┘
                       │
                       ▼
┌──────────────────────────────────────────────────────────┐
│                   Channel Router                         │
│  • Authenticates user (role lookup)                      │
│  • Admin commands → Orchestrator                         │
│  • User messages → Target agent (based on routing rules) │
│  • Rate limiting per user tier                           │
│  • Message logging to PostgreSQL                         │
└──────────────────────┬──────────────────────────────────┘
                       │
           ┌───────────┼───────────┐
           ▼           ▼           ▼
     Orchestrator   Agent A    Agent B
```

### 11.2 Channel Specifications

| Channel | Adapter | Key Features | Access Tiers |
|---|---|---|---|
| **Dashboard** | Native (Next.js) | Full UI, orchestrator chat, real-time metrics, pipeline builder | Admin, Operator |
| **WhatsApp** | Node.js sidecar (Baileys) | QR auth, message routing, file sending, admin `/commands`, 4000-char splitting | Admin, Operator, User |
| **Telegram** | Python (`python-telegram-bot`) | Bot with inline keyboards, live progress editing, `/start`, `/agents`, `/run`, `/create` | Admin, Operator, User |
| **CLI** | Python (`typer` + `rich`) | Agent/pipeline/template CRUD, watch mode, event streaming, rich tables and spinners | Admin |
| **Webhooks** | FastAPI routes | Incoming (HMAC-SHA256 verified), outgoing (retry with exponential backoff), GitHub adapter | External systems |

### 11.3 Message Routing Rules

| Condition | Route To |
|---|---|
| Message starts with `/` (command prefix) | Admin command handler |
| Message from admin in orchestrator context | Orchestrator service |
| Message from user with active agent session | Assigned agent container |
| Message from user without agent session | Default agent or orchestrator (based on config) |
| Webhook payload with `agent_id` field | Specified agent directly |

### 11.4 WhatsApp Sidecar Architecture

Since Baileys requires Node.js, WhatsApp runs as a lightweight sidecar container:

```
┌───────────────────────┐     HTTP/Redis     ┌─────────────────────┐
│  WhatsApp Sidecar     │◄──────────────────►│  FastAPI Backend     │
│  (Node.js + Baileys)  │                    │  (Python)            │
│                       │                    │                      │
│  • QR code auth       │  POST /internal/   │  • Channel Router    │
│  • Message receive    │  whatsapp/message  │  • Orchestrator      │
│  • Message send       │                    │  • Agent routing     │
│  • File handling      │  Redis pub/sub     │  • Rate limiting     │
│  • Auto-reconnect     │  wa:incoming       │  • Logging           │
└───────────────────────┘  wa:outgoing       └─────────────────────┘
```

### 11.5 Notification Service

The notification service handles outbound messages from agents and the orchestrator to users:

| Event | Default Channels | Customizable |
|---|---|---|
| Pipeline complete | Originating channel + Dashboard | Yes |
| Pipeline failed | Originating channel + Dashboard + Admin WhatsApp | Yes |
| Agent error (heartbeat timeout) | Dashboard + Admin Telegram | Yes |
| Spawn blocked (resource guard) | Dashboard | No |
| Scheduled report | Admin Telegram | Yes |
| System alert | All admin channels | Yes |

**Quiet Hours**: Configurable window (e.g., 22:00–07:00) where non-critical notifications are queued until morning.

---

## 12. Database Schema

PostgreSQL 16 with Alembic migrations. All timestamps are UTC `TIMESTAMPTZ`. UUIDs are `gen_random_uuid()`.

### 12.1 Core Tables

#### `users`
```sql
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           VARCHAR(255) UNIQUE NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    display_name    VARCHAR(100) NOT NULL,
    role            VARCHAR(20) NOT NULL DEFAULT 'user',  -- admin | operator | user
    status          VARCHAR(20) NOT NULL DEFAULT 'active', -- active | suspended | deactivated
    permissions     JSONB NOT NULL DEFAULT '{}',
    channel_ids     JSONB NOT NULL DEFAULT '{}',  -- {"whatsapp": "jid", "telegram": "chat_id"}
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `agents`
```sql
CREATE TABLE agents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(100) NOT NULL,
    template_name   VARCHAR(100) NOT NULL,       -- references YAML template
    template_version VARCHAR(20) NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'pending',
    mode            VARCHAR(20) NOT NULL DEFAULT 'isolated', -- isolated | collaborative
    container_id    VARCHAR(100),                 -- Docker container ID
    config_override JSONB NOT NULL DEFAULT '{}',  -- resource/setting overrides
    persistence     VARCHAR(20) NOT NULL DEFAULT 'stateful',
    version         INTEGER NOT NULL DEFAULT 1,
    spawned_by      UUID REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_heartbeat  TIMESTAMPTZ,
    last_active_at  TIMESTAMPTZ,
    task_count      INTEGER NOT NULL DEFAULT 0,
    metadata        JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX idx_agents_status ON agents(status);
CREATE INDEX idx_agents_template ON agents(template_name);
```

#### `agent_versions`
```sql
CREATE TABLE agent_versions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id        UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    version         INTEGER NOT NULL,
    template_name   VARCHAR(100) NOT NULL,
    template_version VARCHAR(20) NOT NULL,
    config_override JSONB NOT NULL DEFAULT '{}',
    change_reason   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_agent_versions_agent ON agent_versions(agent_id);
```

#### `pipelines`
```sql
CREATE TABLE pipelines (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(200),
    user_input      TEXT NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'pending',
    channel         VARCHAR(20) NOT NULL,         -- dashboard | whatsapp | telegram | cli | webhook
    channel_user_id VARCHAR(200),
    template_id     UUID REFERENCES pipeline_templates(id),
    result          TEXT,
    created_by      UUID REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ
);
CREATE INDEX idx_pipelines_status ON pipelines(status);
CREATE INDEX idx_pipelines_created_by ON pipelines(created_by);
```

#### `tasks`
```sql
CREATE TABLE tasks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_id     UUID NOT NULL REFERENCES pipelines(id) ON DELETE CASCADE,
    agent_id        UUID REFERENCES agents(id),
    role            VARCHAR(50) NOT NULL,
    prompt          TEXT NOT NULL,
    depends_on      UUID[] DEFAULT '{}',
    is_feedback     BOOLEAN NOT NULL DEFAULT FALSE,
    feedback_for    UUID REFERENCES tasks(id),
    status          VARCHAR(20) NOT NULL DEFAULT 'pending',
    priority        INTEGER NOT NULL DEFAULT 5,
    result          TEXT,
    token_input     INTEGER DEFAULT 0,
    token_output    INTEGER DEFAULT 0,
    duration_ms     INTEGER,
    attempts        INTEGER NOT NULL DEFAULT 0,
    max_attempts    INTEGER NOT NULL DEFAULT 3,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ
);
CREATE INDEX idx_tasks_pipeline ON tasks(pipeline_id);
CREATE INDEX idx_tasks_agent_status ON tasks(agent_id, status);
CREATE INDEX idx_tasks_status ON tasks(status);
```

#### `events`
```sql
CREATE TABLE events (
    id              BIGSERIAL PRIMARY KEY,
    event_type      VARCHAR(50) NOT NULL,         -- agent.spawned, task.completed, pipeline.failed, etc.
    source          VARCHAR(50) NOT NULL,          -- orchestrator, agent:{id}, system, channel:{type}
    pipeline_id     UUID REFERENCES pipelines(id),
    task_id         UUID REFERENCES tasks(id),
    agent_id        UUID REFERENCES agents(id),
    user_id         UUID REFERENCES users(id),
    data            JSONB NOT NULL DEFAULT '{}',
    ts              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_events_type ON events(event_type);
CREATE INDEX idx_events_ts ON events(ts);
CREATE INDEX idx_events_agent ON events(agent_id);
CREATE INDEX idx_events_pipeline ON events(pipeline_id);
```

#### `agent_metrics`
```sql
CREATE TABLE agent_metrics (
    id              BIGSERIAL PRIMARY KEY,
    agent_id        UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    task_id         UUID REFERENCES tasks(id),
    duration_ms     INTEGER NOT NULL,
    token_input     INTEGER NOT NULL DEFAULT 0,
    token_output    INTEGER NOT NULL DEFAULT 0,
    model_used      VARCHAR(50),
    used_fallback   BOOLEAN NOT NULL DEFAULT FALSE,
    success         BOOLEAN NOT NULL DEFAULT TRUE,
    ts              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_agent_metrics_agent ON agent_metrics(agent_id);
CREATE INDEX idx_agent_metrics_ts ON agent_metrics(ts);
```

#### `pipeline_templates`
```sql
CREATE TABLE pipeline_templates (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(100) UNIQUE NOT NULL,
    description     TEXT,
    category        VARCHAR(50),
    plan            JSONB NOT NULL,               -- DAG definition
    variables       JSONB NOT NULL DEFAULT '[]',   -- variable definitions
    use_count       INTEGER NOT NULL DEFAULT 0,
    created_by      UUID REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `schedules`
```sql
CREATE TABLE schedules (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(100) NOT NULL,
    agent_id        UUID REFERENCES agents(id),
    cron            VARCHAR(100) NOT NULL,
    prompt          TEXT NOT NULL,
    channel         VARCHAR(20) NOT NULL DEFAULT 'system',
    channel_user_id VARCHAR(200),
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    last_run_at     TIMESTAMPTZ,
    next_run_at     TIMESTAMPTZ,
    run_count       INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_schedules_enabled ON schedules(enabled);
```

#### `messages`
```sql
CREATE TABLE messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    channel         VARCHAR(20) NOT NULL,
    channel_user_id VARCHAR(200) NOT NULL,
    user_id         UUID REFERENCES users(id),
    agent_id        UUID REFERENCES agents(id),
    direction       VARCHAR(10) NOT NULL,         -- inbound | outbound
    content         TEXT NOT NULL,
    pipeline_id     UUID REFERENCES pipelines(id),
    metadata        JSONB NOT NULL DEFAULT '{}',
    ts              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_messages_channel_user ON messages(channel, channel_user_id);
CREATE INDEX idx_messages_agent ON messages(agent_id);
CREATE INDEX idx_messages_ts ON messages(ts);
```

#### `orchestrator_sessions`
```sql
CREATE TABLE orchestrator_sessions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id),
    title           VARCHAR(200),
    messages        JSONB NOT NULL DEFAULT '[]',   -- [{role, content, ts}]
    context         JSONB NOT NULL DEFAULT '{}',   -- session context for orchestrator
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_orch_sessions_user ON orchestrator_sessions(user_id);
```

#### `webhooks`
```sql
CREATE TABLE webhooks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(100) NOT NULL,
    url             VARCHAR(500) NOT NULL,
    events          VARCHAR[] NOT NULL,            -- event types to trigger on
    secret          VARCHAR(200) NOT NULL,
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    last_triggered  TIMESTAMPTZ,
    created_by      UUID REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `tool_plugins`
```sql
CREATE TABLE tool_plugins (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(100) UNIQUE NOT NULL,
    description     TEXT,
    entry_point     VARCHAR(200) NOT NULL,
    config          JSONB NOT NULL DEFAULT '{}',
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `system_settings`
```sql
CREATE TABLE system_settings (
    key             VARCHAR(100) PRIMARY KEY,
    value           JSONB NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 12.2 Table Summary

| Table | Purpose | Row Growth |
|---|---|---|
| `users` | User accounts and permissions | Low (< 100) |
| `agents` | Active and historical agent registry | Medium (< 1000) |
| `agent_versions` | Agent version history for rollback | Medium |
| `pipelines` | Pipeline execution records | Medium-High |
| `tasks` | Individual task records within pipelines | High |
| `events` | Append-only audit log (auto-archived after 90 days) | Very High |
| `agent_metrics` | Per-task performance data | Very High |
| `pipeline_templates` | Reusable pipeline blueprints | Low |
| `schedules` | Cron-based recurring tasks | Low |
| `messages` | Multi-channel conversation history | High |
| `orchestrator_sessions` | Admin conversation threads with orchestrator | Medium |
| `webhooks` | Webhook registrations | Low |
| `tool_plugins` | Plugin registry | Low |
| `system_settings` | Runtime configuration overrides | Low |

---

## 13. Plugin System

The Plugin System extends agent capabilities beyond their built-in tools. Plugins are Python modules that agents can invoke during task execution. They are hot-reloadable — add, update, or remove a plugin file and it takes effect immediately.

### 13.1 Plugin Interface

```python
# plugins/base.py
from abc import ABC, abstractmethod
from pydantic import BaseModel

class PluginResult(BaseModel):
    success: bool
    output: str
    metadata: dict = {}

class BasePlugin(ABC):
    """Base class for all Agentic Lab plugins."""

    name: str
    description: str
    version: str = "1.0.0"

    @abstractmethod
    async def execute(self, params: dict) -> PluginResult:
        """Execute the plugin with given parameters."""
        ...

    def get_schema(self) -> dict:
        """Return JSON schema describing accepted parameters."""
        return {}
```

### 13.2 Plugin Lifecycle

| Stage | Description |
|---|---|
| **Discovery** | On startup, scan `plugins/` directory for Python modules with a `plugin` attribute |
| **Registration** | Each discovered plugin is registered in `tool_plugins` table and loaded into memory |
| **Validation** | Plugin must implement `BasePlugin` interface and pass schema validation |
| **Execution** | Agent output contains `<plugin_call name="http_request">{"url":"..."}</plugin_call>` → parsed by plugin bridge → routed to plugin → result returned to agent |
| **Hot-Reload** | File watcher monitors `plugins/` directory. On change: re-import module, replace in registry |
| **Toggle** | Admin enables/disables plugins via API or Dashboard without removing files |

### 13.3 Built-in Plugins

| Plugin | File | Description |
|---|---|---|
| `http_request` | `http-request.py` | HTTP GET/POST with configurable timeout (30s default), header support |
| `json_transform` | `json-transform.py` | JMESPath operations: extract, pick, flatten, keys, values |
| `send_email` | `send-email.py` | SMTP email via configurable provider |
| `file_ops` | `file-ops.py` | Safe file operations within agent workspace (read, write, list, delete) |
| `shell_exec` | `shell-exec.py` | Execute whitelisted shell commands inside agent container |

### 13.4 Plugin Bridge (Agent Output Parsing)

When an agent's LLM output contains a plugin call tag, the plugin bridge intercepts and executes:

```
Agent LLM Output:
  "I need to fetch the API data.
  <plugin_call name="http_request">{"url": "https://api.example.com/data", "method": "GET"}</plugin_call>"

Plugin Bridge:
  1. Parse XML-style tags from output
  2. Look up "http_request" in plugin registry
  3. Validate params against plugin schema
  4. Execute plugin.execute(params)
  5. Inject result back into agent context

Result injected:
  "<plugin_result name="http_request">{"status": 200, "body": {...}}</plugin_result>"
```

### 13.5 Plugin Security

- Plugins run in the FastAPI process, not inside agent containers
- Plugins have no access to agent container filesystems
- Network-accessing plugins (http_request) respect a configurable URL allowlist
- Email plugin requires explicit SMTP config in environment variables
- All plugin executions are logged to the `events` table

---

## 14. Project Folder Structure

```
agentic-lab/
├── apps/
│   ├── api/                                # FastAPI backend (Python)
│   │   ├── main.py                         # App entry, router registration, lifespan
│   │   ├── core/
│   │   │   ├── config.py                   # Pydantic settings (env vars, defaults)
│   │   │   ├── security.py                 # JWT auth, password hashing, API key validation
│   │   │   ├── database.py                 # SQLAlchemy async engine + session factory
│   │   │   ├── redis_client.py             # Async Redis singleton (pub/sub, cache, queue)
│   │   │   ├── docker_client.py            # Docker SDK singleton (container lifecycle)
│   │   │   └── dependencies.py             # FastAPI dependency injection (current_user, db_session)
│   │   ├── models/                         # SQLAlchemy ORM models
│   │   │   ├── user.py
│   │   │   ├── agent.py
│   │   │   ├── pipeline.py
│   │   │   ├── task.py
│   │   │   ├── event.py
│   │   │   ├── schedule.py
│   │   │   ├── message.py
│   │   │   ├── webhook.py
│   │   │   └── plugin.py
│   │   ├── schemas/                        # Pydantic request/response schemas
│   │   │   ├── auth.py
│   │   │   ├── agent.py
│   │   │   ├── pipeline.py
│   │   │   ├── template.py
│   │   │   ├── metrics.py
│   │   │   └── common.py
│   │   ├── routers/                        # FastAPI route handlers
│   │   │   ├── auth.py                     # Login, refresh, API keys
│   │   │   ├── orchestrator.py             # Chat, sessions, deploy, recommendations
│   │   │   ├── agents.py                   # CRUD, spawn, stop, pause, message, clone
│   │   │   ├── templates.py                # YAML template CRUD, validate
│   │   │   ├── pipelines.py                # CRUD, from-dag, rerun, results
│   │   │   ├── tasks.py                    # List, detail, retry
│   │   │   ├── metrics.py                  # WebSocket, history, Prometheus
│   │   │   ├── server.py                   # Resources, capacity, health
│   │   │   ├── users.py                    # User management CRUD
│   │   │   ├── schedules.py                # Schedule CRUD + toggle
│   │   │   ├── webhooks.py                 # Webhook CRUD + test + incoming receiver
│   │   │   ├── plugins.py                  # Plugin list + toggle
│   │   │   └── events.py                   # Event log + export
│   │   ├── services/                       # Business logic layer
│   │   │   ├── orchestrator.py             # Intelligent orchestrator (Ollama-powered brain)
│   │   │   ├── agent_manager.py            # Agent lifecycle: spawn, stop, pause, resume
│   │   │   ├── template_registry.py        # YAML template discovery, parsing, validation
│   │   │   ├── resource_guard.py           # Pre-flight resource check + capacity analysis
│   │   │   ├── metrics_collector.py        # psutil + Docker stats → Redis (1s loop)
│   │   │   ├── heartbeat_monitor.py        # Per-agent heartbeat tracking + TTL
│   │   │   ├── pipeline_engine.py          # Decompose, dispatch, monitor, assemble
│   │   │   ├── task_queue.py               # Redis-backed task queue management
│   │   │   ├── channel_router.py           # Route messages to orchestrator or agents
│   │   │   ├── notification_service.py     # Multi-channel notification delivery
│   │   │   └── plugin_manager.py           # Plugin discovery, registry, execution, hot-reload
│   │   ├── workers/                        # Background workers
│   │   │   ├── agent_worker.py             # Polls tasks, executes in Docker, records metrics
│   │   │   ├── pipeline_monitor.py         # Polls pipeline completion every 5s
│   │   │   ├── maintenance.py              # DB backups, cleanup, VACUUM
│   │   │   ├── alert_engine.py             # Alert rules evaluation
│   │   │   └── report_generator.py         # Daily/weekly/error reports
│   │   ├── channels/                       # Channel adapters
│   │   │   ├── telegram_adapter.py         # python-telegram-bot integration
│   │   │   ├── webhook_adapter.py          # Incoming/outgoing webhook handling
│   │   │   └── cli_adapter.py              # Typer CLI commands
│   │   ├── migrations/                     # Alembic migration scripts
│   │   │   ├── env.py
│   │   │   └── versions/
│   │   ├── alembic.ini
│   │   ├── requirements.txt
│   │   └── Dockerfile
│   │
│   ├── dashboard/                          # Next.js 15 frontend
│   │   ├── app/
│   │   │   ├── layout.tsx                  # Root layout with sidebar + orchestrator panel
│   │   │   ├── page.tsx                    # Overview — command center
│   │   │   ├── agents/
│   │   │   │   ├── page.tsx                # Agent management table
│   │   │   │   └── [id]/page.tsx           # Agent detail (terminal, chat, metrics)
│   │   │   ├── pipelines/
│   │   │   │   ├── page.tsx                # Pipeline list with status tabs
│   │   │   │   ├── [id]/page.tsx           # Pipeline detail with DAG view
│   │   │   │   └── builder/page.tsx        # Visual DAG pipeline builder
│   │   │   ├── metrics/page.tsx            # Historical metrics with range selectors
│   │   │   ├── templates/page.tsx          # Template browser + YAML editor
│   │   │   ├── settings/page.tsx           # System settings
│   │   │   ├── users/page.tsx              # User management
│   │   │   └── login/page.tsx              # Login page
│   │   ├── components/
│   │   │   ├── layout/
│   │   │   │   ├── Sidebar.tsx
│   │   │   │   ├── TopBar.tsx
│   │   │   │   └── OrchestratorPanel.tsx   # Slide-over AI chat panel
│   │   │   ├── server/
│   │   │   │   ├── CpuGauge.tsx
│   │   │   │   ├── MemoryBar.tsx
│   │   │   │   ├── DiskIndicator.tsx
│   │   │   │   ├── NetworkSparkline.tsx
│   │   │   │   └── CapacityBadge.tsx
│   │   │   ├── agents/
│   │   │   │   ├── AgentCard.tsx
│   │   │   │   ├── AgentTable.tsx
│   │   │   │   ├── SpawnDialog.tsx
│   │   │   │   ├── StatusBadge.tsx
│   │   │   │   ├── AgentTerminal.tsx
│   │   │   │   └── AgentChat.tsx
│   │   │   ├── pipelines/
│   │   │   │   ├── PipelineCard.tsx
│   │   │   │   ├── DAGViewer.tsx
│   │   │   │   ├── PipelineBuilder.tsx     # ReactFlow canvas
│   │   │   │   ├── NodePalette.tsx
│   │   │   │   └── CollaborationView.tsx
│   │   │   ├── charts/
│   │   │   │   ├── RealtimeLineChart.tsx
│   │   │   │   ├── HeatmapGrid.tsx
│   │   │   │   └── MetricGauge.tsx
│   │   │   ├── orchestrator/
│   │   │   │   ├── ChatMessage.tsx
│   │   │   │   ├── ChatInput.tsx
│   │   │   │   └── SessionSelector.tsx
│   │   │   └── ui/                         # shadcn/ui primitives
│   │   ├── hooks/
│   │   │   ├── useWebSocket.ts             # WebSocket connection + metric frame parser
│   │   │   ├── useServerMetrics.ts         # Server resource state
│   │   │   ├── useAgents.ts                # Agent list and CRUD operations
│   │   │   ├── useOrchestrator.ts          # Orchestrator chat state
│   │   │   └── useAuth.ts                  # JWT auth state
│   │   ├── lib/
│   │   │   ├── api.ts                      # REST client (fetch wrapper + Bearer auth)
│   │   │   └── types.ts                    # Shared TypeScript types
│   │   ├── stores/
│   │   │   ├── agentStore.ts               # Zustand store for agents
│   │   │   ├── metricsStore.ts             # Zustand store for server + container metrics
│   │   │   └── orchestratorStore.ts        # Zustand store for orchestrator chat
│   │   ├── package.json
│   │   ├── tailwind.config.ts
│   │   ├── next.config.ts
│   │   └── Dockerfile
│   │
│   └── whatsapp-sidecar/                   # Node.js WhatsApp adapter
│       ├── src/
│       │   ├── index.ts                    # Baileys connection + QR auth
│       │   ├── message-handler.ts          # Parse incoming, route to API
│       │   └── sender.ts                   # Send outgoing messages + files
│       ├── package.json
│       └── Dockerfile
│
├── templates/                              # Agent + pipeline YAML templates
│   ├── agents/
│   │   ├── openclaw.yaml
│   │   ├── nanoclaw.yaml
│   │   ├── claude-code.yaml
│   │   ├── codex.yaml
│   │   ├── researcher.yaml
│   │   ├── writer.yaml
│   │   ├── analyst.yaml
│   │   └── generic.yaml
│   └── pipelines/
│       ├── research-article.yaml
│       ├── code-review.yaml
│       └── data-analysis.yaml
│
├── plugins/                                # Hot-reloadable agent plugins
│   ├── base.py                             # BasePlugin ABC
│   ├── http_request.py
│   ├── json_transform.py
│   ├── send_email.py
│   ├── file_ops.py
│   └── shell_exec.py
│
├── infra/
│   ├── docker/
│   │   ├── compose.dev.yml                 # Dev: api + dashboard + postgres + redis + prometheus
│   │   └── compose.prod.yml                # Prod: + caddy + grafana + whatsapp sidecar
│   ├── caddy/
│   │   └── Caddyfile                       # Reverse proxy + automatic TLS
│   ├── prometheus/
│   │   └── prometheus.yml                  # Scrape config
│   └── grafana/
│       └── dashboards/                     # Pre-built dashboard JSONs
│           ├── host-overview.json
│           ├── agent-metrics.json
│           └── pipeline-metrics.json
│
├── scripts/
│   ├── setup.sh                            # First-time setup script
│   ├── seed.py                             # Seed admin user + default templates
│   └── backup.sh                           # Database backup script
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── conftest.py
│
├── .env.example
├── .gitignore
├── PRD.md                                  # This document
└── README.md
```

---

## 15. Build Roadmap — 12 Phases

Each phase produces a fully testable deliverable before the next begins. Every phase has a concrete milestone with pass/fail validation.

---

### Phase 1 — Foundation

**Goal:** Establish the monorepo, core services, database, and dev infrastructure. Everything subsequent builds on this.

**Blocks:** All subsequent phases

#### Tasks

- [ ] **1.1** Initialize monorepo structure (`apps/api/`, `apps/dashboard/`, `infra/`, `templates/`, `plugins/`)
- [ ] **1.2** FastAPI skeleton: `main.py` with app factory, lifespan events, CORS middleware, `/health` endpoint
- [ ] **1.3** Pydantic settings: `core/config.py` — loads all env vars with defaults and validation
- [ ] **1.4** PostgreSQL setup: `core/database.py` — SQLAlchemy async engine, session factory, connection pool
- [ ] **1.5** Alembic init: `alembic.ini` + `migrations/env.py` — first migration creates all 14 tables from Section 12
- [ ] **1.6** Redis client: `core/redis_client.py` — async singleton with pub/sub helper, connection pool
- [ ] **1.7** Docker SDK: `core/docker_client.py` — singleton wrapping `docker.DockerClient`, test container create/start/stop
- [ ] **1.8** JWT auth: `core/security.py` — password hashing (bcrypt), JWT encode/decode, API key validation
- [ ] **1.9** Auth router: `routers/auth.py` — login, refresh, `/auth/me`, API key CRUD
- [ ] **1.10** Dependency injection: `core/dependencies.py` — `get_db`, `get_current_user`, `require_admin`
- [ ] **1.11** Next.js 15 shell: app router, root layout, TailwindCSS v4, shadcn/ui init, login page
- [ ] **1.12** Dashboard auth: `useAuth` hook, Bearer token in fetch wrapper, redirect on 401
- [ ] **1.13** Docker Compose dev stack: `compose.dev.yml` — api, dashboard, postgres, redis, prometheus
- [ ] **1.14** `.env.example` with all variables documented
- [ ] **1.15** Seed script: `scripts/seed.py` — creates admin user and loads default agent templates
- [ ] **1.16** Unit tests: auth endpoints, database connection, Redis connection, Docker SDK connection

**Milestone:** `docker compose up` starts all services. API `/health` returns 200. Admin can login via Dashboard and see empty shell. All 14 tables exist in PostgreSQL.

**Validation Checklist:**
- [ ] `POST /auth/login` returns JWT for seeded admin
- [ ] `GET /auth/me` returns admin profile with Bearer token
- [ ] PostgreSQL has 14 tables with correct schema
- [ ] Redis PING returns PONG
- [ ] Docker SDK can list containers
- [ ] Dashboard renders login page, accepts token, shows empty layout

---

### Phase 2 — Agent Template System

**Goal:** Implement the YAML-based template registry and agent CRUD with Docker container provisioning.

**Blocks:** P3, P4, P7

#### Tasks

- [ ] **2.1** Template schema: Pydantic model for the YAML template format (Section 4.1)
- [ ] **2.2** Template registry service: `services/template_registry.py` — discover, load, validate, cache YAML templates from `templates/agents/`
- [ ] **2.3** File watcher: auto-discover new/updated templates (watchdog or polling)
- [ ] **2.4** Built-in templates: Create 8 YAML files (openclaw, nanoclaw, claude-code, codex, researcher, writer, analyst, generic)
- [ ] **2.5** Agent manager service: `services/agent_manager.py` — spawn, stop, pause, resume, clone, upgrade, rollback
- [ ] **2.6** Docker container provisioning: translate YAML template → Docker container config (image, resources, network, volumes, security)
- [ ] **2.7** Architecture modes: implement `isolated` (network=none + egress rules) and `collaborative` (shared bridge) network policies
- [ ] **2.8** Agent version history: on config change, save previous version to `agent_versions` table
- [ ] **2.9** Template router: `routers/templates.py` — list, get, create, update, delete, validate
- [ ] **2.10** Agent router: `routers/agents.py` — CRUD, spawn, stop, pause, resume, clone, upgrade, rollback, history
- [ ] **2.11** SQLAlchemy models: `models/agent.py` (Agent + AgentVersion ORM)
- [ ] **2.12** Pydantic schemas: `schemas/agent.py`, `schemas/template.py`
- [ ] **2.13** Dashboard: Template browser page — card grid with category filter, click to view YAML
- [ ] **2.14** Dashboard: Agent management page — table with status badges, spawn dialog (template picker → count → mode → confirm)
- [ ] **2.15** Unit tests: template parsing, agent spawn/stop, Docker container lifecycle, version history

**Milestone:** Admin opens Dashboard → Template browser shows 8 templates → Clicks "Spawn" → Selects Claude Code template → Chooses isolated mode → Container runs with correct Docker config → Agent appears in agent table with "Running" status.

**Validation Checklist:**
- [ ] All 8 YAML templates load and validate without error
- [ ] `POST /agents` with a valid template spawns a Docker container
- [ ] Container has correct resource limits, network mode, security constraints
- [ ] `DELETE /agents/{id}` stops and removes the container
- [ ] `POST /agents/{id}/pause` and `/resume` work correctly
- [ ] Agent version history records changes
- [ ] Dashboard template browser renders all templates
- [ ] Dashboard spawn dialog creates agent end-to-end

---

### Phase 3 — Resource Intelligence Layer

**Goal:** 1-second resolution telemetry for host and containers, spawn guard with hard-block rules, capacity analyzer, WebSocket metric streaming.

**Blocks:** P4, P5

#### Tasks

- [ ] **3.1** Metrics collector: `services/metrics_collector.py` — async loop using psutil every 1 second: CPU (total, per-core), RAM, disk, network
- [ ] **3.2** Docker stats collector: parallel async loop streaming Docker stats for all agent containers every 1 second
- [ ] **3.3** Redis publish: push combined metric frames (server + all agents) to Redis channel `metrics:live` every 1 second
- [ ] **3.4** Metric frame schema: implement the JSON schema from Section 6.5
- [ ] **3.5** Resource guard: `services/resource_guard.py` — pre-flight checks (RAM, CPU, disk, max agents, Ollama, Docker) against configurable thresholds
- [ ] **3.6** Capacity analyzer: given current resources and a template, calculate max spawnable count with 30% headroom recommendation
- [ ] **3.7** WebSocket endpoint: `routers/metrics.py` — `/ws/metrics` subscribes to Redis `metrics:live`, broadcasts to connected dashboard clients
- [ ] **3.8** Per-agent WebSocket: `/ws/agents/{id}` — single agent heartbeat + log stream
- [ ] **3.9** Server endpoints: `GET /server/resources`, `GET /server/capacity`, `GET /server/health`
- [ ] **3.10** Metrics history: store 1-minute aggregates in PostgreSQL, `GET /metrics/history` with time range query
- [ ] **3.11** Prometheus endpoint: `/metrics/prometheus` exposing key gauges and counters
- [ ] **3.12** Dashboard: Server resource strip component (CpuGauge, MemoryBar, DiskIndicator, NetworkSparkline)
- [ ] **3.13** Dashboard: CapacityBadge component showing headroom per template
- [ ] **3.14** Dashboard: `useWebSocket` hook connecting to `/ws/metrics`, parsing frames, updating Zustand store
- [ ] **3.15** Dashboard: `useServerMetrics` hook providing reactive server state
- [ ] **3.16** Unit tests: metric collection, spawn guard thresholds, capacity calculations

**Milestone:** Dashboard shows live server CPU/RAM/disk/network updating every second. Attempt to spawn more agents than resources allow → API returns 409 with detailed reason → Spawn button shows disabled state with explanation.

**Validation Checklist:**
- [ ] Metric frames arrive via WebSocket at 1-second intervals
- [ ] Server resource strip shows accurate real-time data
- [ ] Spawn guard blocks when RAM, CPU, disk, or agent count threshold exceeded
- [ ] `GET /server/capacity` returns correct max-spawnable per template
- [ ] Prometheus endpoint returns scrapeable metrics
- [ ] Metrics history stores and retrieves 1-minute aggregates

---

### Phase 4 — Intelligent Orchestrator

**Goal:** The AI brain — Ollama-powered orchestrator that converses with admin, guides deployment, decomposes tasks, manages sessions.

**Blocks:** P5, P6

#### Tasks

- [ ] **4.1** Ollama client: `httpx`-based async client for Ollama cloud API — chat completions, model list, streaming
- [ ] **4.2** Orchestrator service: `services/orchestrator.py` — main `chat()` method implementing the conversational flow
- [ ] **4.3** Intent classification: parse admin messages into intents — deploy, task, query, manage, settings
- [ ] **4.4** Deployment flow: template selection → architecture mode → resource check → recommendation → confirmation → spawn (Section 5.2)
- [ ] **4.5** Task decomposition: prompt → Ollama meta-prompt → structured JSON pipeline plan → validation (no cycles, valid roles)
- [ ] **4.6** Agent selection: match task roles to available running agents. If no match, suggest spawning appropriate template
- [ ] **4.7** Model fallback: primary model fails → retry with fallback model → log which model succeeded
- [ ] **4.8** Session management: Redis-backed sessions with 24h TTL. PostgreSQL for long-term session history (`orchestrator_sessions` table)
- [ ] **4.9** Context awareness: orchestrator remembers in-session context ("You deployed 3 Claude Code agents earlier")
- [ ] **4.10** Orchestrator router: `routers/orchestrator.py` — `POST /orchestrator/chat`, session CRUD, `GET /orchestrator/recommendations`
- [ ] **4.11** WebSocket streaming: `/ws/orchestrator` — streams orchestrator responses token-by-token for typing effect
- [ ] **4.12** Dashboard: OrchestratorPanel component — slide-over chat with markdown rendering, session selector, quick actions
- [ ] **4.13** Dashboard: `useOrchestrator` hook + Zustand store for chat state
- [ ] **4.14** Dashboard: typing indicator, scrollback, "New Session" button
- [ ] **4.15** Unit tests: intent classification, deployment flow, task decomposition, session persistence

**Milestone:** Admin opens orchestrator panel → Types "Deploy 2 researcher agents in collaborative mode" → Orchestrator checks resources → Recommends deployment → Admin confirms → Agents spawn → Orchestrator acknowledges with container details.

**Validation Checklist:**
- [ ] Orchestrator responds conversationally to deployment requests
- [ ] Resource check is performed before every deployment recommendation
- [ ] Task decomposition produces valid pipeline plans
- [ ] Session history persists across page refreshes
- [ ] Streaming responses render with typing effect
- [ ] Model fallback works when primary Ollama model is unavailable

---

### Phase 5 — Dashboard Core Views

**Goal:** Complete the primary dashboard experience — all core pages with real-time data.

**Blocks:** P9

#### Tasks

- [ ] **5.1** Overview page: server resource strip + capacity badge + agent grid + quick actions + active pipelines + system alerts + recent events
- [ ] **5.2** Agent grid: `AgentCard` component — template icon, name, status badge, CPU/RAM mini-bars, heartbeat dot, current task
- [ ] **5.3** Quick actions bar: Spawn Agent button (resource-guard-aware disable state), Bulk Stop, Pause All
- [ ] **5.4** System alerts: toast notifications (sonner) for OOM kills, heartbeat timeouts, spawn blocks
- [ ] **5.5** Agent detail page: header + live terminal (SSE log stream) + chat interface + resource timeline + container info + memory viewer + task history + version history
- [ ] **5.6** Agent terminal: `AgentTerminal` component — real-time log stream from container via SSE endpoint
- [ ] **5.7** Agent chat: `AgentChat` component — send messages to agent, see responses with markdown rendering
- [ ] **5.8** Resource timeline: per-agent CPU/RAM Recharts line charts with range selector (5min / 1h / 6h / 24h)
- [ ] **5.9** Memory viewer: Monaco editor showing agent's MEMORY.md with save button
- [ ] **5.10** Settings page: spawn defaults, resource thresholds, Ollama config, channel toggles, theme, backup controls
- [ ] **5.11** User management page: user table, create user dialog (role selector), edit permissions, deactivate
- [ ] **5.12** User router: `routers/users.py` — CRUD with role-based access
- [ ] **5.13** User model + schema: SQLAlchemy model, Pydantic schemas
- [ ] **5.14** Theme: dark/light mode with CSS variables, persistent preference
- [ ] **5.15** Responsive layout: sidebar collapsible, mobile-friendly agent grid
- [ ] **5.16** Integration tests: full dashboard flow from login → overview → spawn → agent detail

**Milestone:** Admin logs in → Overview shows live server metrics + running agents → Clicks agent → Detail page shows terminal, chat, metrics → Sends message to agent → Gets response → Views and edits agent memory.

**Validation Checklist:**
- [ ] Overview page loads with real-time data updating every second
- [ ] Agent grid shows all running agents with correct status
- [ ] Agent detail page terminal streams container logs in real time
- [ ] Agent chat sends messages and receives responses
- [ ] Settings page saves configuration changes
- [ ] User management creates operators and users with correct permissions

---

### Phase 6 — Pipeline Engine

**Goal:** Multi-agent workflow execution with DAG dependencies, result assembly, and pipeline templates.

**Blocks:** P7

#### Tasks

- [ ] **6.1** Pipeline engine service: `services/pipeline_engine.py` — decompose, dispatch, monitor, assemble
- [ ] **6.2** Task decomposition: call orchestrator's Ollama-powered decomposition with structured output parsing
- [ ] **6.3** Pipeline dispatch: create pipeline + task records in PostgreSQL. Queue ready tasks (no unmet deps) to Redis
- [ ] **6.4** Dependency resolver: topological sort, readiness check, circular dependency detection
- [ ] **6.5** Context builder: when task dependencies complete, inject predecessor results + any feedback into the task prompt
- [ ] **6.6** Feedback loops: if `is_feedback=true`, route result back to source task for revision (max 2 feedback iterations)
- [ ] **6.7** Pipeline monitor: `workers/pipeline_monitor.py` — polls every 5 seconds, updates pipeline status, broadcasts via WebSocket
- [ ] **6.8** Result assembler: collects all task results in dependency order → calls Ollama to produce cohesive final output
- [ ] **6.9** Pipeline template support: load YAML pipeline templates with variable substitution
- [ ] **6.10** Pipeline router: `routers/pipelines.py` — CRUD, `POST /pipelines/from-dag`, rerun, result
- [ ] **6.11** Task router: `routers/tasks.py` — list, detail, retry
- [ ] **6.12** Pipeline models + schemas: SQLAlchemy models, Pydantic schemas
- [ ] **6.13** Dashboard: Pipeline list page — status tabs, progress bars, cancel/rerun
- [ ] **6.14** Dashboard: Pipeline detail page — DAG visualization, task status dots, info panel, token/duration stats
- [ ] **6.15** Unit tests: decomposition, dispatch, dependency resolution, feedback, assembly

**Milestone:** Admin types "Research quantum computing and write an article with code examples" → Orchestrator decomposes into 3-task pipeline → Tasks execute in dependency order → Results assembled → Final article delivered.

**Validation Checklist:**
- [ ] Pipeline created from natural language prompt with correct DAG structure
- [ ] Tasks execute in dependency order — blocked tasks wait for predecessors
- [ ] Feedback loops revise tasks up to configurable max iterations
- [ ] Assembled result is coherent and combines all task outputs
- [ ] Pipeline status updates broadcast via WebSocket
- [ ] Pipeline templates load and substitute variables correctly
- [ ] Dashboard shows pipeline list and detail with DAG visualization

---

### Phase 7 — Agent Communication Bus

**Goal:** Redis-backed task queue enabling agents to process tasks, share context, and communicate in collaborative mode.

**Blocks:** P8

#### Tasks

- [ ] **7.1** Task queue: `services/task_queue.py` — Redis Streams-based queue. Producers enqueue tasks, consumers pull by agent role
- [ ] **7.2** Agent worker: `workers/agent_worker.py` — polls tasks from Redis queue, executes inside agent Docker container via `docker exec`, records metrics
- [ ] **7.3** Worker pool: manage concurrent agent workers. Respect `MAX_CONCURRENT_AGENTS` limit
- [ ] **7.4** Context builder: inject dependency results, feedback, agent memory, and conversation history into task prompt
- [ ] **7.5** Rate limiter: token-bucket per agent to prevent API overload (configurable rate from template)
- [ ] **7.6** Inter-agent messaging (collaborative mode): agents on shared bridge can send/receive messages via Redis pub/sub channels
- [ ] **7.7** Agent-to-orchestrator reporting: agents send status updates (task started, progress, completed, failed) via Redis
- [ ] **7.8** Dead letter queue: tasks that fail after max_attempts go to DLQ for admin review
- [ ] **7.9** Metric recording: `agent_metrics` table — duration, tokens, model used, success/failure per task
- [ ] **7.10** Unit tests: queue operations, worker execution, rate limiting, inter-agent messaging

**Milestone:** Orchestrator dispatches a multi-agent pipeline → Agent workers pull tasks from Redis queue → Execute in Docker containers → Results flow back through the bus → Context from completed tasks feeds into subsequent tasks.

**Validation Checklist:**
- [ ] Tasks queued in Redis and picked up by appropriate agent workers
- [ ] Worker respects concurrency limits
- [ ] Context builder correctly injects predecessor results
- [ ] Rate limiter prevents API overload
- [ ] Dead letter queue captures permanently failed tasks
- [ ] Collaborative agents can exchange messages via Redis

---

### Phase 8 — Channel Integrations

**Goal:** Multi-channel access — WhatsApp, Telegram, CLI, and Webhooks — with role-based routing.

#### Tasks

- [ ] **8.1** Channel router: `services/channel_router.py` — unified message routing. Authenticate user, determine role, route to orchestrator or agent
- [ ] **8.2** Telegram adapter: `channels/telegram_adapter.py` — python-telegram-bot with inline keyboards, command handlers (`/start`, `/agents`, `/run`, `/create`), live progress editing
- [ ] **8.3** Telegram user linking: link Telegram chat_id to user record in PostgreSQL. Role-based command filtering
- [ ] **8.4** WhatsApp sidecar: `apps/whatsapp-sidecar/` — Node.js + Baileys. QR auth, message receive/send, file handling, auto-reconnect
- [ ] **8.5** WhatsApp-API bridge: sidecar sends received messages to FastAPI via HTTP POST `/internal/whatsapp/message`. API sends outgoing via Redis pub/sub `wa:outgoing`
- [ ] **8.6** WhatsApp user linking: link WhatsApp JID to user record. Admin commands via `/` prefix
- [ ] **8.7** CLI tool: `channels/cli_adapter.py` — Typer + Rich. Commands: `agents list/spawn/stop`, `pipelines list/create`, `templates list`, `orchestrator chat`, `metrics watch`
- [ ] **8.8** Webhook adapter: `channels/webhook_adapter.py` — incoming webhook endpoint with HMAC-SHA256 verification. Outgoing webhooks with exponential backoff retry (3 attempts: 1s, 5s, 30s)
- [ ] **8.9** Webhook router: `routers/webhooks.py` — CRUD, test endpoint, incoming receiver
- [ ] **8.10** Notification service: `services/notification_service.py` — multi-channel delivery, quiet hours, per-event channel config
- [ ] **8.11** Message logging: all channel messages stored in `messages` table with user_id, agent_id, direction
- [ ] **8.12** Unit tests: routing logic, Telegram commands, webhook HMAC, notification delivery

**Milestone:** Admin sends `/agents list` via Telegram → Bot replies with agent table. External user sends message via WhatsApp → Routed to assigned agent → Agent responds → Reply delivered via WhatsApp.

**Validation Checklist:**
- [ ] Telegram bot responds to all commands with correct access control
- [ ] WhatsApp sidecar connects, receives messages, forwards to API
- [ ] CLI tool performs all operations with rich formatting
- [ ] Incoming webhooks verify HMAC signature
- [ ] Outgoing webhooks retry on failure with backoff
- [ ] Notification service respects quiet hours
- [ ] All messages logged to PostgreSQL

---

### Phase 9 — Dashboard Advanced Views

**Goal:** Visual pipeline builder, collaboration viewer, model comparison, advanced metrics, template marketplace.

#### Tasks

- [ ] **9.1** Pipeline builder: ReactFlow-based visual DAG editor (`PipelineBuilder.tsx`)
- [ ] **9.2** Node palette: draggable agent-role nodes (Researcher, Coder, Writer, Analyst, Custom)
- [ ] **9.3** Edge connections: drag from output → input. Shift+drag for feedback edges (dashed)
- [ ] **9.4** Node config panel: click node → right sidebar with prompt editor, agent selector, priority
- [ ] **9.5** Cycle detection: real-time validation, highlight problematic edges in red
- [ ] **9.6** Dispatch: "Test Run" button sends DAG to `POST /pipelines/from-dag`
- [ ] **9.7** Save as template: export visual DAG as YAML pipeline template
- [ ] **9.8** Collaboration view: `CollaborationView.tsx` — chat-style timeline showing agent-to-agent communication within a pipeline
- [ ] **9.9** Model comparison page: side-by-side agent outputs using different models (Ollama model selector)
- [ ] **9.10** Metrics history page: Recharts with range selectors (1h / 6h / 24h / 7d), per-agent breakdown table, CPU heatmap
- [ ] **9.11** CSV export: download metrics and events for a selected time range
- [ ] **9.12** Template editor: Monaco YAML editor with validation, preview panel, upload via drag-and-drop
- [ ] **9.13** Agent memory viewer/editor: Monaco editor for MEMORY.md with diff view
- [ ] **9.14** Integration tests: pipeline builder → dispatch → view collaboration

**Milestone:** Admin drags 3 agent nodes onto canvas → Connects them → Configures prompts → Clicks "Test Run" → Pipeline executes → Switches to collaboration view to watch agents work.

**Validation Checklist:**
- [ ] Pipeline builder creates valid DAG with cycle detection
- [ ] Dispatch from builder creates and runs a real pipeline
- [ ] Collaboration view shows agent interactions in real time
- [ ] Metrics page renders historical data with all range selectors
- [ ] CSV export produces valid data

---

### Phase 10 — Telemetry & Observability

**Goal:** Production-grade monitoring with Prometheus, Grafana, heartbeat tracking, alerts, and scheduled reports.

#### Tasks

- [ ] **10.1** Prometheus metrics: `prometheus-client` exposing gauges (cpu, ram, agent count, queue depth) and counters (tasks completed, failed, tokens used)
- [ ] **10.2** Prometheus config: `infra/prometheus/prometheus.yml` scrape config targeting FastAPI `/metrics/prometheus`
- [ ] **10.3** Grafana dashboards: 3 pre-built JSONs — host overview, agent metrics, pipeline metrics
- [ ] **10.4** Grafana alerts: high CPU, high RAM, agent error rate, queue depth threshold
- [ ] **10.5** Heartbeat monitor: `services/heartbeat_monitor.py` — tracks Redis TTL keys per agent (Section 6.6): 30s warning, 60s auto-stop
- [ ] **10.6** Alert engine: `workers/alert_engine.py` — evaluates rules: consecutive failures, agent down, queue depth, token budget
- [ ] **10.7** Report generator: `workers/report_generator.py` — daily summary, weekly performance, error digest
- [ ] **10.8** Report delivery: send reports via configured channels (Telegram, email)
- [ ] **10.9** Event archival: auto-delete events older than 90 days (configurable)
- [ ] **10.10** Audit log export: `GET /events/export` with date range, CSV/JSON format
- [ ] **10.11** Docker Compose: add Grafana service to `compose.dev.yml` and `compose.prod.yml`
- [ ] **10.12** Unit tests: heartbeat escalation, alert rules, report generation

**Milestone:** Grafana dashboards show live data. Kill an agent container → heartbeat monitor detects → dashboard shows alert → agent marked ERROR → auto-stop after 60s.

**Validation Checklist:**
- [ ] Prometheus scrapes metrics successfully
- [ ] All 3 Grafana dashboards render with live data
- [ ] Heartbeat timeout triggers warning at 30s and auto-stop at 60s
- [ ] Alert engine fires on consecutive failures
- [ ] Daily report generated and delivered via Telegram

---

### Phase 11 — Plugin System

**Goal:** Extensible plugin framework for adding agent capabilities without code changes.

#### Tasks

- [ ] **11.1** Plugin base: `plugins/base.py` — `BasePlugin` ABC with `execute()`, `get_schema()` (Section 13.1)
- [ ] **11.2** Plugin manager: `services/plugin_manager.py` — discovery, registration, execution, toggle, hot-reload
- [ ] **11.3** Plugin bridge: parse `<plugin_call>` tags from agent output, route to plugin, inject result
- [ ] **11.4** File watcher: monitor `plugins/` directory, auto-reload on change (watchdog, 100ms debounce)
- [ ] **11.5** Built-in plugins: `http_request.py`, `json_transform.py`, `send_email.py`, `file_ops.py`, `shell_exec.py`
- [ ] **11.6** Plugin security: URL allowlist for http_request, operation allowlist for shell_exec
- [ ] **11.7** Plugin router: `routers/plugins.py` — list, toggle enable/disable
- [ ] **11.8** Dashboard: Plugins page — plugin list with toggle switches, config preview, version info
- [ ] **11.9** Plugin execution logging: all invocations logged to `events` table
- [ ] **11.10** Unit tests: plugin loading, execution, bridge parsing, hot-reload, security

**Milestone:** Agent task requires external API data → Agent output contains `<plugin_call name="http_request">` → Plugin bridge executes HTTP request → Result injected back into agent context → Agent uses data to complete task.

**Validation Checklist:**
- [ ] All 5 built-in plugins load and execute successfully
- [ ] Plugin bridge parses tags from agent output correctly
- [ ] Hot-reload detects file changes and reloads plugins
- [ ] Admin can enable/disable plugins via dashboard
- [ ] Plugin security blocks disallowed URLs/operations

---

### Phase 12 — Production Hardening

**Goal:** Make the system resilient, secure, and deployable in production with zero-downtime capability.

#### Tasks

- [ ] **12.1** Graceful shutdown: on SIGTERM, stop accepting new requests, drain active tasks, persist in-flight task state to PostgreSQL
- [ ] **12.2** Worker recovery: on startup, check for interrupted tasks in PostgreSQL, resume or mark as failed
- [ ] **12.3** Container security audit: verify all agent containers enforce cap-drop ALL, read-only rootfs, no-new-privileges, non-root user
- [ ] **12.4** Rate limiting: per-IP and per-user rate limits on all API endpoints (slowapi or custom middleware)
- [ ] **12.5** Database backups: `scripts/backup.sh` — automated daily pg_dump with gzip, 7-day retention, configurable backup path
- [ ] **12.6** Database maintenance: scheduled VACUUM ANALYZE, connection pool tuning
- [ ] **12.7** Production Docker Compose: `compose.prod.yml` — Caddy reverse proxy (auto TLS), health checks, restart policies (`unless-stopped`), resource limits
- [ ] **12.8** Caddyfile: reverse proxy rules — `/api/*` → FastAPI, `/*` → Next.js, `/ws/*` → WebSocket upgrade, automatic HTTPS
- [ ] **12.9** Environment hardening: no debug mode, secure cookie flags, HSTS headers, CORS strict origin
- [ ] **12.10** Log rotation: structured JSON logging with daily rotation, 30-day retention
- [ ] **12.11** Error handling: global exception handlers, structured error responses, Sentry integration (optional)
- [ ] **12.12** Comprehensive README.md: project overview, architecture diagram, quick start guide, deployment instructions, template authoring guide
- [ ] **12.13** Integration test suite: end-to-end flow — login → deploy agent → send task → pipeline executes → result returned
- [ ] **12.14** Load testing: verify system handles 20 concurrent agents with metric streaming

**Milestone:** System deployed on production VPS via `docker compose -f compose.prod.yml up -d`. Auto-TLS via Caddy. 20 agents running simultaneously with stable metric streaming. Restart API service → workers recover interrupted tasks.

**Validation Checklist:**
- [ ] Graceful shutdown persists in-flight tasks
- [ ] Worker recovery resumes tasks after restart
- [ ] All containers pass security audit (no root, no caps, read-only fs)
- [ ] Rate limiting blocks excessive requests
- [ ] Automated backups run daily with 7-day retention
- [ ] Production compose starts all services with health checks
- [ ] Caddy terminates TLS and proxies correctly
- [ ] System stable under load with 20 concurrent agents

---

## 16. Environment Configuration

```env
# ═══════════════════════════════════════════════
# AGENTIC LAB — Environment Variables
# Copy to .env and fill in values
# ═══════════════════════════════════════════════

# --- General ------------------------------------------------
APP_NAME=agentic-lab
APP_ENV=development                         # development | production
DEBUG=true                                  # false in production
LOG_LEVEL=info                              # debug | info | warning | error

# --- API Server ---------------------------------------------
API_HOST=0.0.0.0
API_PORT=8000
API_WORKERS=4                               # Uvicorn workers (prod)
CORS_ORIGINS=http://localhost:3000           # Comma-separated origins

# --- Authentication -----------------------------------------
SECRET_KEY=change-me-to-a-64-char-random-string
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=1440                     # 24 hours
ADMIN_EMAIL=admin@agentic-lab.local
ADMIN_PASSWORD=change-me                    # Initial admin password (seed script)

# --- PostgreSQL ---------------------------------------------
DATABASE_URL=postgresql+asyncpg://agentic:agentic@postgres:5432/agentic_lab
DB_POOL_SIZE=20
DB_MAX_OVERFLOW=10

# --- Redis --------------------------------------------------
REDIS_URL=redis://redis:6379/0
REDIS_METRICS_CHANNEL=metrics:live
REDIS_TASK_QUEUE=tasks:queue
REDIS_SESSION_TTL=86400                     # 24 hours (orchestrator sessions)

# --- Docker -------------------------------------------------
DOCKER_SOCKET=/var/run/docker.sock
AGENT_NETWORK_ISOLATED=agentic-isolated
AGENT_NETWORK_COLLAB=agentic-collab
AGENT_DATA_DIR=/var/lib/agentic-lab/agents  # Host path for agent data volumes

# --- Resource Guard Thresholds ------------------------------
GUARD_MAX_AGENTS=20
GUARD_MIN_FREE_RAM_MB=512                   # Minimum free RAM to allow spawn
GUARD_MAX_CPU_LOAD_PCT=80                   # 1-min load avg as % of cores
GUARD_MIN_FREE_DISK_GB=5
GUARD_HEADROOM_PCT=30                       # Recommended headroom percentage

# --- Ollama -------------------------------------------------
OLLAMA_HOST=https://api.ollama.com
OLLAMA_ORCHESTRATOR_MODEL=llama3.2          # Model for the orchestrator brain
OLLAMA_AGENT_MODEL=llama3.2                 # Default model for agents
OLLAMA_FALLBACK_MODEL=mistral               # Fallback on primary failure
OLLAMA_TIMEOUT=30                           # Seconds
OLLAMA_MAX_RETRIES=3

# --- Channels -----------------------------------------------
# WhatsApp (Node.js sidecar)
WHATSAPP_ENABLED=false
WHATSAPP_SIDECAR_URL=http://whatsapp-sidecar:3002
WHATSAPP_ADMIN_JID=your_number@s.whatsapp.net
WHATSAPP_TRIGGER_WORD=@agentic

# Telegram
TELEGRAM_ENABLED=false
TELEGRAM_BOT_TOKEN=your-telegram-bot-token
TELEGRAM_ADMIN_CHAT_ID=your-chat-id

# Webhooks
WEBHOOK_SECRET=change-me-webhook-secret     # HMAC-SHA256 signing key

# --- Notifications ------------------------------------------
NOTIFY_PIPELINE_COMPLETE=dashboard,telegram
NOTIFY_PIPELINE_FAILED=dashboard,telegram,whatsapp
NOTIFY_SYSTEM_ALERT=dashboard,telegram
QUIET_HOURS_START=22:00
QUIET_HOURS_END=07:00

# --- Prometheus & Grafana -----------------------------------
PROMETHEUS_PORT=9090
GRAFANA_PORT=3001
GRAFANA_ADMIN_PASSWORD=change-me

# --- Dashboard (Next.js) -----------------------------------
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=ws://localhost:8000

# --- Production (Caddy) ------------------------------------
DOMAIN=agentic-lab.yourdomain.com           # For auto-TLS
CADDY_EMAIL=admin@yourdomain.com            # Let's Encrypt email
```

---

## 17. Security & Access Control Model

### 17.1 Authentication

| Mechanism | Usage | Storage |
|---|---|---|
| **JWT Bearer Token** | Dashboard and API access for admin/operator | Signed with `SECRET_KEY`, 24h expiry |
| **API Key** | Webhook and external system access | Hashed in PostgreSQL, prefix-based lookup |
| **Channel Identity** | WhatsApp JID / Telegram chat_id linked to user record | `users.channel_ids` JSONB |

### 17.2 Role-Based Access Control (RBAC)

| Permission | Admin | Operator | User |
|---|---|---|---|
| Login to Dashboard | ✅ | ✅ (limited views) | ❌ |
| Orchestrator chat | ✅ | ❌ | ❌ |
| Spawn / stop agents | ✅ | ❌ | ❌ |
| View agent list | ✅ | ✅ | ❌ |
| Agent detail + terminal | ✅ | ❌ | ❌ |
| Send message to agent | ✅ | ✅ | ✅ (assigned agents only) |
| Create pipelines | ✅ | ✅ | ❌ |
| View pipeline results | ✅ | ✅ | ❌ |
| View server metrics | ✅ | ✅ | ❌ |
| Manage templates | ✅ | ❌ | ❌ |
| Manage users | ✅ | ❌ | ❌ |
| System settings | ✅ | ❌ | ❌ |
| Manage webhooks | ✅ | ❌ | ❌ |
| Manage plugins | ✅ | ❌ | ❌ |
| WhatsApp / Telegram access | ✅ | ✅ | ✅ (assigned agents) |
| CLI access | ✅ | ❌ | ❌ |

### 17.3 Container Security — Isolation Model

Every agent container enforces these constraints at the Docker level:

```yaml
# Applied to ALL containers regardless of mode
security_opt:
  - no-new-privileges:true
cap_drop:
  - ALL
read_only: true                    # Root filesystem read-only
tmpfs:
  - /tmp:size=100M                 # Writable /tmp with size cap
user: "1000:1000"                  # Non-root user
pids_limit: 256                    # Prevent fork bombs
mem_limit: <from template>         # Hard RAM cap
cpus: <from template>              # Hard CPU quota

# ISOLATED mode adds:
network_mode: none                 # No network access by default
# Egress-only rule added via iptables for Ollama endpoint

# COLLABORATIVE mode adds:
networks:
  - agentic-collab                 # Shared bridge for inter-agent communication
# Agents can only talk to other agents on the same bridge + Ollama endpoint
```

### 17.4 Data Security

| Concern | Mitigation |
|---|---|
| Passwords | bcrypt hashing with cost factor 12 |
| JWT tokens | Signed with HS256, short expiry (24h), refresh token flow |
| API keys | SHA-256 hashed in database, only prefix shown in UI |
| Webhook secrets | HMAC-SHA256 signature verification on all incoming webhooks |
| Agent credentials | Never stored on container filesystem — injected as env vars at spawn time |
| Database | Connection via SSL in production, encrypted backups |
| File access | Agents can only access their own mounted volume — no host path access |
| Plugin security | URL allowlist, operation allowlist, execution logged |

### 17.5 Network Security

| Traffic | Policy |
|---|---|
| Dashboard → API | HTTPS via Caddy (production) |
| API → PostgreSQL | Internal Docker network, no external exposure |
| API → Redis | Internal Docker network, no external exposure |
| Isolated agent → Ollama | Egress-only rule to OLLAMA_HOST:443 |
| Isolated agent → anything else | BLOCKED |
| Collaborative agent → agents | Allowed on `agentic-collab` bridge |
| Collaborative agent → Ollama | Allowed |
| Collaborative agent → host/internet | BLOCKED |
| External → Dashboard | HTTPS port 443 via Caddy |
| External → API | HTTPS port 443 via Caddy (path-based routing) |

---

## 18. Risks & Mitigations

| # | Risk | Impact | Probability | Mitigation |
|---|---|---|---|---|
| 1 | Agent container escapes host isolation | Critical | Low | seccomp profiles, cap-drop ALL, read-only FS, non-root user, regular Docker CVE patching, pids_limit |
| 2 | 1-second metric loop overloads Redis with many agents | High | Medium | Batch frames per tick, compress payload, switch to Redis Streams at scale, configurable interval |
| 3 | Ollama cloud latency spikes stall orchestrator | High | Medium | Async non-blocking calls, per-request timeout (30s), model fallback, queue-based task execution |
| 4 | Resource guard thresholds too conservative | Medium | Medium | All thresholds configurable in Settings page, orchestrator recommends based on actual usage patterns |
| 5 | WebSocket connections drop silently | Medium | Medium | Auto-reconnect logic in `useWebSocket` hook, connection status indicator in dashboard |
| 6 | PostgreSQL disk fills up from events table | Medium | Medium | Auto-archival of events >90 days, VACUUM schedule, disk monitoring alert |
| 7 | WhatsApp Baileys library breaks on API changes | Medium | Medium | Sidecar architecture isolates WhatsApp — can update independently. Fallback to Telegram |
| 8 | Template YAML schema becomes too complex | Medium | Low | Pydantic validation with clear error messages, sensible defaults for all optional fields |
| 9 | Concurrent pipeline execution overwhelms server | High | Medium | Worker pool with `MAX_CONCURRENT_AGENTS`, task queue prevents runaway, resource guard pre-flight |
| 10 | Admin loses access (forgot password, JWT expired) | Medium | Low | CLI tool allows direct admin password reset. Emergency recovery script |
| 11 | Plugin executes malicious code | High | Low | Plugins run in API process — vet before installing. URL/operation allowlists. Future: plugin sandboxing |
| 12 | Agent memory files grow unbounded | Low | Medium | Configurable `maxHistoryMessages` per template, periodic memory summarization via Ollama |

---

## Appendix A — Phase Dependency Graph

```
Phase 1 (Foundation)
    ├── Phase 2 (Agent Templates)
    │   ├── Phase 3 (Resource Intelligence)
    │   │   ├── Phase 4 (Intelligent Orchestrator)
    │   │   │   ├── Phase 5 (Dashboard Core)
    │   │   │   │   └── Phase 9 (Dashboard Advanced)
    │   │   │   └── Phase 6 (Pipeline Engine)
    │   │   │       └── Phase 7 (Communication Bus)
    │   │   │           └── Phase 8 (Channel Integrations)
    │   │   └── Phase 10 (Telemetry & Observability)
    │   └── Phase 11 (Plugin System)
    └── Phase 12 (Production Hardening) ← can start after Phase 8
```

## Appendix B — Key Metrics & KPIs

| Metric | Target | Measurement |
|---|---|---|
| Agent spawn time (cold) | < 30 seconds | Template pull + container create + health check |
| Agent spawn time (warm) | < 5 seconds | Image cached, container create + health check |
| Metric frame latency | < 100ms | Time from psutil read to dashboard render |
| Orchestrator response time | < 3 seconds | Admin message → first token of response |
| Task execution P95 | < 60 seconds | Task queued → result written |
| Pipeline completion (3-task) | < 15 minutes | Complex pipeline end-to-end |
| WebSocket reconnect | < 2 seconds | Connection drop → successful reconnect |
| Heartbeat detection | < 35 seconds | Agent crash → dashboard alert |
| Dashboard initial load | < 2 seconds | Login → overview page fully rendered |
| API P99 latency | < 200ms | REST endpoint response time (excluding Ollama calls) |

---

*Agentic Lab — Product Requirements Document v1.0*
*Aamer, AI Engineer & Solutions Architect*
*March 2026*
you