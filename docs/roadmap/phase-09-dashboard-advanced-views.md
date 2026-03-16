# Phase 9 — Dashboard Advanced Views

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 9

**Goal:** Visual pipeline builder, collaboration viewer, model comparison, advanced metrics, template marketplace.

---

## Tasks

- [x] **9.1** Pipeline builder: ReactFlow-based visual DAG editor (`PipelineBuilder.tsx`)
- [x] **9.2** Node palette: draggable agent-role nodes (Researcher, Coder, Writer, Analyst, Custom)
- [x] **9.3** Edge connections: drag from output → input. Shift+drag for feedback edges (dashed)
- [x] **9.4** Node config panel: click node → right sidebar with prompt editor, agent selector, priority
- [x] **9.5** Cycle detection: real-time validation, highlight problematic edges in red
- [x] **9.6** Dispatch: "Test Run" button sends DAG to `POST /pipelines/from-dag`
- [x] **9.7** Save as template: export visual DAG as YAML pipeline template
- [x] **9.8** Collaboration view: `CollaborationView.tsx` — chat-style timeline showing agent-to-agent communication within a pipeline
- [x] **9.9** Model comparison page: side-by-side agent outputs using different models (Ollama model selector)
- [x] **9.10** Metrics history page: Recharts with range selectors (1h / 6h / 24h / 7d), per-agent breakdown table, CPU heatmap
- [x] **9.11** CSV export: download metrics and events for a selected time range
- [x] **9.12** Template editor: Monaco YAML editor with validation, preview panel, upload via drag-and-drop
- [x] **9.13** Agent memory viewer/editor: Monaco editor for MEMORY.md with diff view
- [x] **9.14** Integration tests: pipeline builder → dispatch → view collaboration

---

## Milestone

Admin drags 3 agent nodes onto canvas → Connects them → Configures prompts → Clicks "Test Run" → Pipeline executes → Switches to collaboration view to watch agents work.

---

## Validation Checklist

- [x] Pipeline builder creates valid DAG with cycle detection
- [x] Dispatch from builder creates and runs a real pipeline
- [x] Collaboration view shows agent interactions in real time
- [x] Metrics page renders historical data with all range selectors
- [x] CSV export produces valid data
