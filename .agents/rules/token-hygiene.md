---
trigger: always_on
description: Enforce scoped file reads, quiet command/test output, and minimal token usage.
---

# Token & Context Hygiene

## Scoped File Reads
- Locate targets with `rg -n` before opening files; use `AGENTS.md` to jump directly to the owning package.
- Always pass `StartLine` and `EndLine` to `read_file` to inspect only the relevant function/class (≤ 150 lines per read unless the whole small file is needed).
- Never re-read files or slices already present in context.
- Never read or search `.venv/`, `**/__pycache__/`, `uv.lock`, `packaging/icons/`, `assets/`, `*.svg`, `examples/*.gracie`, `docs/history/`, or `docs/USER_GUIDE.md` (unless the task is specifically about docs/assets).

## Search & Command Discipline
- Use `rg` (honors `.gitignore` + `.ignore`); never run `grep -r` or `find` from the repo root.
- Batch independent read-only tool calls in parallel.
- Keep shell stdout compact: use quiet flags (`-q`, `--no-header`, `git diff --stat`) and cap noisy output (`| tail -20`). Never dump full diffs, lockfiles, or verbose logs into context.

## Quiet Linting & Targeted Testing
- While iterating, lint only touched files (`uv run ruff check -q <path>`) and run targeted tests first (`QT_QPA_PLATFORM=offscreen uv run pytest -q tests/<subpkg>/test_x.py::test_name` or `-k <expr>`).
- Run the full suite (`QT_QPA_PLATFORM=offscreen uv run pytest -q -x --no-header`) and full lint (`uv run ruff check -q .`) once at the end before finishing or committing.

## Edits & Responses
- Keep `edit_file` targets minimal (just enough surrounding lines to be unique) and bundle multiple edits to the same file in one call.
- Keep responses concise; link files instead of pasting unchanged code or re-summarizing artifacts.
