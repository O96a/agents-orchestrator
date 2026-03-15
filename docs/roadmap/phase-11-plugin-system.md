# Phase 11 — Plugin System

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 11

**Goal:** Extensible plugin framework for adding agent capabilities without code changes.

---

## Tasks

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

---

## Milestone

Agent task requires external API data → Agent output contains `<plugin_call name="http_request">` → Plugin bridge executes HTTP request → Result injected back into agent context → Agent uses data to complete task.

---

## Validation Checklist

- [ ] All 5 built-in plugins load and execute successfully
- [ ] Plugin bridge parses tags from agent output correctly
- [ ] Hot-reload detects file changes and reloads plugins
- [ ] Admin can enable/disable plugins via dashboard
- [ ] Plugin security blocks disallowed URLs/operations
