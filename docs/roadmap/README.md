# Build Roadmap — 12 Phases

Each phase produces a fully testable deliverable before the next begins. Every phase has a concrete milestone with pass/fail validation.

> **For agents:** Read only the phase you are currently working on to minimize token usage. Mark checklist items as completed (`[x]`) and commit back to this repo as you go.

| Phase | Name | Blocks | File |
|-------|------|--------|------|
| 1 | Foundation | All subsequent | [phase-01-foundation.md](phase-01-foundation.md) |
| 2 | Agent Template System | P3, P4, P7 | [phase-02-agent-template-system.md](phase-02-agent-template-system.md) |
| 3 | Resource Intelligence Layer | P4, P5 | [phase-03-resource-intelligence.md](phase-03-resource-intelligence.md) |
| 4 | Intelligent Orchestrator | P5, P6 | [phase-04-intelligent-orchestrator.md](phase-04-intelligent-orchestrator.md) |
| 5 | Dashboard Core Views | P9 | [phase-05-dashboard-core-views.md](phase-05-dashboard-core-views.md) |
| 6 | Pipeline Engine | P7 | [phase-06-pipeline-engine.md](phase-06-pipeline-engine.md) |
| 7 | Agent Communication Bus | P8 | [phase-07-agent-communication-bus.md](phase-07-agent-communication-bus.md) |
| 8 | Channel Integrations | — | [phase-08-channel-integrations.md](phase-08-channel-integrations.md) |
| 9 | Dashboard Advanced Views | — | [phase-09-dashboard-advanced-views.md](phase-09-dashboard-advanced-views.md) |
| 10 | Telemetry & Observability | — | [phase-10-telemetry-observability.md](phase-10-telemetry-observability.md) |
| 11 | Plugin System | — | [phase-11-plugin-system.md](phase-11-plugin-system.md) |
| 12 | Production Hardening | — | [phase-12-production-hardening.md](phase-12-production-hardening.md) |

## How to Use

1. Start with Phase 1 and complete all tasks and validation checks before moving on.
2. Each phase file contains: Goal, Blocking info, Tasks (checkbox list), Milestone, and Validation Checklist.
3. Mark tasks as `[x]` when completed and commit changes to track progress.
4. Do not skip phases — later phases depend on earlier ones as indicated in the "Blocks" column.
5. Refer to the full [PRD](../PRD.md) for architectural context, data models, and API specifications.
