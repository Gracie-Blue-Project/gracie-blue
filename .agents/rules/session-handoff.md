---
trigger: always_on
description: Always consult docs/HANDOFF.md at session start and keep it updated after meaningful work.
---

# Session Handoff Workflow

## Start of Session / Task
- Before broad codebase exploration, read `docs/HANDOFF.md` (`StartLine=1`, `EndLine=120`) to load the current release/commit state, recent uncommitted or landed work, architecture pointers, constraints, and immediate next steps.
- Only inspect files beyond `docs/HANDOFF.md` and `AGENTS.md` when the task needs implementation details.

## Updating `docs/HANDOFF.md`
- Whenever you complete a feature, bugfix, meaningful refactor, or release — or before finishing a multi-step session — update `docs/HANDOFF.md` in place so the next session starts immediately with accurate context.
- Record:
  1. Latest GitHub release tag, recent commits on `main`, and any verified uncommitted changes in the working tree.
  2. Current test count (`pytest`) and `ruff` status observed after the final code edit.
  3. Newly added or moved key modules/symbols in Section 2 (`Architecture & Key Files`).
  4. Updated open milestones/blockers and the concrete `Immediate Next Step`.
- Keep `docs/HANDOFF.md` concise (~45–70 lines): prune superseded bullets instead of appending chronological logs.
