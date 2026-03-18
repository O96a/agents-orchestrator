# Phase 11 — Plugin System

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 11

**Goal:** Extensible plugin framework for adding agent capabilities without code changes.

---

## Tasks

- [x] **11.1** Plugin base: `plugins/base.py` — `BasePlugin` ABC with `execute()`, `get_schema()` (Section 13.1)
- [x] **11.2** Plugin manager: `services/plugin_manager.py` — discovery, registration, execution, toggle, hot-reload
- [x] **11.3** Plugin bridge: parse `<plugin_call>` tags from agent output, route to plugin, inject result
- [x] **11.4** File watcher: monitor `plugins/` directory, auto-reload on change (watchdog, 100ms debounce)
- [x] **11.5** Built-in plugins: `http_request.py`, `json_transform.py`, `send_email.py`, `file_ops.py`, `shell_exec.py`
- [x] **11.6** Plugin security: URL allowlist for http_request, operation allowlist for shell_exec
- [x] **11.7** Plugin router: `routers/plugins.py` — list, toggle enable/disable
- [x] **11.8** Dashboard: Plugins page — plugin list with toggle switches, config preview, version info
- [x] **11.9** Plugin execution logging: all invocations logged to `events` table
- [x] **11.10** Unit tests: plugin loading, execution, bridge parsing, hot-reload, security

---

## Milestone

Agent task requires external API data → Agent output contains `<plugin_call name="http_request">` → Plugin bridge executes HTTP request → Result injected back into agent context → Agent uses data to complete task.

---

## Validation Checklist

- [x] All 5 built-in plugins load and execute successfully
- [x] Plugin bridge parses tags from agent output correctly
- [x] Hot-reload detects file changes and reloads plugins
- [x] Admin can enable/disable plugins via dashboard
- [x] Plugin security blocks disallowed URLs/operations

---

## Implementation Notes

### Files Created
- `plugins/base.py` — `BasePlugin` ABC + `PluginError`
- `plugins/http_request.py` — HTTP request plugin (URL allowlist via `PLUGIN_HTTP_ALLOWLIST`)
- `plugins/json_transform.py` — JSON transform: extract, filter, sort, merge, stringify, parse
- `plugins/send_email.py` — SMTP email plugin (configurable via `PLUGIN_SMTP_*` env vars)
- `plugins/file_ops.py` — Sandboxed file ops within `PLUGIN_FILE_OPS_BASE_DIR`
- `plugins/shell_exec.py` — Allowlisted shell execution via `PLUGIN_SHELL_ALLOWLIST`
- `apps/api/services/plugin_manager.py` — Discovery, registry, toggle, execution, 100 ms polling watcher
- `apps/api/services/plugin_bridge.py` — `<plugin_call>` tag parser + result injector + event logger
- `apps/api/schemas/plugin.py` — Pydantic response schemas
- `apps/api/routers/plugins.py` — REST endpoints: list, get, toggle, execute, reload
- `apps/dashboard/app/plugins/page.tsx` — Plugins dashboard page with toggle switches
- `tests/unit/test_plugin_system.py` — 37 unit tests (all passing)

### Files Modified
- `apps/api/main.py` — Wired plugin manager lifecycle + plugins router
- `apps/api/requirements.txt` — Added `watchdog==6.0.0`
- `apps/dashboard/components/Sidebar.tsx` — Added Plugins nav item

### Security Measures (Task 11.6)
- `http_request`: host must be in `PLUGIN_HTTP_ALLOWLIST` (fail-closed, empty = block all)
- `shell_exec`: binary must be in `PLUGIN_SHELL_ALLOWLIST` (fail-closed); uses `asyncio.create_subprocess_exec` (no shell=True); minimal env
- `file_ops`: all paths resolved and checked against base dir to prevent traversal
- `send_email`: uses `ssl.create_default_context()` for TLS

### Environment Variables
| Variable | Plugin | Default | Description |
|---|---|---|---|
| `PLUGIN_HTTP_ALLOWLIST` | http_request | _(empty — blocks all)_ | Comma-separated allowed hostnames |
| `PLUGIN_SMTP_HOST` | send_email | `localhost` | SMTP server host |
| `PLUGIN_SMTP_PORT` | send_email | `587` | SMTP port |
| `PLUGIN_SMTP_USER` | send_email | _(empty)_ | SMTP username |
| `PLUGIN_SMTP_PASSWORD` | send_email | _(empty)_ | SMTP password |
| `PLUGIN_SMTP_FROM` | send_email | `noreply@agents-orchestrator.local` | From address |
| `PLUGIN_SMTP_TLS` | send_email | `true` | Use STARTTLS |
| `PLUGIN_FILE_OPS_BASE_DIR` | file_ops | `/tmp/agentic_lab` | Sandbox directory |
| `PLUGIN_SHELL_ALLOWLIST` | shell_exec | _(empty — blocks all)_ | Comma-separated allowed commands |

