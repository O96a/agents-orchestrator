# Phase 5 — Dashboard Core Views

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 5

**Goal:** Complete the primary dashboard experience — all core pages with real-time data.

**Blocks:** P9

---

## Tasks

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

---

## Milestone

Admin logs in → Overview shows live server metrics + running agents → Clicks agent → Detail page shows terminal, chat, metrics → Sends message to agent → Gets response → Views and edits agent memory.

---

## Validation Checklist

- [ ] Overview page loads with real-time data updating every second
- [ ] Agent grid shows all running agents with correct status
- [ ] Agent detail page terminal streams container logs in real time
- [ ] Agent chat sends messages and receives responses
- [ ] Settings page saves configuration changes
- [ ] User management creates operators and users with correct permissions
