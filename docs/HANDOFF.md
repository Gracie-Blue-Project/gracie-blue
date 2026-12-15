# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). Milestones 1–23, 26, 28, 29, and 34 are done.
- **Latest GitHub release / `HEAD` on `main`:** **`v0.1.0-beta.12`** (plus uncommitted **Milestone 34** work in progress on `main`; **339 tests passing, 0 ruff errors**).
- **Uncommitted Milestone 34 (Studio Visual Identity, Theme Polish & Design Wall Mode):**
  - Gracie Indigo `LIGHT_STUDIO`/`DARK_STUDIO` palettes (`#2B5B9E`/`#4F83CC`), neutral drafting surrounds, slim `QScrollBar` QSS, label roles (`muted`, `section`, `accent`, `numeric`), `resolve_parent_palette()`, and `primary`/`danger`/`compact` button roles unclipping `100%`/WOF/reset controls (`ui/theme.py`, `ui/fabric_manager/inspector.py`, `ui/swatch_importer/single_dialog.py`).
  - 3-layer soft quilt drop-shadow (`ui/canvas/render.py`), accent ruler hairline + floating `DesignWallOverlayBar` (`ui/rulers.py`, `ui/main_window/`) hiding docks/toolbars/rulers in `Tab` Design Wall Mode (`Step Back` ~65%, Grayscale, Grid, Fit, Exit), and Dark Studio adaptation across `PhotoToQuiltDialog`, `YardageDialog`, `SmartStashPlannerDialog`, `HeroPaletteDialog`, `StashManagerDialog`, and core dialogs (`tests/ui/test_milestone34_theme_and_design_wall.py`).
- **Landed in `v0.1.0-beta.12`:**
  - **Fabric Thumbnail & Preview Zoom (`ui/palette/fabric_model.py`, `widget.py`, `actions.py`, `ui/swatch_importer/widgets.py`, `single_dialog.py`, `ui/fabric_manager/dialog.py`, `inspector.py`):** Sidebar thumbnail slider (`24–96 px`) + `Ctrl+Wheel` scaling, high-res source lookup (`_icon_size > 64`), zoomable `SwatchTilePreviewWidget` (`0.5×–3.0×`, wheel + `−`/`100%`/`+` controls), and expanded `48–180 px` gallery / stash zoom in Fabric Library Studio.
  - **Layers & Properties Panel Polish (`ui/layers_panel.py`, `ui/main_window/layers.py`, `window.py`, `ui/properties_panel/widgets.py`, `panel.py`):** Solo / Show All / Unlock All (with undo support), `Delete`/`F2`/`Space` tree shortcuts, non-grid layer type icons, initial `resizeDocks` (`220`/`440`), compact `Canvas Size` (`W × H`) row with `CollapsibleSection.set_summary()`, and locked-layer notice banner with 1-click **Unlock**.
  - **Common History Features (`operations/history.py`, `ui/history_panel.py`, `ui/main_window/`, `ui/icons.py`):** Step `created_at` timestamps, pinned named `HistorySnapshot` milestones (surviving branching & `max_steps` overflow), undoable restore, rename/delete snapshot, rename step, trim after step, clear history, jump to initial state, step filter, and `Edit` menu actions (`Ctrl+Alt+S` snapshot, Clear History) (`tests/ui/test_wishlist_ux_and_history.py`).
  - **Documentation, License Switch & Testing Guide (`README.md`, `LICENSE`, `NOTICE`, `pyproject.toml`, `ui/help_dialog.py`, `docs/`):** Switched software license to GNU GPLv3 (`GPL-3.0-or-later`, permitting commercial quilting while protecting against proprietary forks); rewrote `README.md` with transparent AI-assisted beta status and `assets/Gracie Blue Screenshot.png`; synced in-app User Guide and `docs/USER_GUIDE.md`; streamlined `docs/TESTING_GUIDE.md` and `SWATCH_CAPTURE_GUIDE.md`.
- **Previous releases (pruned on GitHub; kept in git history):** Swatch Crop Box, Manual Scale & Auto-Ruler Calibration (`ruler_detect.py`), Fabric Library Studio (`Ctrl+Shift+L`), Persistent Deletion, Properties Panel blank-gap fix, and Milestones 28–29 (`v0.1.0-beta.11`).

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/layers.py`: `BackgroundLayer`, `CellPlacement`, `BorderSpec`, `FloatingBlock`, `FPPLayer`.
- `src/gracie_blue/geometry/`: `borders.py`, `grid/`, `smart_transform.py`, `fpp/` (`assembly.py`, `drafting.py`, `designer_state.py`, `polygon_ops.py`).
- `src/gracie_blue/operations/`: `history.py` (`DocumentHistory`, `HistoryEntry`, `HistorySnapshot`), `recolor.py` (`BackgroundTarget`), `yardage.py`, `colorways.py`, `color_harmony.py`.
- `src/gracie_blue/ui/`:
  - `designer_common/` (`chrome.py`), `block_designer/`, `fpp_designer/`, `fabric_manager/` (`dialog.py`, `dialog_actions.py`, `inspector.py`, `color_map.py`, `compare_board.py`, `cleanup_view.py`, `modes.py`)
  - `palette/` (`widget.py`, `actions.py`, `fabric_model.py` `_VirtualizedFabricView`), `swatch_importer/` (`widgets.py` `SwatchTilePreviewWidget`, `single_dialog.py`)
  - `properties_panel/` (`panel.py` locked banner & compact canvas size, `background_section.py`, `widgets.py` with `AutoHeightStackedWidget` & `CollapsibleSection.set_summary`), `layers_panel.py`, `history_panel.py`
  - `main_window/` (`window.py`, `layers.py` with `add_background_layer`, `cells.py`, `context_menu.py`, `blocks.py`, `settings_theme.py` Design Wall Mode), `canvas/` (`items.py` `BackgroundGraphicsItem`, `view.py`, `render.py` 3-layer shadow, `input.py`), `rulers.py` (`DesignWallOverlayBar`), `theme.py` (`resolve_parent_palette`, Gracie Indigo), `icons.py` (`ALL_SLOT_COLORS`).
- `src/gracie_blue/storage/`: `project_io.py`, `ruler_detect.py`, `swatches.py`, `library/` (SQLite), `export/` (`_render.py`, `image.py`, `*_pdf.py`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + SQLite, managed with `uv` (`uv.lock`, `pyproject.toml`). Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules & Skills:** `.agents/rules/token-hygiene.md`, `.agents/rules/session-handoff.md`, `.agents/rules/brainstorming-dependencies.md`, `.agents/skills/wishlist/`.
- **Release flow:** commit to `main`, create annotated tag `v0.1.0-beta.N`, push `main` and tag (`ci.yml` + `release.yml`). Ask before deleting releases.
- **Sandbox:** `git commit`, `git tag`, `git push`, and `gh` need `BypassSandbox: true`.
- **Backward compatibility:** new model fields need `__post_init__` validation and optional defaults in `storage/project_io.py`; keep canvas, `storage/export/`, yardage, cutting checklist, and PDFs in sync.
- **Before every commit:** `uv run ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run pytest -q -x --no-header` green.

## 4. Known Issues / Open Work
- **Tier 1 (Phase 5A — Studio Polish & Flagship Refinements):**
  - **Milestone 35 *(Next)*:** Fabric Library Studio & Swatch Preview Refinement (full-width `QSplitter` preview, clipped `%`/WOF fixes, pan/scale bar/lightbox, Color Map lasso & Value bar, Compare Board drag-reorder).
  - **Milestone 36:** Photo-to-Quilt & Photo-to-FPP Studio v2 (OKLab/CIELAB, prefix-sum BSP, focal-area weighting, interactive crop/palette strip, textured preview, `QThread` worker; `numpy` approved for M36 when started).
- **Tier 2 (Phase 5B — Core Quilting Layout & Palette Power):** **Milestone 30** (Layer Relationships, Overlap Warnings & Grouping), **Milestone 32** (Reusable Color Palettes & Expanded Colorways), **Milestone 27** (Shared Layout Pattern, Symmetry & Scrappy Engine + multi-row borders), **Milestone 31** (Strip Quilt Grids).
- **Tier 3 (Phase 6 — Workshops, Unified Pipeline & Manufacturing Exports):** **Milestone 25** (Appliqué Motif Designer), **Milestone 33** (Unified `operations/cut_pieces.py`, Pre-Flight check, Start Screen templates), **Milestone 24** (Laser/Cutter SVG/DXF cut sheets; candidate optional dep `shapely` for M25/M24 pending approval).
- **Tier 4 (Post-1.0):** Plugin / module system; Pantograph designer + I/O (low priority).

## 5. Immediate Next Step
Begin **Tier 1 — Milestone 35 (Fabric Library Studio & Swatch Preview Refinement)**.
