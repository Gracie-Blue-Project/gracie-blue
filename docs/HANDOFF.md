# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). Milestones 1–23, 26, 28–30, 32, and 34–36 are done.
- **Latest GitHub release:** **`v0.1.0-beta.12`** (`4f47cbc` on `origin/main`); **`HEAD` on `main`:** **`880bb36`** (2 local commits ahead of `origin/main`: `317043f` GPL-3.0 license chore, `880bb36` Milestones 34–35; **uncommitted M36 + M30 + M32 + `/wishlist` changes ready in working tree: 357 tests passing, 0 ruff errors**).
- **Uncommitted on `main` (Milestones 36, 30 & 32 + `docs/WISHLIST.md` + `.agents/rules/backward-compatibility.md`):**
  - **M32 — Reusable Color Palettes & Expanded Colorways (`models/assets.py`, `storage/library/palettes.py`, `schema.py` v5, `operations/palettes.py`, `storage/export/image.py`, `ui/palette_builder_dialog.py`, `ui/palette/palettes_tab.py`, `ui/colorways_studio.py`, `ui/main_window/palettes.py`):** Added `ColorPalette` SQLite v5 CRUD + 5 starter palettes, 5 palette builders, undoable 1-click **Apply to Quilt / Selection** (`value_matched`/`slot_order`/`frequency`), `PaletteBuilderDialog`, sidebar `"Palettes"` tab, upgraded `ColorwaysDialog` with **Side-by-Side Compare** (`render_colorway_thumbnail`, Grayscale check), and Save-as-Palette hooks across Compare Board, Hero Palette, and Photo Studio v2 (`tests/ui/test_milestone32_palettes_and_colorways.py`).
  - **M30 — Layer Relationships, Overlap Warnings & Grouping (`models/layers.py`, `geometry/borders.py`, `operations/layer_relationships.py`, `ui/layers_panel*.py`, `ui/main_window/layer_groups.py`):** Added `BorderSpec.target_layer_id` + `sync_grid_bound_borders`, undoable `LayerGroup` folders, and hollow-strip `detect_layer_overlaps` banner + quick-action menu (`tests/ui/test_milestone30_layer_relationships_and_grouping.py`).
  - **M36 — Photo-to-Quilt & Photo-to-FPP Studio v2 (`pyproject.toml`, `storage/ruler_detect.py`, `operations/photo_quilt/`, `ui/photo_quilt/`):** Added `numpy==2.5.5`, OKLab + vectorized prefix-sum BSP, `FocusRegion` weighting, QST/Brick/Hex mosaics, curation, and modular Studio v2 UI (`tests/ui/test_milestone36_photo_studio_v2.py`).
- **Landed on `main` since `v0.1.0-beta.12` (committed in `880bb36`):**
  - **M34:** Gracie Indigo palettes (`#2B5B9E`/`#4F83CC`), neutral surrounds, slim `QScrollBar`, button/label roles, 3-layer quilt shadow, `Tab` Design Wall Mode (`DesignWallOverlayBar`), and Dark Studio dialog theme parity.
  - **M35:** Full-width `SwatchTilePreviewWidget` with pan/seams/scale bar & `SwatchLightboxDialog`, `preview_splitter` persistence, Color Map drag-box multi-select & Value bar, and Compare Board drag-to-reorder.
- **Landed in `v0.1.0-beta.12`:** Sidebar/preview thumbnail zoom, Layers/Properties panel polish (Solo/Show All/Unlock All, locked banner, compact canvas size), Common History features (`HistorySnapshot`, timestamps, trim/filter), and GPL-3.0-or-later license + README/docs refresh.

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/`: `assets.py` (`ColorPalette`, `ColorPaletteEntry`), `layers.py` (`BackgroundLayer`, `BorderSpec.target_layer_id`, `LayerGroup`, `FPPLayer`), `document.py` (`layer_groups`, `ColorwayVariation`).
- `src/gracie_blue/geometry/`: `borders.py` (`sync_document_layout`, `sync_grid_bound_borders`), `grid/`, `smart_transform.py`, `fpp/`.
- `src/gracie_blue/operations/`: `palettes.py` (builders, `apply_palette_to_document`, `create_colorway_from_palette`), `layer_relationships.py` (grouping + `detect_layer_overlaps`), `photo_quilt/`, `history.py`, `recolor.py`, `yardage.py`, `colorways.py`.
- `src/gracie_blue/ui/`:
  - `colorways_studio.py` (`ColorwaysDialog`, `ColorwayComparisonWidget`), `palette_builder_dialog.py`, `palette/` (`widget.py`, `palettes_tab.py`, `filters.py`, `actions.py`, `fabric_model.py`)
  - `photo_quilt/` + `photo_quilt_dialog.py` shim; `designer_common/`, `block_designer/`, `fpp_designer/`, `fabric_manager/`
  - `swatch_importer/`, `properties_panel/`, `layers_panel.py` + `layers_panel_tree.py` + `layers_panel_menus.py`, `history_panel.py`
  - `main_window/` (`layers.py`, `layer_groups.py`, `palettes.py`, `window.py`, ...), `canvas/`, `rulers.py` (`DesignWallOverlayBar`), `theme.py` (Gracie Indigo), `icons.py`.
- `src/gracie_blue/storage/`: `project_io.py`, `ruler_detect.py`, `swatches.py`, `library/` (SQLite v5 w/ `palettes.py`), `export/` (`_render.py`, `image.py` w/ thumbnails, `*_pdf.py`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + NumPy + SQLite, managed with `uv` (`uv.lock`, `pyproject.toml`). Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules & Skills:** `.agents/rules/token-hygiene.md`, `.agents/rules/session-handoff.md`, `.agents/rules/brainstorming-dependencies.md`, `.agents/rules/backward-compatibility.md`, `.agents/skills/wishlist/`.
- **Release flow:** commit to `main`, create annotated tag `v0.1.0-beta.N`, push `main` and tag (`ci.yml` + `release.yml`). Ask before deleting releases.
- **Sandbox:** `git commit`, `git tag`, `git push`, `uv add/lock`, and `gh` need `BypassSandbox: true`; use `uv run --no-sync` inside the sandbox.
- **Pre-1.0 persistence:** backward compatibility with old `.gracie` files is nice when trivial (optional defaults), but never required at the expense of features or UX; keep canvas, `storage/export/`, yardage, cutting checklist, and PDFs in sync.
- **Before every commit:** `uv run --no-sync ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run --no-sync pytest -q -x --no-header` green.

## 4. Known Issues / Open Work
- **Tier 2 (Phase 5B — Core Quilting Layout & Palette Power):**
  - **Milestone 27 *(Next)*:** Shared Layout Pattern, Symmetry & Scrappy Engine + multi-row pieced borders.
  - **Milestone 31:** Strip Quilt Grids & Measurements.
- **Tier 3 (Phase 6 — Workshops, Unified Pipeline & Manufacturing Exports):** **Milestone 25** (Appliqué Motif Designer), **Milestone 33** (Unified `operations/cut_pieces.py`, Pre-Flight check, Start Screen templates), **Milestone 24** (Laser/Cutter SVG/DXF cut sheets; candidate optional dep `shapely` for M25/M24 pending approval).
- **Tier 4 (Post-1.0):** Plugin / module system; Pantograph designer + I/O (low priority).

## 5. Immediate Next Step
Review/commit Milestones 36, 30, and 32 when ready, then begin **Tier 2 — Milestone 27 (Shared Layout Pattern, Symmetry & Scrappy Engine)**.
