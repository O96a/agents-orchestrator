# AGETIC-LAB — Agent Operations Platform
### Project Blueprint v1.0

> Full-lifecycle platform for deploying, monitoring, and communicating with sandboxed OpenClaw agents powered by Ollama cloud models.

| Field | Detail |
|---|---|
| **Version** | 1.0 — Initial Blueprint |
| **Stack** | Next.js · FastAPI · Redis · WebSockets · Docker · Prometheus |
| **Author** | Aamer — AI Engineer & Solutions Architect |
| **Status** | Planning Phase |

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [System Architecture](#2-system-architecture)
3. [Technology Stack](#3-technology-stack)
4. [Project Folder Structure](#4-project-folder-structure)
5. [Resource Intelligence Layer](#5-resource-intelligence-layer)
6. [API Contract](#6-api-contract)
7. [Dashboard Design](#7-dashboard-design)
8. [Agent Lifecycle](#8-agent-lifecycle)
9. [Ollama Cloud Integration](#9-ollama-cloud-integration)
10. [Marketplace Bridge](#10-marketplace-bridge)
11. [Build Roadmap](#11-build-roadmap)
12. [Environment Configuration](#12-environment-configuration)
13. [Risks & Mitigations](#13-risks--mitigations)

---

## 1. Project Overview

Agetic-Lab is an **Agent Operations Platform (AgentOps)** that gives AI engineers full lifecycle control over OpenClaw agents — from provisioning and deployment to real-time monitoring, communication, and marketplace integration. Each agent runs in a fully isolated Docker container with no access to the host filesystem or network, using Ollama cloud models as its intelligence layer.

> **Core Mission:** Provide a production-grade control plane for spinning up, observing, and communicating with sandboxed AI agents — while ensuring zero host exposure and fine-grained resource governance.

### 1.1 Key Capabilities

- **Dashboard** — Analyze, monitor, create, deploy, and chat with agents from a single UI
- **Sandboxed Execution** — Each OpenClaw instance runs in an isolated Docker container
- **Ollama Integration** — All agents use Ollama cloud models as their base LLM
- **Resource Intelligence** — Real-time server metrics with hard-block spawn protection
- **Marketplace Bridge** — Connect agents to Claw City, Claw Tasks, and other OpenClaw platforms
- **High-Resolution Telemetry** — 1-second heartbeat metrics per agent and host

### 1.2 Design Principles

- **Isolation First** — No agent can ever read host files, environment variables, or reach other containers
- **Observable by Default** — Every agent emits structured logs, metrics, and heartbeats
- **Resource-Aware** — The orchestrator refuses to spawn agents when host headroom is insufficient
- **Platform-Agnostic Identity** — Each agent carries its own credentials for marketplace platforms

---

## 2. System Architecture

Agetic-Lab is composed of five interconnected layers. Each layer has a single responsibility and communicates with adjacent layers through well-defined contracts.

| Layer | Name | Responsibility | Technology |
|---|---|---|---|
| 1 | Control Plane | Dashboard UI — user creates, views, commands agents | Next.js 14, TailwindCSS, Recharts |
| 2 | Orchestrator API | Agent lifecycle, Docker management, resource guard | FastAPI, Python, Docker SDK |
| 3 | Telemetry Bus | Real-time metrics fan-out to all dashboard clients | Redis Pub/Sub, WebSockets |
| 4 | Agent Layer | Isolated OpenClaw + Ollama instances | Docker, OpenClaw, Ollama API |
| 5 | Metrics Store | Long-term metric persistence and alerting | Prometheus, Grafana (optional) |

### 2.1 Data Flow

1. User action in Dashboard → REST call to Orchestrator API
2. Orchestrator validates resource headroom → executes Docker command
3. Agent container starts, registers itself via internal API call
4. Host metrics collector (`psutil`) pushes data every **1 second** to Redis channel
5. Docker Stats API streams per-container CPU/RAM data every **1 second** to Redis
6. FastAPI WebSocket server subscribes to Redis and broadcasts to all connected dashboard clients
7. Dashboard receives metric frames over WebSocket and updates charts in real time
8. Prometheus scrapes the `/metrics` endpoint on FastAPI every 15 seconds for persistence

### 2.2 Security & Isolation Model

> **Critical Constraint:** No agent container may ever access: host filesystem, host network stack, other containers, host environment variables, or the orchestrator's own API credentials.

Each container is launched with the following enforced constraints:

```
--network=none                    # or dedicated bridge with egress-only rule to Ollama
--read-only                       # root filesystem read-only, only /tmp writable
--cap-drop ALL                    # no Linux capabilities
--security-opt no-new-privileges  # privilege escalation blocked
--memory <limit>                  # hard RAM cap set at spawn time
--cpus <quota>                    # hard CPU quota set at spawn time
# No volume mounts to host paths
# Agent communicates outward only via Ollama API (whitelisted endpoint)
```

---

## 3. Technology Stack

### 3.1 Frontend — Next.js 14

| Package | Purpose |
|---|---|
| `next@14` | App Router, SSR, API routes (BFF layer) |
| `tailwindcss` | Utility-first styling |
| `recharts` | Agent metric charts and server resource gauges |
| `zustand` | Lightweight global state (agent list, server metrics) |
| `socket.io-client` | WebSocket client for real-time metric frames |
| `@tanstack/react-query` | REST data fetching, caching, and background refresh |
| `lucide-react` | Icon set |
| `shadcn/ui` | Accessible component primitives |

### 3.2 Backend — FastAPI

| Package | Purpose |
|---|---|
| `fastapi` | Async API framework |
| `uvicorn` | ASGI server |
| `docker` (SDK) | Container lifecycle — create, start, stop, inspect, stats |
| `psutil` | Host-level CPU, RAM, disk, network metrics |
| `redis[asyncio]` | Async pub/sub for metric fan-out |
| `prometheus-client` | Expose `/metrics` endpoint for Prometheus scraping |
| `pydantic v2` | Request/response validation and settings management |
| `httpx` | Async HTTP client for Ollama API calls |
| `python-jose` | JWT-based auth for dashboard sessions |

### 3.3 Infrastructure

| Component | Technology | Role |
|---|---|---|
| Container Runtime | Docker Engine | Runs all OpenClaw agent sandboxes |
| Message Bus | Redis 7 | Pub/Sub for metric frames + WebSocket fan-out |
| Metric Persistence | Prometheus | Scrapes and stores time-series metrics |
| Visualization | Grafana (optional) | Historical dashboards and alerting |
| Reverse Proxy | Nginx / Caddy | TLS termination, routes Next.js + FastAPI |
| Model Provider | Ollama Cloud | LLM inference for all agent containers |

---

## 4. Project Folder Structure

```
agetic-lab/
├── apps/
│   ├── dashboard/                      # Next.js 14 frontend
│   │   ├── app/
│   │   │   └── (dashboard)/
│   │   │       ├── page.tsx            # Overview — server stats + agent grid
│   │   │       ├── agents/             # Agent management pages
│   │   │       ├── metrics/            # Detailed metrics view
│   │   │       └── settings/           # Platform settings
│   │   ├── components/
│   │   │   ├── server/                 # ServerResourcePanel, CpuGauge, MemBar, NetChart
│   │   │   ├── agents/                 # AgentCard, AgentTerminal, SpawnDialog, StatusBadge
│   │   │   ├── charts/                 # RealtimeLineChart, HeatmapGrid, PieGauge
│   │   │   └── ui/                     # shadcn primitives
│   │   ├── hooks/
│   │   │   ├── useWebSocket.ts         # WebSocket connection + metric frame parser
│   │   │   ├── useServerMetrics.ts     # Server resource state
│   │   │   └── useAgents.ts            # Agent list and CRUD operations
│   │   ├── lib/
│   │   │   ├── api.ts                  # REST client (axios/fetch wrappers)
│   │   │   └── types.ts                # Shared TypeScript types
│   │   └── store/
│   │       ├── agentStore.ts           # Zustand store for agents
│   │       └── metricsStore.ts         # Zustand store for server + container metrics
│   │
│   └── api/                            # FastAPI backend
│       ├── main.py                     # App entry point, router registration
│       ├── core/
│       │   ├── config.py               # Settings (env vars, thresholds)
│       │   ├── security.py             # JWT auth, API key validation
│       │   ├── docker_client.py        # Docker SDK singleton
│       │   └── redis_client.py         # Async Redis singleton
│       ├── routers/
│       │   ├── agents.py               # CRUD + spawn/stop agent endpoints
│       │   ├── metrics.py              # WebSocket endpoint + metric REST endpoints
│       │   ├── server.py               # Host resource endpoints
│       │   └── ollama.py               # Proxy / model management endpoints
│       ├── services/
│       │   ├── orchestrator.py         # Agent lifecycle logic (spawn, stop, health check)
│       │   ├── resource_guard.py       # Pre-flight resource check before spawn
│       │   ├── metrics_collector.py    # psutil + Docker stats 1s loop → Redis
│       │   └── heartbeat.py            # Per-agent heartbeat tracker
│       ├── models/
│       │   ├── agent.py                # Agent Pydantic models
│       │   └── metrics.py              # Metric frame Pydantic models
│       └── schemas/
│           ├── requests.py             # API request schemas
│           └── responses.py            # API response schemas
│
├── infra/
│   ├── docker/
│   │   ├── agent.Dockerfile            # OpenClaw agent container definition
│   │   ├── compose.dev.yml             # Local dev stack (api + redis + prometheus)
│   │   └── compose.prod.yml            # Production stack with nginx
│   ├── nginx/
│   │   └── nginx.conf                  # Reverse proxy config
│   ├── prometheus/
│   │   └── prometheus.yml              # Scrape config
│   └── grafana/
│       └── dashboards/                 # Pre-built Grafana dashboard JSONs
│
├── scripts/
│   ├── spawn_agent.sh                  # Helper to manually test agent spawn
│   └── health_check.sh                 # Curl-based health check script
│
├── .env.example
└── README.md
```

---

## 5. Resource Intelligence Layer

The Resource Intelligence Layer is the operational brain of Agetic-Lab. It continuously observes both the host server and every running container, enforces spawn guards, and streams live data to the dashboard at **1-second resolution**.

### 5.1 Host Metrics (psutil)

`metrics_collector.py` runs an async loop every 1 second and collects:

| Metric Category | Specific Metrics | Source |
|---|---|---|
| CPU | Total %, per-core %, frequency, load average (1/5/15 min) | `psutil.cpu_percent`, `cpu_freq`, `getloadavg` |
| Memory | Total, used, free, available, swap used, swap % | `psutil.virtual_memory`, `swap_memory` |
| Disk | Total capacity, used, free, read bytes/s, write bytes/s, IOPS | `psutil.disk_usage`, `disk_io_counters` |
| Network | Bytes sent/s, bytes recv/s, packets in/out, error rate | `psutil.net_io_counters` |
| System | Uptime, process count, open file descriptors | `psutil.boot_time`, `pids` |

### 5.2 Per-Container Metrics (Docker Stats API)

In parallel, the collector streams Docker stats for every running agent container:

- Container CPU % (relative to allocated limit)
- Container RAM usage vs. allocated limit
- Network I/O in/out bytes per second
- Block I/O read/write bytes per second
- Container status (`running`, `paused`, `stopped`, `OOM-killed`)
- Agent heartbeat timestamp — last time agent sent a ping

### 5.3 Spawn Guard Logic

> **Hard Block Rule:** If ANY threshold is exceeded when a spawn is requested, the API returns `HTTP 409 Conflict` with a detailed reason. The container is never created. There is no override.

| Check | Default Threshold | Block Condition |
|---|---|---|
| Available RAM | Require 512 MB free headroom per new agent | Free RAM < `agent_memory_limit` + 256 MB buffer |
| CPU Load Average | 1-minute load < (core_count × 0.80) | Load average exceeds 80% of core capacity |
| Disk Space | Container image + 1 GB overhead | Available disk < image_size + 1 GB |
| Max Agent Count | Configurable (default: 10) | Running containers >= `max_agents` setting |
| Ollama Reachability | Must respond within 2 seconds | Ollama cloud endpoint unreachable |

---

## 6. API Contract

All REST endpoints return JSON. Authentication uses Bearer JWT tokens issued at login.

### 6.1 Agent Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/agents` | List all agents with status and resource usage |
| `POST` | `/agents` | Spawn a new agent (triggers resource guard pre-flight) |
| `GET` | `/agents/{id}` | Get single agent details |
| `DELETE` | `/agents/{id}` | Stop and remove agent container |
| `POST` | `/agents/{id}/pause` | Pause a running agent |
| `POST` | `/agents/{id}/resume` | Resume a paused agent |
| `POST` | `/agents/{id}/message` | Send a message to an agent and get a response |
| `GET` | `/agents/{id}/logs` | Stream agent container logs (SSE) |

### 6.2 Server & Metrics Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/server/resources` | Current host CPU, RAM, disk, network snapshot |
| `GET` | `/server/capacity` | Headroom analysis and max spawnable agents |
| `GET` | `/metrics/history` | Historical metric frames (query by time range) |
| `GET` | `/metrics/prometheus` | Prometheus-compatible `/metrics` scrape endpoint |
| `WS` | `/ws/metrics` | WebSocket — streams metric frames at 1s intervals |
| `WS` | `/ws/agents/{id}` | WebSocket — streams single agent heartbeat + logs |

### 6.3 WebSocket Metric Frame Schema

Every second, the following JSON frame is broadcast to all connected dashboard clients:

```json
{
  "type": "metric_frame",
  "ts": 1718000000.123,
  "server": {
    "cpu": {
      "total": 34.2,
      "cores": [28.1, 40.3, 30.0, 38.5]
    },
    "memory": {
      "total_gb": 32,
      "used_gb": 18.4,
      "free_gb": 13.6,
      "swap_pct": 2.1
    },
    "disk": {
      "total_gb": 500,
      "used_gb": 210,
      "read_mbs": 12.4,
      "write_mbs": 8.1
    },
    "network": {
      "sent_mbs": 5.2,
      "recv_mbs": 11.8
    }
  },
  "agents": [
    {
      "id": "agent_abc123",
      "name": "Scout-01",
      "status": "running",
      "cpu_pct": 12.3,
      "mem_mb": 312,
      "last_heartbeat": 1718000000.001,
      "task": "browsing claw city marketplace"
    }
  ]
}
```

---

## 7. Dashboard Design

The Next.js dashboard is organized into four main views, each surfacing a different operational concern.

### 7.1 Overview Page — Command Center

- **Server Resource Bar** — full-width panel with live CPU gauge, RAM bar, disk indicator, and network sparklines
- **Capacity Indicator** — "Headroom: ~4 more agents at standard config" with a color-coded badge
- **Agent Grid** — card-per-agent showing name, status badge, CPU%, RAM, heartbeat, and current task
- **Quick Actions** — Spawn Agent button (disabled if resource guard blocks), bulk stop
- **System Alerts** — toast notifications for OOM kills, heartbeat timeouts, or spawn blocks

### 7.2 Agent Detail Page

- **Live Terminal** — real-time log stream from the container via WebSocket
- **Chat Interface** — send messages to the agent and see responses inline
- **Resource Timeline** — per-agent CPU and RAM charts for the last 5 minutes
- **Container Info** — image, uptime, PID count, network mode, allocated limits
- **Marketplace Connections** — which OpenClaw platforms this agent is connected to

### 7.3 Metrics Page

- **Historical Charts** — 1h / 6h / 24h / 7d range selectors for all server metrics
- **Per-Agent Breakdown Table** — sortable by CPU, RAM, or uptime
- **Heatmap** — all agents × time showing CPU intensity
- **Export** — download metrics as CSV for a selected time range

### 7.4 Settings Page

- **Spawn Defaults** — default memory limit, CPU quota, and network policy per agent
- **Resource Thresholds** — configurable trigger values for the hard-block guard
- **Ollama Config** — cloud endpoint URL, default model, request timeout
- **Marketplace Keys** — per-platform API credentials stored encrypted

---

## 8. Agent Lifecycle

Every OpenClaw agent moves through a defined lifecycle managed entirely by the Orchestrator service.

| State | Description | Trigger |
|---|---|---|
| `PENDING` | Spawn requested, resource guard check in progress | `POST /agents` |
| `PROVISIONING` | Container image pulled, container created | Guard passed |
| `STARTING` | Container started, waiting for agent healthcheck | Container created |
| `RUNNING` | Agent healthy, emitting heartbeats, ready for tasks | Healthcheck passes |
| `PAUSED` | Container paused, CPU frozen, RAM retained | `POST /agents/{id}/pause` |
| `STOPPING` | Graceful shutdown signal sent (SIGTERM) | `DELETE /agents/{id}` |
| `STOPPED` | Container exited cleanly, metadata retained | SIGTERM handled |
| `ERROR` | Container crashed or heartbeat timeout exceeded | OOM kill / timeout |
| `REMOVED` | Container deleted, resources fully released | Cleanup job |

### 8.1 Heartbeat System

Each agent container sends a heartbeat ping to the Orchestrator every **5 seconds**.

- At **30 seconds** of no ping → agent marked `ERROR`, critical alert shown on dashboard
- At **60 seconds** of no ping → container automatically stopped, incident logged
- Heartbeat is tracked in `heartbeat.py` using a Redis key per agent with a TTL

---

## 9. Ollama Cloud Integration

All OpenClaw agent containers use Ollama cloud models exclusively. The Orchestrator acts as a controlled proxy — agents do not hold Ollama credentials directly; the orchestrator injects the endpoint as a read-only environment variable at spawn time.

Reference: https://docs.ollama.com/integrations/openclaw

### 9.1 Model Configuration

| Setting | Description | Default |
|---|---|---|
| `OLLAMA_HOST` | Cloud endpoint URL injected into each container at spawn | `https://api.ollama.com` |
| `OLLAMA_MODEL` | Base model for the agent (configurable per agent) | `llama3.2` |
| `OLLAMA_TIMEOUT` | Request timeout in seconds before agent retries | `30` |
| `OLLAMA_MAX_RETRIES` | Max retry attempts on timeout or 5xx response | `3` |

### 9.2 Network Policy for Ollama Access

Each agent container is launched on a custom Docker bridge network with a strict allow-list:

| Traffic | Policy |
|---|---|
| Egress to Ollama cloud endpoint (port 443) | ALLOWED |
| All other outbound traffic | BLOCKED |
| Inbound from other containers | BLOCKED |
| Inbound from host processes | BLOCKED |
| Orchestrator to Agent (management port) | ALLOWED (dedicated internal channel) |

---

## 10. Marketplace Bridge

The Marketplace Bridge module allows agents to be registered and operated on OpenClaw platforms. Each agent receives a unique identity scoped to its container — credentials never leak between agents or to the host.

### 10.1 Supported Platforms (Initial)

| Platform | Integration Type | Agent Capability |
|---|---|---|
| Claw City | OpenClaw marketplace API | List, browse, transact in marketplace |
| Claw Tasks | Task queue API | Pull tasks, execute, submit results |
| OpenClaw Hub | Identity registry | Agent registration and reputation |

### 10.2 Agent Identity Model

- Each agent gets a unique `agent_id`, public key pair, and platform-specific API token
- Credentials are stored encrypted in the Orchestrator's database — never in the container filesystem
- At spawn time, credentials are injected as environment variables into the container
- Revoking a marketplace access is instant — delete the container and rotate the tokens

---

## 11. Build Roadmap

The project is divided into four phases. Each phase produces a fully testable deliverable before the next begins.

| Phase | Name | Deliverables | Est. |
|---|---|---|---|
| **P1** | Foundation | Monorepo setup, FastAPI skeleton, Next.js shell, Docker SDK integration, Redis connection, basic agent spawn + stop | 2 wks |
| **P2** | Resource Intelligence | psutil collector, Docker stats loop, WebSocket server, Redis pub/sub, live server panel in dashboard, spawn guard with hard block | 2 wks |
| **P3** | Agent Operations | Full agent lifecycle (all states), heartbeat system, agent detail page, terminal log stream, chat interface, Ollama proxy | 3 wks |
| **P4** | Marketplace & Polish | Marketplace bridge adapters (Claw City, Claw Tasks), agent identity model, metrics history page, Prometheus + Grafana, auth layer, prod Docker Compose | 3 wks |

### 11.1 Phase 1 — Detailed Task Breakdown

- [ ] Initialize monorepo (`apps/dashboard`, `apps/api`, `infra/`)
- [ ] FastAPI: `main.py`, config, health endpoint, CORS
- [ ] Docker SDK: `docker_client.py` singleton, test container create/start/stop
- [ ] Redis: async client, pub/sub channel setup
- [ ] Next.js: app router setup, layout, Tailwind, shadcn init
- [ ] **Milestone:** Spawn a container from dashboard button, see it appear in agent grid

### 11.2 Phase 2 — Detailed Task Breakdown

- [ ] `metrics_collector.py`: async 1s loop with psutil
- [ ] Docker stats poller: stream stats for all running containers
- [ ] Redis publish: push metric frames to channel
- [ ] WebSocket endpoint `/ws/metrics`: subscribe Redis, broadcast to clients
- [ ] Dashboard: `useWebSocket` hook, `ServerResourcePanel` component
- [ ] Resource guard: pre-flight checks, thresholds from config, 409 responses
- [ ] Spawn dialog: disabled state when guard would block, show reason
- [ ] **Milestone:** Live server CPU/RAM/disk/net charts updating every second in dashboard

### 11.3 Phase 3 — Detailed Task Breakdown

- [ ] Full lifecycle state machine in `orchestrator.py`
- [ ] Heartbeat tracker: Redis TTL per agent, timeout detection
- [ ] Agent detail page: terminal log stream via SSE, chat interface
- [ ] Ollama proxy endpoint in FastAPI for agent communication
- [ ] Status badge components, alert toasts for ERROR states
- [ ] **Milestone:** Spawn agent, send it a message, see response, watch heartbeat, stop agent

### 11.4 Phase 4 — Detailed Task Breakdown

- [ ] Marketplace adapter interface + Claw City adapter
- [ ] Claw Tasks adapter + task pull/submit flow
- [ ] Agent identity model: key generation, encrypted credential storage
- [ ] Metrics history page with range selectors and CSV export
- [ ] Prometheus scrape config + Grafana dashboard JSON
- [ ] JWT auth layer on all API endpoints
- [ ] Production `compose.prod.yml` with Nginx, health checks, restart policies
- [ ] **Milestone:** Full platform running in production with agents active on marketplaces

---

## 12. Environment Configuration

```env
# --- API ----------------------------------------------------
API_HOST=0.0.0.0
API_PORT=8000
SECRET_KEY=change-me-to-a-long-random-string
JWT_EXPIRE_MINUTES=1440

# --- Redis --------------------------------------------------
REDIS_URL=redis://localhost:6379/0

# --- Docker -------------------------------------------------
DOCKER_SOCKET=/var/run/docker.sock
AGENT_IMAGE=agetic-lab/openclaw-agent:latest
AGENT_NETWORK=agetic-agent-net

# --- Resource Guard Thresholds ------------------------------
GUARD_MAX_AGENTS=10
GUARD_MIN_FREE_RAM_MB=512
GUARD_MAX_CPU_LOAD_PCT=80
GUARD_MIN_FREE_DISK_GB=2

# --- Agent Defaults -----------------------------------------
DEFAULT_AGENT_MEMORY_MB=512
DEFAULT_AGENT_CPU_QUOTA=0.5

# --- Ollama -------------------------------------------------
OLLAMA_HOST=https://api.ollama.com
OLLAMA_DEFAULT_MODEL=llama3.2
OLLAMA_TIMEOUT=30

# --- Prometheus ---------------------------------------------
PROMETHEUS_PORT=9090

# --- Dashboard ----------------------------------------------
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=ws://localhost:8000
```

---

## 13. Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Agent container escapes host isolation | Critical | seccomp profiles, `cap-drop ALL`, read-only FS, regular Docker CVE patching |
| 1s metric loop overloads Redis on many agents | High | Batch frames per tick, compress payload, use Redis Streams instead of pub/sub at scale |
| Ollama cloud latency spikes stall agents | Medium | Async non-blocking calls, per-agent timeout, retry with backoff, heartbeat timeout handles hangs |
| Resource guard thresholds set too conservatively | Medium | Make all thresholds configurable in Settings page, log guard events for tuning |
| WebSocket connections drop silently | Medium | Reconnect logic in `useWebSocket` hook, connection status indicator in dashboard |
| Marketplace API contract changes | Low | Adapter pattern isolates each platform, versioned adapter interfaces |

---

*Agetic-Lab Project Blueprint v1.0 — Aamer, AI Engineer & Solutions Architect*
