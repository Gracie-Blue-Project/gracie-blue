# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy, Shapely, and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). **Feature freeze until `v1.0.0`** — active work is the **Road to 1.0 Refinement Track (R1–R6)** in `docs/ROADMAP.md`.
- **Latest GitHub release:** **`v0.1.0-beta.15`** on `main` (commit `60a3207`; all 3 OS release builds — macOS Apple Silicon DMG, Linux x86_64 AppImage/tar.gz, Windows x64 ZIP — succeeded).
- **Verified baseline (uncommitted R1 changes in working tree):** **392 passed, 0 ruff errors**.
- **Completed R1 — Cross-Platform Layout, DPI & CI Reliability Pass:**
  - **Shared Layout Helpers (`ui/designer_common/chrome.py`):** Added `fit_dialog_to_screen()`, `configure_compact_combo()`, `configure_wrapping_label()`, and `apply_visibility_map()` (hides outgoing widgets before showing incoming ones to stop toolbar width jumps), plus wrapping footer hint labels.
  - **Windows CI Fix & FPP Inspector (`ui/fpp_designer/`):** Split crowded rows in `FPPInspectorMixin` and `FPPSectionsPanelWidget`, compacted combos/buttons, and eliminated `FPPDesignerDialog` tool-switching window stretch (`Windows` 15px style inspector `minW` cleanly fits viewport).
  - **Studio Dialog & Dock Fit (`1280×720` + `16px` DPI):** Tightened layouts in `PhotoToQuiltDialog`, `FabricManagerDialog`/`FabricCleanupWidget`, `BlockDesignerDialog`, `AppliqueMotifDesignerDialog`, `YardageDialog`, `StartScreenDialog`, and `PropertiesPanelWidget` (`Inspector`/`Quilt` docks + spanning rows in `grid_section.py`).
  - **Regression Suite:** Added `tests/ui/test_r1_cross_platform_layout_and_dpi.py` and updated `tests/ui/test_milestone35_fabric_studio_refinement.py` for screen-fitted `FabricManagerDialog` height.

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
- **R1 — Cross-Platform Layout, DPI & CI Reliability Pass:** *(Done — uncommitted)*
- **R2 — End-to-End Quilter Workflow & Ergonomics Audit:** *(Next)*
- **R3 — Performance & Responsiveness Pass (Large Quilts & Libraries)**
- **R4 — Accuracy, Persistence & Export QA Hardening**
- **R5 — Documentation, Examples & In-App Help Sync**
- **R6 — Code Health, Final Bug Bash & `v1.0.0` Release Candidate**
- **Tier 4 (Post-1.0 / Exploratory):** Plugin / module system; Pantograph designer + I/O; remaining `docs/WISHLIST.md`.

## 5. Immediate Next Step
Commit/push R1 (once requested by user) to confirm Windows CI green, then begin **R2 — End-to-End Quilter Workflow & Ergonomics Audit**.
