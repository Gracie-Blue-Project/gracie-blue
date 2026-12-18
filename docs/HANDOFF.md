# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy, Shapely, and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). **All Phases 1–6 (Milestones 1–36) are complete.**
- **Latest GitHub release:** **`v0.1.0-beta.15`** on `main` (**387 tests passing, 0 ruff errors**, clean working tree).
- **Included in `v0.1.0-beta.15` (since `v0.1.0-beta.14`):**
  - **Shapely Dependency & Packaging (`pyproject.toml`, `uv.lock`, `THIRD_PARTY_LICENSES.md`, `packaging/gracie-blue.spec`):** Added `shapely==2.2.0` (BSD-3-Clause / GEOS LGPL-2.1) with `collect_dynamic_libs("shapely")` for 3-OS PyInstaller bundles.
  - **Wishlist — Pieced WOF vs. Continuous Border & Strip Yardage (`models/layers.py`, `operations/yardage.py`, `strip_cutting.py`, `storage/project_io.py`, `ui/`):** Defaulted `strip_cut_mode` on `BorderSpec` & `GridSpec` to `"pieced_wof"` with optional `"continuous"` mode (`tests/operations/test_border_strip_yardage_modes.py`).
  - **Wishlist — Expanded Built-In & Creative Grids Blocks (`storage/starter_blocks_extra.py`, `starter_catalog.py`, `ui/palette/`):** Expanded built-in blocks from 22 to **52** (12 `(CG)` Creative Grids + 18 classic blocks + `"cg"` filter; `tests/storage/test_expanded_starter_blocks.py`).
  - **M25 — Appliqué Motif Designer Workshop & Motifs Library (`models/`, `geometry/applique_motif.py`, `storage/library/motifs.py`, `starter_motifs.py`, `motif_io.py`, `ui/motif_designer/`, `ui/palette/motifs_tab.py`, `ui/main_window/motifs.py`):** Added Bezier motif pieces, SQLite v6 + 6 starter motifs, `.graciemotif` packs, Shapely booleans, hole-aware rendering, and independent `MotifsDock` (`WINDOW_STATE_VERSION = 4`; `tests/ui/test_milestone25_applique_motif_studio.py`).
  - **M33 — Unified Cut-Piece Pipeline, Pre-Flight Check & Start Screen Archetypes (`operations/cut_pieces.py`, `operations/preflight.py`, `operations/archetypes.py`, `ui/preflight_dialog.py`, `ui/start_screen.py`):** Unified piece collector backing `estimate_yardage()`, non-blocking `run_quilt_preflight()` + `PreflightCheckDialog`, and 5 Start Screen archetypes (`tests/ui/test_milestone33_cut_pieces_preflight_archetypes.py`).
  - **M24 — Laser Cutter & Digital Cutter Nested Cut-Sheet Export (`operations/cut_nesting.py`, `storage/export/cutter_export.py`, `ui/cutter_export_dialog.py`, `ui/main_window/`):** Added `shapely`-powered 2D fabric-grouped nesting (`locked_0_180`/`rot_90`/`free` grain modes, kerf spacing, dog-ear blunting, triangle interlock, calibration guard, auto-pagination), physical-inch color-coded SVG + AutoCAD R12 DXF exporters, and live CAM preview dialog (`tests/ui/test_milestone24_cutter_cut_sheets.py`).

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/`: `assets.py` (`Block`, `ColorPalette`, `AppliqueMotif`, `MotifPiece`, `BezierAnchor`), `layers.py` (`StripCutMode`, `FreeformPolygon.holes`, `BorderSpec.target_layer_id`), `document.py`.
- `src/gracie_blue/geometry/`: `applique_motif.py`, `borders.py`, `border_pieced.py`, `grid/` (incl. `strip.py`), `smart_transform.py`, `fpp/`.
- `src/gracie_blue/operations/`: `cut_pieces.py`, `cut_nesting.py`, `preflight.py`, `archetypes.py`, `yardage.py`, `strip_cutting.py`, `pattern_engine.py`, `palettes.py`, `layer_relationships.py`, `photo_quilt/`, `history.py`, `recolor.py`, `colorways.py`.
- `src/gracie_blue/ui/`:
  - `cutter_export_dialog.py`, `preflight_dialog.py`, `start_screen.py`, `motif_designer/`, `designer_common/`, `block_designer/`, `fpp_designer/`, `fabric_manager/`, `photo_quilt/`, `swatch_importer/`
  - `palette/` (`widget.py`, `motifs_tab.py`, `palettes_tab.py`, `filters.py`, `actions.py`, `fabric_model.py`)
  - `main_window/` (`motifs.py`, `layers.py`, `layer_groups.py`, `palettes.py`, `pattern_fill.py`, `export_actions.py`, `settings_theme.py` [`WINDOW_STATE_VERSION = 4`], `window.py`)
  - `properties_panel/`, `layers_panel*.py`, `history_panel.py`, `workspace_layouts.py`, `canvas/`, `rulers.py`, `theme.py`, `icons.py`.
- `src/gracie_blue/storage/`: `project_io.py`, `starter_blocks_extra.py`, `starter_motifs.py`, `motif_io.py`, `swatches.py`, `library/` (SQLite v6), `export/` (`cutter_export.py`, `_render.py`, `image.py`, `applique_pdf.py`, `*_pdf.py`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + NumPy + Shapely + SQLite, managed with `uv`. Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules:** `.agents/rules/token-hygiene.md`, `.agents/rules/session-handoff.md`, `.agents/rules/brainstorming-dependencies.md`, `.agents/rules/backward-compatibility.md`.
- **Sandbox & Releases:** `git commit`, `git tag`, `git push`, `uv add/lock`, and `gh` need `BypassSandbox: true`; use `uv run --no-sync` inside the sandbox. Never push/tag/release unless asked.
- **Pre-1.0 persistence:** backward compatibility with old `.gracie` files is nice when trivial, never at the expense of features or UX.
- **Before every commit:** `uv run --no-sync ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run --no-sync pytest -q -x --no-header` green.

## 4. Known Issues / Open Work
- **Tiers 1–3 (Phases 1–6):** Complete!
- **Tier 4 (Post-1.0 / Exploratory):** Plugin / module system; Pantograph designer + I/O (low priority); remaining items in `docs/WISHLIST.md`.

## 5. Immediate Next Step
Verify `v0.1.0-beta.15` 3-OS release builds on GitHub Actions, then select the next focus (Tier 4 Plugin/Module System, Pantograph Designer, or Pre-1.0 Polish & Docs pass).
