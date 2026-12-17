# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow, NumPy and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). Milestones 1–23, 26, 28–30, and 34–36 are done.
- **Latest GitHub release:** **`v0.1.0-beta.12`** (`4f47cbc` on `origin/main`); **`HEAD` on `main`:** **`880bb36`** (2 local commits ahead of `origin/main`: `317043f` GPL-3.0 license chore, `880bb36` Milestones 34–35; **uncommitted M36 + M30 + `/wishlist` changes ready in working tree: 353 tests passing, 0 ruff errors**).
- **Uncommitted on `main` (Milestones 36 & 30 + `docs/WISHLIST.md`):**
  - **M30 — Layer Relationships, Overlap Warnings & Grouping (`models/layers.py`, `document.py`, `storage/project_io.py`, `geometry/borders.py`, `operations/layer_relationships.py`, `ui/layers_panel*.py`, `ui/main_window/layer_groups.py`, `ui/dialogs/add_layer.py`, `ui/properties_panel/border_section.py`):** Added `BorderSpec.target_layer_id` + `sync_grid_bound_borders` (stacked outward wrapping around target `GridLayer`s with live resize/move tracking and clean delete detach), `LayerGroup` / `Layer.group_id` undoable folder grouping (z-order, X/Y translate without double-shift, visibility/lock, rename, duplicate with intra-group target remapping, ungroup), and hollow-strip `detect_layer_overlaps` non-blocking banner + quick-action menu (`tests/ui/test_milestone30_layer_relationships_and_grouping.py`).
  - **M36 — Photo-to-Quilt & Photo-to-FPP Studio v2 (`pyproject.toml`, `storage/ruler_detect.py`, `operations/photo_quilt/`, `ui/photo_quilt/`):** Added `numpy==2.5.5`, OKLab + vectorized prefix-sum BSP, `FocusRegion` weighting, QST/Brick/Hex mosaics, fabric lock/swap/exclude curation, modular Studio v2 UI (`QThread` worker), and `tests/ui/test_milestone36_photo_studio_v2.py`.
- **Landed on `main` since `v0.1.0-beta.12` (committed in `880bb36`):**
  - **M34:** Gracie Indigo palettes (`#2B5B9E`/`#4F83CC`), neutral surrounds, slim `QScrollBar`, button/label roles, 3-layer quilt shadow, `Tab` Design Wall Mode (`DesignWallOverlayBar`), and Dark Studio dialog theme parity.
  - **M35:** Full-width `SwatchTilePreviewWidget` with pan/seams/scale bar & `SwatchLightboxDialog`, `preview_splitter` persistence, Color Map drag-box multi-select & Value bar, and Compare Board drag-to-reorder.
- **Landed in `v0.1.0-beta.12`:** Sidebar/preview thumbnail zoom, Layers/Properties panel polish (Solo/Show All/Unlock All, locked banner, compact canvas size), Common History features (`HistorySnapshot`, timestamps, trim/filter), and GPL-3.0-or-later license + README/docs refresh.

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/`: `layers.py` (`BackgroundLayer`, `BorderSpec.target_layer_id`, `LayerGroup`, `FPPLayer`), `document.py` (`layer_groups`).
- `src/gracie_blue/geometry/`: `borders.py` (`sync_document_layout`, `sync_grid_bound_borders`), `grid/`, `smart_transform.py`, `fpp/`.
- `src/gracie_blue/operations/`: `layer_relationships.py` (grouping + `detect_layer_overlaps`), `photo_quilt/` (`color_ops.py`, `common.py`, `fpp_bsp.py`, `mosaic.py`), `history.py`, `recolor.py`, `yardage.py`, `colorways.py`.
- `src/gracie_blue/ui/`:
  - `photo_quilt/` (`dialog.py`, `controls_panel.py`, `crop_canvas.py`, `preview_canvas.py`, `palette_strip.py`, `worker.py`) + `photo_quilt_dialog.py` shim
  - `designer_common/` (`chrome.py`), `block_designer/`, `fpp_designer/`, `fabric_manager/` (`dialog.py`, `dialog_actions.py`, `inspector.py`, `color_map.py`, `compare_board.py`, `cleanup_view.py`, `modes.py`)
  - `palette/`, `swatch_importer/`, `properties_panel/`, `layers_panel.py` + `layers_panel_tree.py` + `layers_panel_menus.py`, `history_panel.py`
  - `main_window/` (`layers.py`, `layer_groups.py`, `window.py`, ...), `canvas/`, `rulers.py` (`DesignWallOverlayBar`), `theme.py` (`resolve_parent_palette`, Gracie Indigo), `icons.py`.
- `src/gracie_blue/storage/`: `project_io.py`, `ruler_detect.py`, `swatches.py`, `library/` (SQLite), `export/` (`_render.py`, `image.py`, `*_pdf.py`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + NumPy + SQLite, managed with `uv` (`uv.lock`, `pyproject.toml`). Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules & Skills:** `.agents/rules/token-hygiene.md`, `.agents/rules/session-handoff.md`, `.agents/rules/brainstorming-dependencies.md`, `.agents/rules/backward-compatibility.md`, `.agents/skills/wishlist/`.
- **Release flow:** commit to `main`, create annotated tag `v0.1.0-beta.N`, push `main` and tag (`ci.yml` + `release.yml`). Ask before deleting releases.
- **Sandbox:** `git commit`, `git tag`, `git push`, `uv add/lock`, and `gh` need `BypassSandbox: true`; use `uv run --no-sync` inside the sandbox.
- **Pre-1.0 persistence:** backward compatibility with old `.gracie` files is nice when trivial (optional defaults), but never required at the expense of features or UX; keep canvas, `storage/export/`, yardage, cutting checklist, and PDFs in sync.
- **Before every commit:** `uv run --no-sync ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run --no-sync pytest -q -x --no-header` green.

## 4. Known Issues / Open Work
- **Tier 2 (Phase 5B — Core Quilting Layout & Palette Power):**
  - **Milestone 32 *(Next)*:** Reusable Color Palettes & Expanded Colorways.
  - **Milestone 27:** Shared Layout Pattern, Symmetry & Scrappy Engine + multi-row pieced borders.
  - **Milestone 31:** Strip Quilt Grids & Measurements.
- **Tier 3 (Phase 6 — Workshops, Unified Pipeline & Manufacturing Exports):** **Milestone 25** (Appliqué Motif Designer), **Milestone 33** (Unified `operations/cut_pieces.py`, Pre-Flight check, Start Screen templates), **Milestone 24** (Laser/Cutter SVG/DXF cut sheets; candidate optional dep `shapely` for M25/M24 pending approval).
- **Tier 4 (Post-1.0):** Plugin / module system; Pantograph designer + I/O (low priority).

## 5. Immediate Next Step
Review/commit Milestone 36 and Milestone 30 when ready, then begin **Tier 2 — Milestone 32 (Reusable Color Palettes & Expanded Colorways)**.
