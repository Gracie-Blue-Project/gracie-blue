# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). Milestones 1–23, 26–32, and 34–36 are done (**Tiers 1 & 2 complete**).
- **Latest GitHub release:** **`v0.1.0-beta.14`** on `main` (**372 tests passing, 0 ruff errors**, clean working tree).
- **Included in `v0.1.0-beta.14` (since `v0.1.0-beta.13`):**
  - **10 Independent Tabbable Docks & Saved Workspaces (`ui/workspace_layouts.py`, `ui/palette/widget.py`, `ui/properties_panel/`, `ui/main_window/`):** Split left/right rails into 10 independent `QDockWidget`s (`Blocks`, `FPP`, `Fabrics`, `Colors`, `Palettes`, `Layers`, `History`, `Inspector`, `Transform`, `Quilt`) with North dock tabs, nested/grouped dragging, built-in presets (`design`, `compact`, `wide`, `color_value`, `canvas_focus`), user-saved custom layouts (`WorkspaceLayoutStore` / `WorkspaceManagerDialog`), contextual Inspector cards (`hide_when_disabled`, 5 Border cards), and Layers panel polish (always-visible Lock checkbox, clickable Grid color dot, uniform 28px bar buttons) (`tests/ui/test_studio_workspaces_and_panels.py`).
- **Included in `v0.1.0-beta.13` (since `v0.1.0-beta.12`):**
  - **M31 — Strip Quilt Grids & Measurements (`models/layers.py`, `geometry/grid/strip.py`, `operations/strip_cutting.py`, `operations/pattern_engine.py`, `operations/yardage.py`, `ui/dialogs/new_quilt.py`, `add_layer.py`, `yardage.py`, `ui/properties_panel/grid_section.py`, `ui/main_window/pattern_fill.py`, `cells.py`):** Added `StripGrid` (`jelly_roll`, `brick`, `bargello`, `rail_fence`, `variable`; H/V; `1.5"`/`2.5"`+ presets; 5 symmetry modes), FFD WOF strip cutting (`compute_strip_cut_plan` + `YardageDialog`), M32 palette strip fill (`fill_strip_grid_from_palette`), and symmetric painting (`tests/ui/test_milestone31_strip_quilt_grids.py`).
  - **M27 — Shared Layout Pattern, Symmetry & Scrappy Engine (`models/layers.py`, `storage/project_io.py`, `geometry/border_pieced.py`, `operations/pattern_engine.py`, `ui/pattern_layout_dialog.py`, `ui/fill_dialogs.py`, `ui/properties_panel/border_section.py`, `ui/main_window/pattern_fill.py`):** Added 9 A/B/C sequences, 7 symmetry modes (`pinwheel`, `mirror_*`, `alt_180`), and 4 seeded/M32-palette scrappy cycle modes across grids, selections, and pieced borders, plus 1–6 radial pieced border rows with alternate rotation/mirror/stagger/half-unit offset (`tests/ui/test_milestone27_pattern_symmetry_and_borders.py`).
  - **M32 — Reusable Color Palettes & Expanded Colorways (`models/assets.py`, `storage/library/palettes.py`, `schema.py` v5, `operations/palettes.py`, `storage/export/image.py`, `ui/palette_builder_dialog.py`, `ui/palette/palettes_tab.py`, `ui/colorways_studio.py`, `ui/main_window/palettes.py`):** Added `ColorPalette` SQLite v5 CRUD + 5 starter palettes, 5 palette builders, undoable **Apply to Quilt / Selection**, upgraded `ColorwaysDialog` + **Side-by-Side Compare**, and Save-as-Palette studio hooks (`tests/ui/test_milestone32_palettes_and_colorways.py`).
  - **M30 — Layer Relationships, Overlap Warnings & Grouping (`models/layers.py`, `geometry/borders.py`, `operations/layer_relationships.py`, `ui/layers_panel*.py`, `ui/main_window/layer_groups.py`):** Added `BorderSpec.target_layer_id` + `sync_grid_bound_borders`, undoable `LayerGroup` folders, and hollow-strip `detect_layer_overlaps` banner + quick-action menu (`tests/ui/test_milestone30_layer_relationships_and_grouping.py`).
  - **M36 — Photo-to-Quilt & Photo-to-FPP Studio v2 (`pyproject.toml`, `storage/ruler_detect.py`, `operations/photo_quilt/`, `ui/photo_quilt/`):** Added `numpy==2.5.5`, OKLab + vectorized prefix-sum BSP, `FocusRegion` weighting, QST/Brick/Hex mosaics, curation, and modular Studio v2 UI (`tests/ui/test_milestone36_photo_studio_v2.py`).
  - **M34–M35:** Gracie Indigo palettes (`#2B5B9E`/`#4F83CC`), slim scrollbars, button/label roles, Design Wall Mode (`Tab`), Dark Studio parity, full-width `SwatchTilePreviewWidget` + `SwatchLightboxDialog`, `preview_splitter`, Color Map lasso/Value bar, and Compare Board reorder.

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/`: `assets.py` (`ColorPalette`, `ColorPaletteEntry`), `layers.py` (`BackgroundLayer`, `BorderSpec.target_layer_id`, `LayerGroup`, `FPPLayer`), `document.py` (`layer_groups`, `ColorwayVariation`).
- `src/gracie_blue/geometry/`: `borders.py`, `border_pieced.py` (multi-row & stagger), `grid/` (incl. `strip.py`), `smart_transform.py`, `fpp/`.
- `src/gracie_blue/operations/`: `pattern_engine.py` (sequence/symmetry/scrappy/strip fill), `strip_cutting.py`, `palettes.py`, `layer_relationships.py`, `photo_quilt/`, `history.py`, `recolor.py`, `yardage.py`, `colorways.py`.
- `src/gracie_blue/ui/`:
  - `pattern_layout_dialog.py`, `fill_dialogs.py`, `colorways_studio.py`, `palette_builder_dialog.py`, `palette/` (`widget.py`, `palettes_tab.py`, `filters.py`, `actions.py`, `fabric_model.py`)
  - `photo_quilt/` + `photo_quilt_dialog.py` shim; `designer_common/`, `block_designer/`, `fpp_designer/`, `fabric_manager/`
  - `swatch_importer/`, `properties_panel/`, `layers_panel.py` + `layers_panel_tree.py` + `layers_panel_menus.py`, `history_panel.py`, `workspace_layouts.py`
  - `main_window/` (`layers.py`, `layer_groups.py`, `palettes.py`, `pattern_fill.py`, `settings_theme.py`, `window.py`, ...), `canvas/`, `rulers.py`, `theme.py`, `icons.py`.
- `src/gracie_blue/storage/`: `project_io.py`, `ruler_detect.py`, `swatches.py`, `library/` (SQLite v5 w/ `palettes.py`), `export/` (`_render.py`, `image.py` w/ thumbnails, `*_pdf.py`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + NumPy + SQLite, managed with `uv` (`uv.lock`, `pyproject.toml`). Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules & Skills:** `.agents/rules/token-hygiene.md`, `.agents/rules/session-handoff.md`, `.agents/rules/brainstorming-dependencies.md`, `.agents/rules/backward-compatibility.md`, `.agents/skills/wishlist/`.
- **Release flow:** commit to `main`, create annotated tag `v0.1.0-beta.N`, push `main` and tag (`ci.yml` + `release.yml`). Ask before deleting releases.
- **Sandbox:** `git commit`, `git tag`, `git push`, `uv add/lock`, and `gh` need `BypassSandbox: true`; use `uv run --no-sync` inside the sandbox.
- **Pre-1.0 persistence:** backward compatibility with old `.gracie` files is nice when trivial (optional defaults), but never required at the expense of features or UX; keep canvas, `storage/export/`, yardage, cutting checklist, and PDFs in sync.
- **Before every commit:** `uv run --no-sync ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run --no-sync pytest -q -x --no-header` green.

## 4. Known Issues / Open Work
- **Tier 2 *(Done)*:** M30, M32, M27, and M31 are complete.
- **Tier 3 (Phase 6 — Workshops, Unified Pipeline & Manufacturing Exports):** **Milestone 25 *(Next)*** (Appliqué Motif Designer Workshop & Reusable Motifs Library), **Milestone 33** (Unified `operations/cut_pieces.py`, Pre-Flight check, Start Screen templates), **Milestone 24** (Laser/Cutter SVG/DXF cut sheets; candidate optional dep `shapely` for M25/M24 pending approval).
- **Tier 4 (Post-1.0):** Plugin / module system; Pantograph designer + I/O (low priority).

## 5. Immediate Next Step
Verify `v0.1.0-beta.14` 3-OS release builds on GitHub Actions, then begin **Tier 3 — Milestone 25 (Dedicated Appliqué Motif Designer Workshop & Reusable Motifs Library)**.
