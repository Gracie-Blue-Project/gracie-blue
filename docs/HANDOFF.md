# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow and SQLite. The repo is https://github.com/Gracie-Blue-Project/gracie-blue. Milestones 1–23 are done.
- Latest GitHub release is **`v0.1.0-beta.6`** (tagged at `cee4648`).
- The codebase was restructured for modular AI-agent navigation (`AGENTS.md`, `.ignore`, split packages, `src`-mirrored `tests/`), passing **254 tests** with **0 ruff errors**.
- Older GitHub releases, tags (`beta.1`–`beta.5`) and Actions build artifacts were deleted. Only `beta.6` is available on GitHub.

## 2. Architecture & Key Files
- `AGENTS.md`: concise directory map, quiet test/lint commands, and ignore rules.
- `src/gracie_blue/models/layers.py`: layer and data models. `BorderSpec` holds `corner_style`, `fill_mode` (`solid`/`pieced`), `pieced_block_key`, `pieced_unit_length_in`, `pieced_slot_fabrics`, `cornerstone_block_key`, `fit_to_canvas`, `edge_shape`, `edge_repeat_in` and `edge_depth_in`.
- `src/gracie_blue/geometry/borders.py`: border geometry (`_solid_edge_polygons()`, `_cornerstone_polygons()`, `_pieced_edge_pieces()`, `build_border_pieces()`, shaped-edge outlines).
- `src/gracie_blue/geometry/grid/`: grid package (`square`, `onpoint_diamond`, `hex_triangle`, `wedding_ring`, `curved`, `modular`, `templates`, `mapping`, `factory`).
- `src/gracie_blue/ui/`: split into focused packages:
  - `main_window/` (`window.py`, `actions.py`, `menus_toolbars.py`, `layers.py`, `cells.py`, `freeform.py`, etc.; border handler `set_border_pieced_block()` in `layers.py`)
  - `canvas/`, `dialogs/`, `properties_panel/` (`border_section.py` has border controls), `block_designer/`, `fpp_designer/` (sections currently capped at `A`–`F` in `tools.py`/`dialog.py`), `palette/` (`actions.py`/`widget.py` FPP tab lacks duplicate/save-as), `tool_options/`, `swatch_importer/`
- `src/gracie_blue/storage/`: `project_io.py` (`.gracie` JSON), `library/` (SQLite), `export/` (`_render.py`, `image.py`, `*_pdf.py`).
- `docs/ROADMAP.md`: active Phase 5 roadmap (Milestones 24–27); completed history is in `docs/history/MILESTONES_DONE.md`.
- `docs/WISHLIST.md`: open items only (completed/promoted archive is in `docs/history/WISHLIST_ARCHIVE.md`).
- `tests/`: mirrors `src/` (`models/`, `geometry/`, `operations/`, `storage/`, `ui/`, plus `test_smoke.py` and `conftest.py`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + SQLite, managed with `uv` (`uv.lock`, `pyproject.toml`). Lint with `ruff`, test with `pytest`.
- **Release flow:** commit to `main`, create an annotated tag `v0.1.0-beta.N`, then push `main` and the tag. Pushing the tag triggers the `ci.yml` and `release.yml`, building Windows, macOS and Linux packages. Ask before deleting any releases.
- **Sandbox:** `git tag`, `git commit`, `git push`, and `gh` commands need `BypassSandbox: true`. Try sandboxed first, and keep the same `toolSummary` when retrying.
- **Model and format changes:** new fields go on the model dataclasses with validation in `__post_init__`. They must save and load through `storage/project_io.py` without breaking older `.gracie` files. Border changes must work in the canvas, in `storage/export/`, and in yardage, cutting checklist and Pattern PDF output.
- **Before every commit:** `uv run ruff check -q .` must be clean and `QT_QPA_PLATFORM=offscreen uv run pytest -q -x` must pass.

## 4. Known Issues / Blockers
- **Pieced borders stretch units:** `_pieced_edge_pieces()` uses `round(span / unit_len)` separately for each edge, so units stretch differently on top/bottom vs. sides. Milestone 26 fixes this.
- **Butt-corner strip direction is fixed:** top/bottom strips always run the full width. Milestone 26 plans a Strip Orientation option.
- **Pieced border rotation:** no per-unit rotation, alternate rotation or mirroring yet; cornerstone is the only corner option.
- **Planned, not started:**
  - Milestone 24: laser and digital cutter cut sheets (SVG/DXF)
  - Milestone 25: appliqué motif designer workshop
  - Milestone 26: pieced border rotation, symmetry, whole-unit fitting, strip orientation and corner behavior
  - Milestone 27: block repeat sequences, scrappy fabric cycling, multi-row borders and repeat offset
- **Open wishlist items (not on the roadmap yet):**
  - FPP Designer: allow unlimited or many more sections (currently capped at `A`–`F`).
  - FPP as placeable blocks: make `FPPPattern` placeable like regular Blocks (Grid, Modular, Freeform, Pieced Borders) while keeping `FPPLayer` supported for backwards compatibility and whole-quilt Photo-to-FPP.
  - FPP Library: Duplicate, Save As New, and other basic library management.
  - Designers toolbar: dedicated buttons and/or toolbar for Block Designer, FPP Designer, and other pop-up studios (`ui/main_window/menus_toolbars.py`).
  - Plugin / module system: allow users to write and load custom modules/plugins.
  - **Low priority:** Pantograph (edge-to-edge quilting stitch pattern) designer + file import/export.

## 5. Immediate Next Step
1. Ask the user which milestone is next: **Milestone 26** (most recent discussion) or **Milestone 24** (next in roadmap order). If they pick 26, start with:
   - The Lock Unit Size / Fit Whole Units fix in `geometry/borders.py::_pieced_edge_pieces`.
   - Strip Orientation in `_solid_edge_polygons`, with a new `BorderSpec` field, `storage/project_io.py` save/load support, a `ui/properties_panel/border_section.py` control, yardage updates and tests.
2. Also ask whether the open FPP wishlist items (more sections, block-style FPP placement, library management) should become a milestone or a quick polish pass. Pantograph designer/import-export is low priority — don't suggest it first; ask which pantograph file formats matter before starting it.
