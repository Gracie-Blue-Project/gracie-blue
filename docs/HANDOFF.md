# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy, Shapely, and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). Milestones 1–23, 25–32, and 34–36 are complete.
- **Latest GitHub release:** **`v0.1.0-beta.14`** on `main` (372 tests passing at release).
- **Verified Uncommitted Work on `main` (**380 tests passing, 0 ruff errors**):**
  - **Shapely Dependency (`pyproject.toml`, `uv.lock`, `THIRD_PARTY_LICENSES.md`):** Added `shapely==2.2.0` (BSD-3-Clause / GEOS LGPL-2.1) with explicit user approval for M25 & M24 polygon booleans and offsetting.
  - **Wishlist — Pieced WOF vs. Continuous Border & Strip Yardage (`models/layers.py`, `geometry/borders.py`, `operations/yardage.py`, `operations/strip_cutting.py`, `storage/project_io.py`, `ui/`):** Defaulted `BorderSpec.strip_cut_mode` and `GridSpec.strip_cut_mode` to `"pieced_wof"` (pooling same-width strips across WOF cuts with `2*sa` join allowance), added `"continuous"` lengthwise bolt cutting option per Border/Strip layer, and updated cutting diagrams (`tests/operations/test_border_strip_yardage_modes.py`).
  - **Wishlist — Expanded Built-In & Creative Grids Blocks Library (`storage/starter_blocks_extra.py`, `starter_catalog.py`, `ui/palette/`):** Expanded built-in blocks from 22 to **52** (adding 12 Creative Grids `(CG)` correlated blocks + 18 classic traditional/modern blocks, all non-overlapping exact boundary partitions) plus a `"Creative Grids (CG)"` palette filter (`tests/storage/test_expanded_starter_blocks.py`).
  - **Milestone 25 — Appliqué Motif Designer Workshop & Library (`models/`, `geometry/applique_motif.py`, `storage/`, `ui/motif_designer/`, `ui/palette/motifs_tab.py`, `ui/main_window/motifs.py`):** Added `BezierAnchor`/`MotifPiece`/`AppliqueMotif` models, SQLite v6 (`applique_motifs` + 6 starter motifs in `starter_motifs.py`), `.graciemotif` pack I/O (`motif_io.py`), Shapely booleans (Weld, Punch Hole, `4×`/`8×` radial symmetry, Layered Underlap Bulk Trim), hole-aware `FreeformPolygon` rendering across Canvas/PNG/SVG/Appliqué PDF (`OddEvenFill` / `fill-rule="evenodd"`), independent `MotifsDock` (`WINDOW_STATE_VERSION = 4`), and one-click canvas stamping (`tests/ui/test_milestone25_applique_motif_studio.py`).

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/`: `assets.py` (`Block`, `ColorPalette`, `AppliqueMotif`, `MotifPiece`, `BezierAnchor`), `layers.py` (`StripCutMode`, `FreeformPolygon.holes` / `motif_group_id`, `BorderSpec.target_layer_id`), `document.py`.
- `src/gracie_blue/geometry/`: `applique_motif.py`, `borders.py`, `border_pieced.py`, `grid/` (incl. `strip.py`), `smart_transform.py`, `fpp/`.
- `src/gracie_blue/operations/`: `yardage.py`, `strip_cutting.py`, `pattern_engine.py`, `palettes.py`, `layer_relationships.py`, `photo_quilt/`, `history.py`, `recolor.py`, `colorways.py`.
- `src/gracie_blue/ui/`:
  - `motif_designer/` (`canvas.py`, `inspector.py`, `dialog.py`), `designer_common/`, `block_designer/`, `fpp_designer/`, `fabric_manager/`, `photo_quilt/`, `swatch_importer/`
  - `palette/` (`widget.py`, `motifs_tab.py`, `palettes_tab.py`, `filters.py`, `actions.py`, `fabric_model.py`)
  - `main_window/` (`motifs.py`, `layers.py`, `layer_groups.py`, `palettes.py`, `pattern_fill.py`, `settings_theme.py` [`WINDOW_STATE_VERSION = 4`], `window.py`, ...)
  - `properties_panel/`, `layers_panel*.py`, `history_panel.py`, `workspace_layouts.py`, `canvas/`, `rulers.py`, `theme.py`, `icons.py` (`render_motif_icon`).
- `src/gracie_blue/storage/`: `project_io.py`, `starter_blocks_extra.py`, `starter_motifs.py`, `motif_io.py`, `swatches.py`, `library/` (SQLite v6 w/ `palettes.py` & `motifs.py`), `export/` (`_render.py`, `image.py`, `applique_pdf.py`, `*_pdf.py`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + NumPy + Shapely + SQLite, managed with `uv`. Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules:** `.agents/rules/token-hygiene.md`, `.agents/rules/session-handoff.md`, `.agents/rules/brainstorming-dependencies.md`, `.agents/rules/backward-compatibility.md`.
- **Sandbox & Releases:** `git commit`, `git tag`, `git push`, `uv add/lock`, and `gh` need `BypassSandbox: true`; use `uv run --no-sync` inside the sandbox. Never push/tag/release unless asked.
- **Pre-1.0 persistence:** backward compatibility with old `.gracie` files is nice when trivial, never at the expense of features or UX.
- **Before every commit:** `uv run --no-sync ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run --no-sync pytest -q -x --no-header` green.

## 4. Known Issues / Open Work
- **Tier 3 (Phase 6 — Workshops, Unified Pipeline & Manufacturing Exports):**
  - **Milestone 33 *(Next)*:** Unified `operations/cut_pieces.py`, Quilt Pre-Flight readiness check, Start Screen archetypes.
  - **Milestone 24 *(Planned)*:** Laser/Digital Cutter SVG/DXF nested cut sheets (powered by installed `shapely`).
- **Tier 4 (Post-1.0):** Plugin / module system; Pantograph designer + I/O (low priority).

## 5. Immediate Next Step
Review and commit the verified uncommitted work (`M25`, Pieced/Continuous Yardage, 52 Built-in/CG Blocks) if desired, or proceed to **Milestone 33 (Unified Cut-Piece Pipeline, Quilt Pre-Flight Check & Start Screen Templates)**.
