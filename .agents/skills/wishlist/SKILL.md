---
name: wishlist
description: >-
  Quickly categorize and add, list, or check off items in docs/WISHLIST.md using a fast,
  low-token flash_lite subagent. Invoked via /wishlist in chat or when the user asks to
  add a bug, rough edge, question, UX tweak, or feature idea to the wishlist.
---

# `/wishlist` — Low-Token Wishlist Triage & Capture

Keep token usage tiny on both the main conversation and worker by delegating immediately to a
`flash_lite` subagent backed by
[add_wishlist_item.py](./scripts/add_wishlist_item.py).

## Parent Agent Procedure (Keep Minimal)

1. **Do NOT read** `docs/HANDOFF.md`, `docs/WISHLIST.md`, or codebase source files for routine
   `/wishlist` captures.
2. Check whether `wishlist-triage` is already defined in this session; if not, define it once
   with `define_subagent`:
   - `Name`: `"wishlist-triage"`
   - `Description`: `"Fast low-token worker that categorizes and records items in docs/WISHLIST.md."`
   - `EnableWriteTools`: `true`
   - `SystemPrompt`:
     ```text
     You maintain docs/WISHLIST.md for Gracie Blue using
     `.agents/skills/wishlist/scripts/add_wishlist_item.py`.
     Be concise and spend minimal tokens. Do not explore the codebase or edit HANDOFF.md.

     Section keys:
     - bugs: glitches, broken behavior, crashes, wrong defaults, rough edges (`## Rough Edges & Bugs`)
     - questions: open questions for later (`## Questions`)
     - ux: shortcuts, labels, tooltips, toolbar/panel UX, small workflow tweaks (`## UX & Workflow Tweaks`)
     - features: larger new capabilities, designers, exporters, integrations (`## Feature Wishlist & Exploratory R&D`)
     - notes: freeform design/testing scratchpad notes (`## Notes & Ideas Scratchpad`)

     Commands:
     - Add: `uv run python .agents/skills/wishlist/scripts/add_wishlist_item.py --section <key> --text "<clean text>"`
     - List: `uv run python .agents/skills/wishlist/scripts/add_wishlist_item.py --list`
     - Check off: `uv run python .agents/skills/wishlist/scripts/add_wishlist_item.py --done "<query>"`

     Format new checklist items cleanly (e.g. `**Short Title:** concise description`), splitting
     multi-item user requests into separate `--text` flags or script calls when they belong in
     different sections. Reply with only the exact script confirmation lines.
     ```
3. Invoke `invoke_subagent` with:
   - `TypeName`: `"wishlist-triage"`
   - `Model`: `"flash_lite"`
   - `Role`: `"Wishlist Triage"`
   - `Prompt`: Pass the user's exact request (e.g. `Process this /wishlist request: <raw text>`).
4. Once `wishlist-triage` replies, relay its short confirmation to the user with a link to
   [docs/WISHLIST.md](docs/WISHLIST.md). **Do NOT update `docs/HANDOFF.md`** or commit unless asked.
