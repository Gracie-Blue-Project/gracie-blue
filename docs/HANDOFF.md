# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy, Shapely, and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). **Feature freeze until `v1.0.0`** — active work is the **Road to 1.0 Refinement Track (R1–R6)** in `docs/ROADMAP.md`.
- **Latest GitHub release:** **`v0.1.0-beta.17`** on `main` (**406 tests passing, 0 ruff errors**, clean working tree). Older beta releases/builds pruned.
- **Included in `v0.1.0-beta.17` (R2 + R3):**
  - **R3 — Performance & Responsiveness Pass (Large Quilts & Libraries):**
    - **Cutter Nesting (`operations/cut_nesting.py`, `ui/cutter_export_dialog.py`):** Cached shape variants, guard bboxes, rect fast-path, score pruning, dead-anchor pruning, and `set_coordinates` fast translate (`classic_sampler` `1,373 ms → 466 ms`, 36 Pineapples `20,971 ms → 3,805 ms`, 0 overlaps). Added 120 ms debounce timer & reused existing plans on score/label overlay toggles.
    - **Photo-to-Quilt & FPP BSP (`operations/photo_quilt/`):** `float32` bilateral smoothing (`color_ops.py`), vectorized `bincount` k-means (`float64` return types), vectorized `srgb_to_oklab` & `np.argmin` fabric subset matching (`common.py`), and hoisted `w_lab`/`w_q` + quicksort in `_best_bsp_split_for_leaf()` (`fpp_bsp.py`).
    - **FPP Validation BBox Filters (`geometry/fpp/polygon_ops.py`, `assembly.py`):** Precomputed piece bboxes skip non-adjacent `_shared_seam_segments` calls (`validate_all_sections ×10`: `34.3 ms → 9.3 ms`; `auto_number ×5`: `35.7 ms → 10.3 ms`).
    - **200+ Fabric Library & Texture LRU (`ui/fabric_manager/color_map.py`, `ui/textures.py`):** Cached layout with O(1) spatial-hash de-overlap & scaled tile cache (`ColorMap` 2nd paint `17.9 ms → 4.4 ms`); bounded `OrderedDict` LRU caches (`MAX_PIXMAP_CACHE_ENTRIES = 256`).
    - **Drag-Paint Fast Path & Debounced Stash Meter (`ui/canvas/render.py`, `ui/main_window/`):** Modular grid now uses `_brush_cache`; added in-place `update_painted_cell_fast()` (`25.7 ms → 3.1 ms/cell` on repainted hex cells) and 150 ms debounced `_stash_meter_timer` for `record_history=False` edits (flushed synchronously on stroke finish / `record_history=True`, stopped in `closeEvent()`).
  - **R2 — End-to-End Quilter Workflow & Ergonomics Audit:**
    - Restored Grid/Border fine-tuning visibility (`widgets.py`, `grid_section.py`), fixed geometry on 11 built-in quilt blocks (`starter_blocks_extra.py`), resolved `Ctrl+Shift+F` collision (`FPP Designer` → `Ctrl+Alt+F`), prevented `Tab` hijacking into Design Wall Mode + `Esc` exit + synced `KEYBOARD_SHORTCUTS`, added `AppliqueMotifDesignerDialog` shortcuts, improved `PreflightCheckDialog` + `jump_to_layer_requested` forwarding (`YardageDialog`, `ExportCutterSheetsDialog`, `export_actions.py`), made `rename_layer()` undoable with descriptive history labels.
  - **Tests & Docs:** Added `tests/ui/test_r2_workflow_and_ergonomics.py` (7 tests) and `tests/operations/test_r3_performance_and_responsiveness.py` (6 tests); updated `docs/WISHLIST.md` and `docs/ROADMAP.md`.

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/`: `assets.py`, `layers.py`, `document.py`.
- `src/gracie_blue/geometry/`: `applique_motif.py`, `borders.py`, `border_pieced.py`, `grid/`, `smart_transform.py`, `fpp/`.
- `src/gracie_blue/operations/`: `cut_pieces.py`, `cut_nesting.py`, `preflight.py`, `archetypes.py`, `yardage.py`, `strip_cutting.py`, `pattern_engine.py`, `palettes.py`, `layer_relationships.py`, `photo_quilt/`, `history.py`, `recolor.py`, `colorways.py`.
- `src/gracie_blue/ui/`:
  - `designer_common/chrome.py` (shared shell, `fit_dialog_to_screen`, `apply_visibility_map`, `configure_compact_combo`, `configure_wrapping_label`)
  - `cutter_export_dialog.py`, `preflight_dialog.py`, `start_screen.py`, `motif_designer/`, `block_designer/`, `fpp_designer/`, `fabric_manager/`, `photo_quilt/`, `swatch_importer/`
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
- **R4 — Accuracy, Persistence & Export QA Hardening:** *(Next)*
- **R5 — Documentation, Examples & In-App Help Sync**
- **R6 — Code Health, Final Bug Bash & `v1.0.0` Release Candidate**
- **Tier 4 (Post-1.0 / Exploratory):** Plugin / module system; Pantograph designer + I/O; remaining `docs/WISHLIST.md`.

## 5. Immediate Next Step
Verify `v0.1.0-beta.17` CI and 3-OS release builds on GitHub Actions, then begin **R4 — Accuracy, Persistence & Export QA Hardening**.
