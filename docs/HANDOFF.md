# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy, Shapely, and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). **Feature freeze until `v1.0.0`** — active work is the **Road to 1.0 Refinement Track (R1–R6)** in `docs/ROADMAP.md`.
- **Latest GitHub release:** **`v0.1.0-beta.16`** on `main` (**393 tests passing, 0 ruff errors**, clean working tree). Older beta releases/builds pruned.
- **Included in `v0.1.0-beta.16` (R1 + Follow-up Cleanups):**
  - **Shared Layout Helpers (`ui/designer_common/chrome.py`):** Added `fit_dialog_to_screen()`, `configure_compact_combo()` (sets `Expanding` horizontal policy for unconstrained form combos & disables popup eliding), `configure_wrapping_label()`, and `apply_visibility_map()`, plus wrapping footer hint labels.
  - **Windows CI & Studio Fit (`1280×720` + `16px` DPI):** Fixed `FPPDesignerDialog` inspector overflow (`hostMinW <= 287`), tool-switching window stretch, and `1280×720`/`16px` layouts across all 12 studio dialogs and `MainWindow` docks.
  - **On-Point Archetype Centering (`operations/archetypes.py`):** Rebuilt `"on_point_medallion"` (`52.4" × 52.4"`) with exact `3 * cell * √2` body geometry, dead-center `"LeMoyne Star (CG)"` focal diamond (`"1,2"`), symmetric `"Economy Block"`/`"Sawtooth Star"` surround, and properly stacked `target_layer_id="medallion_on_point"` double borders.
  - **Removed Bundled Example Quilt & Menu Item:** Removed `examples/simple_sampler.gracie`, `scripts/generate_examples.py`, `examples_dir()`, **File → Open Example Quilt…**, and PyInstaller/CI `examples/` checks in favor of Start Screen Quilt Archetypes.
  - **Expanding Form Dropdowns & Larger Non-Eliding Dock Tabs (`ui/properties_panel/`, `ui/theme.py`, `ui/main_window/`):** Enabled `AllNonFixedFieldsGrow` on Inspector `QFormLayout`s so grid/border dropdowns expand with dock width; enlarged dock `QTabBar::tab` styling (`12px`, `6px 12px`) and set `ElideNone` + `expanding=True` across all dock tab bars.
  - **Regression Tests:** Added `tests/ui/test_r1_cross_platform_layout_and_dpi.py`, updated `tests/ui/test_milestone33_cut_pieces_preflight_archetypes.py`, `tests/ui/test_milestone35_fabric_studio_refinement.py`, and `tests/storage/test_paths_and_packaging.py`.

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
- **R2 — End-to-End Quilter Workflow & Ergonomics Audit:** *(Next)*
- **R3 — Performance & Responsiveness Pass (Large Quilts & Libraries)**
- **R4 — Accuracy, Persistence & Export QA Hardening**
- **R5 — Documentation, Examples & In-App Help Sync**
- **R6 — Code Health, Final Bug Bash & `v1.0.0` Release Candidate**
- **Tier 4 (Post-1.0 / Exploratory):** Plugin / module system; Pantograph designer + I/O; remaining `docs/WISHLIST.md`.

## 5. Immediate Next Step
Verify `v0.1.0-beta.16` CI and 3-OS release builds on GitHub Actions, then begin **R2 — End-to-End Quilter Workflow & Ergonomics Audit**.
