# Phase 9 — Dashboard Advanced Views

> **Full PRD Reference:** [PRD.md](../PRD.md) — Section 15, Phase 9

**Goal:** Visual pipeline builder, collaboration viewer, model comparison, advanced metrics, template marketplace.

---

## Tasks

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

---

## Milestone

Admin drags 3 agent nodes onto canvas → Connects them → Configures prompts → Clicks "Test Run" → Pipeline executes → Switches to collaboration view to watch agents work.

---

## Validation Checklist

- [ ] Pipeline builder creates valid DAG with cycle detection
- [ ] Dispatch from builder creates and runs a real pipeline
- [ ] Collaboration view shows agent interactions in real time
- [ ] Metrics page renders historical data with all range selectors
- [ ] CSV export produces valid data
