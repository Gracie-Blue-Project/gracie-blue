# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow and SQLite. The repo is https://github.com/Gracie-Blue-Project/gracie-blue. Milestones 1–23 are done.
- `main` is at `cee4648`, tagged and released as **`v0.1.0-beta.6`**.
- That commit passes **254 tests** and has **0 ruff errors**.
- The CI and Build & Release workflows for `v0.1.0-beta.6` both passed.
- All older GitHub releases, tags (`beta.1`–`beta.5`) and Actions build artifacts were deleted. Only `beta.6` is available on GitHub.

## 2. Architecture & Key Files
- `src/gracie_blue/models/layers.py`: layer and data models. `BorderSpec` (around line 220) holds `corner_style`, `fill_mode` (`solid`/`pieced`), `pieced_block_key`, `pieced_unit_length_in`, `pieced_slot_fabrics`, `cornerstone_block_key`, `fit_to_canvas`, `edge_shape`, `edge_repeat_in` and `edge_depth_in`.
- `src/gracie_blue/geometry/borders.py`: border geometry.
  - `_solid_edge_polygons()`: with butt corners, top/bottom strips always run the full outer width.
  - `_cornerstone_polygons()`
  - `_pieced_edge_pieces()`: rounds the unit count separately for each edge. The block turn is fixed per edge (`top 0 / right 90 / bottom 180 / left 270`).
  - `build_border_pieces()`
  - Shaped-edge outlines (scalloped, rounded, wavy, sawtooth).
- `src/gracie_blue/geometry/grid.py`: grid types, including Clamshell, AppleCore and Tumbler.
- `src/gracie_blue/ui/canvas.py`, `ui/main_window.py`, `ui/properties_panel.py`, `ui/dialogs.py`, `ui/layers_panel.py`: the UI. Border controls are in `properties_panel.py` (around lines 500–620 and 840–1030) and `main_window.set_border_pieced_block()`.
- `src/gracie_blue/ui/fpp_designer.py`: the FPP Designer workshop. Section labels are hard-coded to `A`–`F` in several places: the section color map (around line 89), the section buttons (around line 1265), and the loops around lines 1449 and 1770. The snap toggle is around line 1247, and `snap_point(grid_divisions=...)` is used around line 808.
- `src/gracie_blue/ui/palette.py`: the Library palette. The FPP tab has a delete button and a context menu (around lines 571 and 623) but no duplicate or save-as action.
- `src/gracie_blue/storage/project_io.py` (`.gracie` JSON save/load) and `storage/export.py` (PNG/SVG/PDF and templates).
- `docs/DESIGN.md`: the roadmap. Phase 5 now covers Milestones 23–27.
- `docs/WISHLIST.md`: the living wishlist and record of ideas moved onto the roadmap. Open items are at the top. Completed, answered and promoted items, plus the roadmap history, are in a **Completed & Promoted Archive** at the bottom.
- `tests/`: the pytest suite, including `tests/test_wishlist_polish.py`.

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + SQLite, managed with `uv` (`uv.lock`, `pyproject.toml`). Lint with `ruff`, test with `pytest`.
- **Release flow:** commit to `main`, create an annotated tag `v0.1.0-beta.N`, then push `main` and the tag. Pushing the tag triggers the `ci.yml` and `release.yml` workflows, which build for Windows, macOS and Linux and publish a GitHub pre-release. Older releases were deleted at the user's request; ask before deleting future ones.
- **Sandbox:** these need `BypassSandbox: true`:
  - `git tag`, `git commit` and other `.git` writes (the sandbox has a read-only filesystem there)
  - `git push` (needs network)
  - all `gh` commands (auth is in `~/.config/gh`)

  Try sandboxed first, and keep the same `toolSummary` when retrying.
- **Model and format changes:** new fields go on the model dataclasses with validation in `__post_init__`. They must save and load through `project_io.py` without breaking older `.gracie` files. Border changes must work in the canvas, in PNG/SVG/PDF export, and in the yardage, cutting checklist and Pattern PDF output.
- **Before every commit:** `ruff check` must be clean and the full `pytest` suite must pass.

## 4. Known Issues / Blockers
- **Uncommitted changes:** `docs/DESIGN.md` and `docs/WISHLIST.md` add Milestones 26–27 to the roadmap. `docs/WISHLIST.md` was also cleaned up and has new open items (listed below). This `docs/HANDOFF.md` is new.
- **Pieced borders stretch units:** `_pieced_edge_pieces()` uses `round(span / unit_len)` separately for each edge. Units come out different lengths on top/bottom than on the sides, so square units are no longer square. Milestone 26 is planned to fix this.
- **Butt-corner strip direction is fixed:** top/bottom strips always run the full width. Milestone 26 plans a Strip Orientation option.
- **Pieced border rotation:** there's no per-unit rotation, alternate rotation or mirroring, and the only corner option is a cornerstone.
- **Planned, not started:**
  - Milestone 24: laser and digital cutter cut sheets (SVG/DXF)
  - Milestone 25: appliqué motif designer workshop
  - Milestone 26: pieced border rotation, symmetry, whole-unit fitting, strip orientation and corner behavior
  - Milestone 27: block repeat sequences, scrappy fabric cycling, multi-row borders and repeat offset
- **Open wishlist items (not on the roadmap yet):**
  - FPP Designer: allow unlimited or many more sections (currently capped at `A`–`F`).
  - FPP as placeable blocks: make `FPPPattern` placeable like regular Blocks (in Grid cells, Modular layouts, Freeform layers, and Pieced Borders) so they share grid alignment, snapping, rotation, copy/paste, and multi-select, while keeping `FPPLayer` supported for backwards compatibility and whole-quilt pictorial/Photo-to-FPP layouts.
  - FPP Library: Duplicate, Save As New, and other basic library management.
  - Designers toolbar: dedicated buttons and/or a toolbar to open the Block Designer, FPP Designer and the other pop-up designers and studios. Today they are only in the Library/Pattern menus (`main_window.py`, menu setup around lines 1447–1485; toolbars are created around lines 1569–1609).
  - **Low priority:** Pantograph (edge-to-edge quilting stitch pattern) designer, plus import/export of pantograph files. This goes beyond the preset Quilting / Stitching Preview Overlay from Milestone 12.

## 5. Immediate Next Step
1. Commit the roadmap, wishlist and handoff changes: `git add docs/DESIGN.md docs/WISHLIST.md docs/HANDOFF.md && git commit -m "docs: add Milestones 26-27, wishlist cleanup and session handoff"`. This needs `BypassSandbox: true`. Push only if the user asks.
2. Ask the user which milestone is next: **Milestone 26**, which was the most recent discussion, or **Milestone 24**, the next in roadmap order. If they pick 26, start with:
   - The Lock Unit Size / Fit Whole Units fix in `geometry/borders.py::_pieced_edge_pieces`.
   - Strip Orientation in `_solid_edge_polygons`, with a new `BorderSpec` field, `project_io` save/load support, a properties panel control, yardage updates and tests.
3. Also ask whether the open FPP wishlist items (more sections, block-style FPP placement, library management) should become a milestone or be done as a quick polish pass. The pantograph designer and file import/export are low priority, so don't suggest them first. Before starting them, ask which pantograph file formats matter.
