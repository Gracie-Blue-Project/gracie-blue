# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). Milestones 1–23, 26, 28, and 29 are done.
- **Latest GitHub release / `HEAD` on `main`:** **`v0.1.0-beta.10`** (`b32a362`, synced with `origin/main`, older releases/runs deleted).
- **Uncommitted in working tree (verified — 309 tests passing, 0 ruff errors):**
  - **Properties Panel blank-gap fix (`ui/properties_panel/widgets.py`, `panel.py`):** Replaced `QStackedWidget` with `AutoHeightStackedWidget` and reflowed parent geometry in `CollapsibleSection.set_expanded` so shorter layer pages (`PAGE_GRID`, `PAGE_BACKGROUND`, etc.) no longer reserve `PAGE_BORDER` height above `block_props_section` (`tests/ui/test_milestone11_studio_polish.py`).
  - **Milestone 29 — Solid Color & Fabric Background Layers:** Added first-class `BackgroundLayer` (`models/layers.py`, `BackgroundYardageMode`: `"whole_piece"` vs `"visual_only"`, `fit_to_canvas` / custom bounds), `project_io.py` serialization, `BackgroundTarget` recoloring across all 4 scopes, `colorways.py`, `yardage.py` / Value Distribution, `export/_render.py`, `BackgroundGraphicsItem` canvas rendering & context menu, `LayersPanelWidget` + `BackgroundSectionMixin` (`PAGE_BACKGROUND`), and `MainWindow` wiring (`tests/ui/test_milestone29_background_layers.py`, `test_milestone11_studio_polish.py`).
  - **Milestone 28 — Designer UX Consistency Pass & Shared Studio Shell:** Extracted `ui/designer_common/chrome.py` and `inspector.py` for both designers (`dialog.py` 625 & 785 lines), unified `ALL_SLOT_COLORS`, added Eyedropper (`I` / `Alt+Click`), dynamic `> 6` slots, `Hide (H)` ref toggle, and `Save Changes` / `Save As New` / `Save & Use` to Block Designer (`tests/ui/test_milestone28_designer_consistency.py`).
  - **Tier 1.1 Fix — Selection Tool / Clear Cell on FPP & Grid Cells:** Fixed `_clear_cell` / `_clear_cells` / `_resolve_grid_layer`, multi-cell context clear, `Delete`/`Backspace` cell clearing, and `CLEAR_CELL` hit-testing (`tests/ui/test_context_menus.py`).
  - **Planning Docs & `/wishlist` Skill:** Re-prioritized `docs/ROADMAP.md` (Milestones 24–25 & 27–33), pruned promoted items in `docs/WISHLIST.md`, and added `.agents/skills/wishlist/`.

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/layers.py`: `BackgroundLayer`, `CellPlacement`, `BorderSpec`, `FloatingBlock`, `FPPLayer`.
- `src/gracie_blue/geometry/`: `borders.py`, `grid/`, `smart_transform.py`, `fpp/` (`assembly.py`, `drafting.py`, `designer_state.py`, `polygon_ops.py`).
- `src/gracie_blue/operations/`: `recolor.py` (`BackgroundTarget`), `yardage.py`, `colorways.py`, `color_harmony.py`.
- `src/gracie_blue/ui/`:
  - `designer_common/` (`chrome.py`), `block_designer/`, `fpp_designer/`
  - `properties_panel/` (`panel.py`, `background_section.py`, `widgets.py` with `AutoHeightStackedWidget` & `PAGE_BACKGROUND`), `layers_panel.py`
  - `main_window/` (`window.py`, `layers.py` with `add_background_layer`, `cells.py`, `context_menu.py`, `blocks.py`), `canvas/` (`items.py` `BackgroundGraphicsItem`, `view.py`, `render.py`, `input.py`), `icons.py` (`ALL_SLOT_COLORS`).
- `src/gracie_blue/storage/`: `project_io.py`, `library/` (SQLite), `export/` (`_render.py`, `image.py`, `*_pdf.py`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + SQLite, managed with `uv` (`uv.lock`, `pyproject.toml`). Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules & Skills:** `.agents/rules/token-hygiene.md`, `.agents/rules/session-handoff.md`, `.agents/skills/wishlist/`.
- **Release flow:** commit to `main`, create annotated tag `v0.1.0-beta.N`, push `main` and tag (`ci.yml` + `release.yml`). Ask before deleting releases.
- **Sandbox:** `git commit`, `git tag`, `git push`, and `gh` need `BypassSandbox: true`.
- **Backward compatibility:** new model fields need `__post_init__` validation and optional defaults in `storage/project_io.py`; keep canvas, `storage/export/`, yardage, cutting checklist, and PDFs in sync.
- **Before every commit:** `uv run ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run pytest -q -x --no-header` green.

## 4. Known Issues / Open Work
- **Tier 1 (Phase 5A):**
  - **Milestone 30:** Layer Relationships (grid-bound borders), overlap warnings & layer grouping.
- **Tier 2 (Phase 5B):** **Milestone 27** (shared sequence/symmetry/scrappy engine + multi-row borders), **Milestone 31** (strip quilt grids), **Milestone 32** (reusable color palettes & colorway comparison).
- **Tier 3 (Phase 6):** **Milestone 25** (Appliqué Motif Designer), **Milestone 33** (unified `operations/cut_pieces.py`, Pre-Flight check, Start Screen templates), **Milestone 24** (Laser/Cutter SVG/DXF cut sheets).
- **Tier 4 (Post-1.0):** Plugin / module system; Pantograph designer + I/O (low priority).

## 5. Immediate Next Step
1. Commit the verified Tier 1.1–1.3 + Properties Panel fix (`Clear Cell` fix, Milestone 28, Milestone 29, `AutoHeightStackedWidget`, updated docs, and `/wishlist` skill) on `main`.
2. Begin **Tier 1.4 — Milestone 30 (Layer Relationships, Overlap Warnings & Grouping)**.
