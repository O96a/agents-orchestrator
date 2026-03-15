# 🧪 Agentic Lab

**Unified Agent Operations Platform** — Deploy, monitor, orchestrate, and communicate with template-based AI agents from a single dashboard.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-green.svg)](https://python.org)
[![Next.js 15](https://img.shields.io/badge/Next.js-15-black.svg)](https://nextjs.org)

---

## Overview

Agentic Lab merges the orchestration engine of [mehaisi-swarm](https://github.com/O96a/mehaisi-swarm) with a monitoring-first control plane into one production-grade system. An **Ollama-powered intelligent orchestrator** lets you deploy and manage AI agents conversationally from the dashboard.

### Key Features

- **Template-Based Agent Deployment** — YAML-defined agent types (OpenClaw, Claude Code, Codex, Researcher, Custom). Add new types by dropping a YAML file.
- **Intelligent Orchestrator** — Conversational AI brain that recommends deployments, decomposes tasks, and manages agents.
- **Resource Intelligence** — 1-second telemetry for host + containers, spawn guards that block deployment when resources are tight.
- **Multi-Architecture** — Deploy agents in full Docker isolation or collaborative mode (shared network + message bus).
- **Pipeline Engine** — Visual DAG builder for multi-agent workflows with dependency resolution and feedback loops.
- **Multi-Channel** — Dashboard, WhatsApp, Telegram, CLI, Webhooks — with role-based access control.
- **Production Observability** — Prometheus + Grafana + heartbeat tracking + alerts + scheduled reports.
- **Plugin System** — Hot-reloadable plugins extending agent capabilities.

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│              Dashboard (Next.js 15)                      │
│  Orchestrator Chat · Agent Grid · Pipeline Builder       │
└────────────────────────┬────────────────────────────────┘
                         │ REST + WebSocket
                         ▼
┌─────────────────────────────────────────────────────────┐
│            Orchestrator API (FastAPI)                     │
│  AI Brain · Agent Lifecycle · Resource Guard · Pipelines │
└──────┬──────────┬──────────┬──────────┬─────────────────┘
       │          │          │          │
       ▼          ▼          ▼          ▼
  PostgreSQL    Redis     Docker    Channels
  (persist)   (pub/sub)  (agents)  (WA/TG/CLI)
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend** | Python 3.12+, FastAPI, SQLAlchemy, Alembic, Celery |
| **Frontend** | Next.js 15, TailwindCSS v4, shadcn/ui, Recharts, Zustand, ReactFlow |
| **Database** | PostgreSQL 16, Redis 7 |
| **Runtime** | Docker Engine 24+ |
| **LLM** | Ollama Cloud |
| **Observability** | Prometheus, Grafana |
| **Proxy** | Caddy (auto-TLS) |

---

## Quick Start

### Prerequisites

- Docker Engine 24+ and Docker Compose v2
- Node.js 20+ (for WhatsApp sidecar, optional)
- Ollama cloud account

### Setup

```bash
# Clone the repo
git clone https://github.com/O96a/agentic-lab.git
cd agentic-lab

# Copy environment config
cp .env.example .env
# Edit .env — set SECRET_KEY, ADMIN_PASSWORD, OLLAMA_HOST, etc.

# Start all services
docker compose -f infra/docker/compose.dev.yml up -d

# Seed the database (admin user + default templates)
docker compose exec api python scripts/seed.py

# Open the dashboard
open http://localhost:3000
```

### Default Login

- **Email:** `admin@agentic-lab.local`
- **Password:** (set in `.env` as `ADMIN_PASSWORD`)

---

## Agent Templates

Agent types are defined by YAML files in `templates/agents/`. Add new agent types without code changes.

| Template | Description | Default RAM |
|----------|-------------|-------------|
| `openclaw` | Marketplace browsing, transactions | 1024Mi |
| `nanoclaw` | Lightweight task execution | 512Mi |
| `claude-code` | Code generation, review, debugging | 2048Mi |
| `codex` | Code analysis, completion | 2048Mi |
| `researcher` | Web research, summarization | 1024Mi |
| `writer` | Documents, reports, articles | 1024Mi |
| `analyst` | Data analysis, metrics | 1024Mi |
| `generic` | Minimal base for custom prompts | 512Mi |

### Creating a Custom Template

```yaml
# templates/agents/my-agent.yaml
apiVersion: agentic-lab/v1
kind: AgentTemplate
metadata:
  name: my-agent
  displayName: "My Custom Agent"
  description: "Does something useful"
  category: "custom"
  version: "1.0.0"
spec:
  container:
    image: "python:3.12-slim"
    command: ["python", "/agent/main.py"]
  resources:
    memory: "1024Mi"
    cpu: "0.5"
  network:
    defaultMode: "isolated"
  llm:
    defaultModel: "llama3.2"
  persistence:
    mode: "stateful"
```

---

## Access Control

| Role | Dashboard | Orchestrator | Agents | Channels |
|------|-----------|-------------|--------|----------|
| **Admin** | Full access | ✅ | Full control | All |
| **Operator** | Limited views | ❌ | Message only | WA, TG |
| **User** | ❌ | ❌ | Assigned agents | WA, TG |

---

## Project Structure

```
agentic-lab/
├── apps/
│   ├── api/              # FastAPI backend
│   ├── dashboard/        # Next.js 15 frontend
│   └── whatsapp-sidecar/ # Baileys (Node.js)
├── templates/
│   ├── agents/           # Agent YAML templates
│   └── pipelines/        # Pipeline YAML templates
├── plugins/              # Hot-reloadable plugins
├── infra/
│   ├── docker/           # Docker Compose files
│   ├── caddy/            # Reverse proxy config
│   ├── prometheus/       # Scrape config
│   └── grafana/          # Dashboard JSONs
├── scripts/              # Setup, seed, backup
├── tests/                # Unit + integration tests
├── PRD.md                # Full product requirements
├── .env.example          # Environment template
└── README.md
```

---

## Documentation

- [PRD.md](PRD.md) — Complete product requirements (18 sections, 12 build phases)

---

## License

MIT © Aamer
