# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy, Shapely, and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). **Feature freeze until `v1.0.0`** — active work is the **Road to 1.0 Refinement Track (R1–R6)** in `docs/ROADMAP.md`.
- **Latest GitHub release:** **`v0.1.0-beta.18`** on `main` (**R4**, **R4.5 Precision Studio**, **`LayersPanel` grouped-tree `SIGSEGV` fix**, **`CanvasBackgroundSpec` replacing `BackgroundLayer`**, and refreshed **`README.md`** — **449 tests passing, 0 ruff errors**).
- **Landed in `v0.1.0-beta.18`:**
  - **Persistence & Pack I/O (`storage/project_io.py`, `block_io.py`, `fpp_io.py`, `motif_io.py`, `session.py`, `ui/main_window/file_ops.py`):** Preserved all 8 `Fabric` fields (incl. `fabric_type="sketch"`), `ReferenceLayer.group_id`, colorway `modular_blocks` int keys, `Block.is_builtin`, `Block.fpp_pattern` + `Patch.fpp_*`, `FPPPiece.fussy_cut`, companion fields, and portable ZIP swatches/refs with path-safety caps; atomic writes, `allow_nan=False`, and crash-safe autosave recovery.
  - **SQLite Library & Swatches (`storage/library/`, `storage/swatches.py`):** Atomic transactional migrations (`_run_migration_tx`), future `user_version` rejection, blank-name v2 backfill, `starter_fpp_seeded` flag, `merge_fabrics()` palette/revert preservation, Unicode FTS5 + escaped `LIKE` fallback, corrupt JSON guards, `Image.init()` WebP dedupe, atomic swatch writes, RGBA/16-bit normalization, resilient folder import.
  - **Quilting Math & Nesting (`operations/cut_nesting.py`, `cut_pieces.py`, `yardage.py`, `strip_cutting.py`, `stash_planner/backing_precuts.py`, `geometry/border_pieced.py`, `borders.py`, `grid/strip.py`):** Zero-drop nesting (wholecloth `BackgroundLayer` skipped), exact outward-offset cut bboxes, ceil 1/8" rounding, 45° diagonal binding joins, 1/2" backing panel seams (`1.0"` loss/join), wholecloth `>WOF` panels, `build_wof_cutting_diagram()` parity, fractional-offset pieced borders, clipped on-point setting triangles.
  - **Physical-Inch Exports (`storage/export/*`, `geometry/fpp/templates.py`, `geometry/grid/templates.py`):** PNG 300 DPI metadata, 1"×1" scale box + `overlap_in` marks, `QApplication`-safe `_ensure_gui_app()`, SVG parity, Shapely needle-turn appliqué offsets, non-convex FPP outlines, rotated Assembly Key, R12 DXF `LTYPE`/Z/centered ASCII labels (`$INSUNITS=1`), collision-safe filenames.
- **R4.5 (Milestone 37 — pure PySide6 + NumPy + Shapely, zero new deps):**
  - **Shared Drafting Core & Controls (`geometry/drafting_grid.py`, `ui/designer_common/precision_controls.py`):** 5 grid modes (`rectangular`, physical `inch`, 45° `octagonal`, `polar`, 60° `isometric`), layered magnetic snaps (`tolerance=0.032`, vertex > intersection > midpoint/third > guide/construction > edge > grid, `Alt` suspend, `Shift` 15° lock, smart alignment guides), ruler guides, construction lines & compass circles, `NumericInputState` type-while-dragging, `PrecisionHudLabel`, and Sobel edge detection.
  - **Block Designer (`geometry/block_builder/precision.py`, `ui/block_designer/canvas_precision.py`, `dialog.py`):** `EDIT_VERTICES`, `OFFSET_SEAM`, `CONSTRUCTION` (`V`/`O`/`G`), auto-extend, sewability warning overlay, Arrow nudge (`1/16"` / `1/4"`), `SQUARE_IN_SQUARE`/`HOURGLASS`/`STRIP_SET` subunits & span stamping, compact **`Draft ▾`** menu (`1280×720` safe).
  - **FPP Designer (`geometry/fpp/precision.py`, `ui/fpp_designer/canvas_precision.py`, `canvas.py`, `canvas_input.py`, `dialog.py`):** `OFFSET_SEAM`, `SPLIT_SECTION`, `ORDER_PIECES`, `CONSTRUCTION` (`O`/`B`/`N`/`G`), zero-Y-seam parallel seam slide, `Ctrl+drag` T-junction slide, radial fan split, `ROTATE_4`/`OCTAGONAL_8` symmetry, manual green/red piece sequencer, non-square `_canvas_rect()` scaling, Sobel photo edge overlay, compact **`View ▾`** menu (`1280×720` safe).
  - **Tests:** Added R4 suites (`test_r4_persistence_roundtrip.py`, `test_r4_sqlite_and_swatches.py`, `test_r4_quilting_math_accuracy.py`, `test_r4_export_physical_scale.py`) + R4.5 suites (`test_precision_drafting_grids_and_snaps.py`, `test_block_designer_precision_tools.py`, `test_fpp_designer_precision_tools.py`) + `test_layers_panel_grouped_visibility.py`; updated `test_milestone17_fpp_studio.py` (`starter_fpp_seeded`) and `test_ui_milestone6.py` (magnetic snap test point `(0.26, 0.51)`).
- **Bugfix (`LayersPanel` grouped-tree `SIGSEGV`), `CanvasBackgroundSpec` & `README.md`:** Fixed C++ use-after-free crash when toggling layer/group checkboxes while a layer group exists (`ui/layers_panel_tree.py`: in-place grouped `populate_layer_tree` + structure signatures; `ui/layers_panel.py`: `_in_item_changed` deferral guard). Replaced `BackgroundLayer` with document-level `CanvasBackgroundSpec` (solid color or optional wholecloth fabric with yardage/colorway/swap/export support and legacy `.gracie` migration) in `models/document.py`, `storage/project_io.py`, `operations/`, `ui/canvas/`, `storage/export/_render.py`, and `ui/properties_panel/panel.py` (Quilt Canvas section); deleted `background_section.py`. Refreshed `README.md` to match current beta scope and Road to 1.0 status.

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/`: `assets.py`, `layers.py`, `document.py`.
- `src/gracie_blue/geometry/`: `drafting_grid.py`, `applique_motif.py`, `borders.py`, `border_pieced.py`, `grid/`, `smart_transform.py`, `block_builder/` (`precision.py`), `fpp/` (`precision.py`).
- `src/gracie_blue/operations/`: `cut_pieces.py`, `cut_nesting.py`, `preflight.py`, `archetypes.py`, `yardage.py`, `strip_cutting.py`, `pattern_engine.py`, `palettes.py`, `layer_relationships.py`, `photo_quilt/`, `history.py`, `recolor.py`, `colorways.py`.
- `src/gracie_blue/ui/`:
  - `designer_common/`: `chrome.py` (shared shell, DPI/layout helpers), `precision_controls.py` (`DraftingGridPicker`, `SnapOptionsPopoverButton`, `NumericInputState`, `PrecisionHudLabel`, scene painters)
  - `cutter_export_dialog.py`, `preflight_dialog.py`, `start_screen.py`, `motif_designer/`, `block_designer/` (`canvas_precision.py`), `fpp_designer/` (`canvas_precision.py`), `fabric_manager/`, `photo_quilt/`, `swatch_importer/`
  - `palette/`, `main_window/` (`WINDOW_STATE_VERSION = 4`), `properties_panel/`, `layers_panel*.py`, `history_panel.py`, `workspace_layouts.py`, `canvas/`, `rulers.py`, `theme.py`, `icons.py`.
- `src/gracie_blue/storage/`: `project_io.py`, `starter_blocks_extra.py`, `starter_motifs.py`, `motif_io.py`, `swatches.py`, `library/` (SQLite v6), `export/`.

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + NumPy + Shapely + SQLite, managed with `uv`. Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules:** `.agents/rules/token-hygiene.md`, `.agents/rules/session-handoff.md`, `.agents/rules/brainstorming-dependencies.md`, `.agents/rules/backward-compatibility.md`.
- **Sandbox & Releases:** `git commit`, `git tag`, `git push`, `uv add/lock`, and `gh` need `BypassSandbox: true`; use `uv run --no-sync` inside the sandbox. Never push/tag/release unless asked.
- **Qt Safety:** Do not call `QApplication.setStyle`/`setFont`/`setStyleSheet` globally inside UI tests after prior tests have run; scope style/stylesheet checks locally on the widget under test, and escape `&` as `&&` in widget labels.
- **Before every commit:** `uv run --no-sync ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run --no-sync pytest -q -x --no-header` green.

## 4. Road to 1.0 Refinement Track (`docs/ROADMAP.md`)
- **R1 — Cross-Platform Layout, DPI & CI Reliability Pass:** *(Done)*
- **R2 — End-to-End Quilter Workflow & Ergonomics Audit:** *(Done)*
- **R3 — Performance & Responsiveness Pass (Large Quilts & Libraries):** *(Done)*
- **R4 — Accuracy, Persistence & Export QA Hardening:** *(Done)*
- **R4.5 — Block & FPP Designer Precision Studio:** *(Done)*
- **R5 — Documentation, Examples & In-App Help Sync** *(Next)*
- **R6 — Code Health, Final Bug Bash & `v1.0.0` Release Candidate**
- **Tier 4 (Post-1.0 / Exploratory):** Plugin / module system; Pantograph designer + I/O; remaining `docs/WISHLIST.md`.

## 5. Immediate Next Step
Begin **R5 — Documentation, Examples & In-App Help Sync** (refresh `docs/USER_GUIDE.md`, in-app shortcuts/help, and regenerate example quilts if needed).
