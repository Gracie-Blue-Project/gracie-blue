# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy, Shapely, and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). **Feature freeze until `v1.0.0`** — active work is the **Road to 1.0 Refinement Track (R1–R6)** in `docs/ROADMAP.md`.
- **Latest GitHub release:** **`v0.1.0-beta.17`** on `main` (R2 + R3). **Verified uncommitted work on `main`:** **R4 — Accuracy, Persistence & Export QA Hardening** (**435 tests passing, 0 ruff errors**).
- **Included in uncommitted R4:**
  - **Persistence & Pack I/O (`storage/project_io.py`, `block_io.py`, `fpp_io.py`, `motif_io.py`, `session.py`, `ui/main_window/file_ops.py`):** Preserved all 8 `Fabric` fields (incl. `fabric_type="sketch"`), `ReferenceLayer.group_id`, colorway `modular_blocks` int keys, `Block.is_builtin`, `Block.fpp_pattern` + `Patch.fpp_*` in `.gracieblock`, `FPPPiece.fussy_cut` in `.graciefpp`, companion fields, and portable ZIP colorway swatches + `ReferenceLayer` images with path-traversal/size checks; atomic pack writes, `allow_nan=False`, `ValueError` normalization, and crash-safe autosave recovery.
  - **SQLite Library & Swatches (`storage/library/`, `storage/swatches.py`):** Atomic transactional migrations (`_run_migration_tx`), future `user_version` rejection, blank-name v2 backfill, `starter_fpp_seeded` flag, `merge_fabrics()` preserving `color_palette_entries` & rewriting `revert_payload_json`, Unicode FTS5 + wildcard-escaped `LIKE` fallback with tags, `KeyError` on missing palette/motif updates, corrupt JSON row guards, `Image.init()` WebP dedupe, atomic tile/thumb writes with 0-byte recovery, RGBA/16-bit `_normalize_to_rgb`, and fault-tolerant `import_fabric_folder()`.
  - **Quilting Math & Nesting (`operations/cut_nesting.py`, `cut_pieces.py`, `yardage.py`, `strip_cutting.py`, `stash_planner/backing_precuts.py`, `geometry/border_pieced.py`, `borders.py`, `grid/strip.py`):** Zero-drop cutter nesting with calibration-square-safe anchors & wholecloth `BackgroundLayer` skip; exact cached outward-offset cut bboxes (HST/QST/60°/mitered); ceil 1/8" rounding & zero-SA sliver guard; 45° diagonal binding joins & 1/2" backing panel seams (`1.0"` loss/join); optimal wholecloth orientation & `>WOF` panels; `build_wof_cutting_diagram()` & `strip_cutting.py` parity; stash backing false-positive rejection; fractional-offset pieced border & multi-row continuous corner fixes; clipped on-point setting triangles.
  - **Physical-Inch Exports (`storage/export/*`, `geometry/fpp/templates.py`, `geometry/grid/templates.py`):** PNG 300 DPI `setDotsPerMeterX/Y`, post-content 1"×1" scale box + `overlap_in` marks, `QApplication`-safe `_ensure_gui_app()`, SVG `background` `stroke="none"` & `quilting_overlay` parity, Shapely needle-turn appliqué offsets (all starter motifs valid) + hole-safe labels, duplicate-vertex & non-convex FPP outlines, rotated Assembly Key, 2-row pieced FPP border sizing, DWR per-part counts, rectangular scalloped H+V repeat sheets, `outer_sil` clipping & legend overflow indicators, R12 DXF `LTYPE`/Z/centered ASCII labels (keeping `$INSUNITS=1`) & collision-safe filenames.
  - **Tests:** Added `tests/storage/test_r4_persistence_roundtrip.py`, `tests/storage/test_r4_sqlite_and_swatches.py`, `tests/operations/test_r4_quilting_math_accuracy.py`, `tests/storage/test_r4_export_physical_scale.py` (+29 tests). Updated `tests/ui/test_milestone17_fpp_studio.py` to clear `starter_fpp_seeded` on simulated v3 rewind.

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
- **R4 — Accuracy, Persistence & Export QA Hardening:** *(Done — uncommitted)*
- **R5 — Documentation, Examples & In-App Help Sync** *(Next)*
- **R6 — Code Health, Final Bug Bash & `v1.0.0` Release Candidate**
- **Tier 4 (Post-1.0 / Exploratory):** Plugin / module system; Pantograph designer + I/O; remaining `docs/WISHLIST.md`.

## 5. Immediate Next Step
Review and commit/release R4 (`v0.1.0-beta.18`) when ready, then begin **R5 — Documentation, Examples & In-App Help Sync**.
