# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). Milestones 1–23, 26, 28, and 29 are done.
- **Latest GitHub release / `HEAD` on `main`:** **`v0.1.0-beta.11`** (+ uncommitted UX & History polish on working tree: **334 tests passing, 0 ruff errors**).
- **Uncommitted on working tree (pending commit):**
  - **Fabric Thumbnail & Preview Zoom (`ui/palette/fabric_model.py`, `widget.py`, `actions.py`, `ui/swatch_importer/widgets.py`, `single_dialog.py`, `ui/fabric_manager/dialog.py`, `inspector.py`):** Sidebar thumbnail slider (`24–96 px`) + `Ctrl+Wheel` scaling, high-res source lookup (`_icon_size > 64`), zoomable `SwatchTilePreviewWidget` (`0.5×–3.0×`, wheel + `−`/`100%`/`+` controls), and expanded `48–180 px` gallery / stash zoom in Fabric Library Studio.
  - **Layers & Properties Panel Polish (`ui/layers_panel.py`, `ui/main_window/layers.py`, `window.py`, `ui/properties_panel/widgets.py`, `panel.py`):** Solo / Show All / Unlock All (with undo support), `Delete`/`F2`/`Space` tree shortcuts, non-grid layer type icons, initial `resizeDocks` (`220`/`440`), compact `Canvas Size` (`W × H`) row with `CollapsibleSection.set_summary()`, and locked-layer notice banner with 1-click **Unlock**.
  - **Common History Features (`operations/history.py`, `ui/history_panel.py`, `ui/main_window/`, `ui/icons.py`):** Step `created_at` timestamps, pinned named `HistorySnapshot` milestones (surviving branching & `max_steps` overflow), undoable restore, rename/delete snapshot, rename step, trim after step, clear history, jump to initial state, step filter, and `Edit` menu actions (`Ctrl+Alt+S` snapshot, Clear History) (`tests/ui/test_wishlist_ux_and_history.py`).
- **Landed in `v0.1.0-beta.11`:**
  - **Swatch Crop Box, Manual Scale & Auto-Ruler Calibration (`storage/ruler_detect.py`, `swatches.py`, `ui/swatch_importer/widgets.py`, `single_dialog.py`):** Interactive 8-handle crop box (`1:1 Square` lock or freeform), scale-locked manual width calibration, `in`/`cm` ruler units, and pure-Python FFT autocorrelation ruler detector (`detect_ruler_in_image`) with **Auto-Detect Ruler** + **Crop Ruler Out** (`tests/storage/test_ruler_detect.py`, `tests/ui/test_swatch_crop_and_ruler.py`).
  - **Fabric Deletion & Fabric Library Studio (`ui/fabric_manager/`, `storage/library/fabrics.py`, `repository.py`, `ui/palette/`, `ui/main_window/fabrics_stash.py`):** Persistent fabric deletion (`library_meta` `starter_fabrics_seeded` guard + `restore_starter_fabrics()`), palette Delete button/key & context actions, CSV/JSON round-trip export, and **Fabric Library Studio** (`Ctrl+Shift+L`) on `designer_common/chrome.py` with Gallery, Color & Value Map, Compare & 2×2 Block Audition (ΔE), Stash View, and Cleanup & Tags (`tests/storage/test_fabric_library_ops.py`, `tests/ui/test_fabric_manager.py`).
  - **Properties Panel blank-gap fix, Milestones 28–29 & Tier 1.1 (`ui/properties_panel/`, `designer_common/`, `models/layers.py`):** `AutoHeightStackedWidget`, `BackgroundLayer`, shared studio shell (`BlockDesignerDialog` / `FPPDesignerDialog`), `Clear Cell` fix, `/wishlist` skill, and updated roadmap.

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/layers.py`: `BackgroundLayer`, `CellPlacement`, `BorderSpec`, `FloatingBlock`, `FPPLayer`.
- `src/gracie_blue/geometry/`: `borders.py`, `grid/`, `smart_transform.py`, `fpp/` (`assembly.py`, `drafting.py`, `designer_state.py`, `polygon_ops.py`).
- `src/gracie_blue/operations/`: `history.py` (`DocumentHistory`, `HistoryEntry`, `HistorySnapshot`), `recolor.py` (`BackgroundTarget`), `yardage.py`, `colorways.py`, `color_harmony.py`.
- `src/gracie_blue/ui/`:
  - `designer_common/` (`chrome.py`), `block_designer/`, `fpp_designer/`, `fabric_manager/` (`dialog.py`, `dialog_actions.py`, `inspector.py`, `color_map.py`, `compare_board.py`, `cleanup_view.py`, `modes.py`)
  - `palette/` (`widget.py`, `actions.py`, `fabric_model.py` `_VirtualizedFabricView`), `swatch_importer/` (`widgets.py` `SwatchTilePreviewWidget`, `single_dialog.py`)
  - `properties_panel/` (`panel.py` locked banner & compact canvas size, `background_section.py`, `widgets.py` with `AutoHeightStackedWidget` & `CollapsibleSection.set_summary`), `layers_panel.py`, `history_panel.py`
  - `main_window/` (`window.py`, `layers.py` with `add_background_layer`, `cells.py`, `context_menu.py`, `blocks.py`), `canvas/` (`items.py` `BackgroundGraphicsItem`, `view.py`, `render.py`, `input.py`), `icons.py` (`ALL_SLOT_COLORS`).
- `src/gracie_blue/storage/`: `project_io.py`, `ruler_detect.py`, `swatches.py`, `library/` (SQLite), `export/` (`_render.py`, `image.py`, `*_pdf.py`).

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
Begin **Tier 1.4 — Milestone 30 (Layer Relationships, Overlap Warnings & Grouping)**.
