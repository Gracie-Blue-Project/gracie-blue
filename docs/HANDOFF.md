# Gracie Blue — Session Handoff

## 1. Goal & Current Status
**Gracie Blue** is a cross-platform desktop quilt design studio built with Python 3.13, PySide6, Pillow and SQLite (`https://github.com/Gracie-Blue-Project/gracie-blue`). Milestones 1–23 and 26 are done.
- **Latest GitHub release:** **`v0.1.0-beta.10`** (FPP Designer Phases 1–3 + resizable right-inspector `QSplitter` layout fix, pieced border upgrades, wishlist rough edges & workflow tweaks, toolbar docking fix, updated history docs; older releases/builds deleted).
- **Verified baseline on `main` (`v0.1.0-beta.10`, 300 tests passing, 0 ruff errors):**
  - **FPP Designer right-inspector fix (`dialog.py`, `sections_panel.py`):** replaced fixed `352px` width with a resizable `QSplitter` (`[700, 420]`, minimum inspector width `360px`, default window `1180×760`, `ScrollBarAsNeeded`), wrapped `step_label`, and split reference-photo controls into 3 compact rows so nothing crops on the right.
  - **FPP Designer Phase 3 upgrade:** tiny-piece (`< 0.50"`) & sharp-angle (`< 18°`) sewability diagnostics (`analyze_fpp_sewability`), constrained shared-vertex nudge editing (`Edit Vertices (V)` with convexity & T-junction edge-slide guards), **Wireframe**, **¼" SA** dashed section cut outline, **Mirror** live paper-side flip, **Hide/Show Reference Photo (`H`)**, dynamic color slots (`> 6`), and updated history docs (`MILESTONES_DONE.md`, `WISHLIST_ARCHIVE.md`, `WISHLIST.md`).
  - **FPP Designer Phases 1 & 2:** inter-section Y-seam validator & binary assembly solver (`geometry/fpp/assembly.py`), Layers-style `FPPSectionsPanelWidget`, dual-mode Step-Through (`Active Section` vs `Section Assembly`), solved PDF join steps (`fpp_pdf.py`), 15° `Shift` angle snap + live length/angle HUD, 6 snap glyphs, **Auto-Extend**, **Mirror H/V/4-Way** symmetry drafting, single-click seam dissolve, and **Eyedropper (`I`)** / `Alt+Click` sampling.
  - **Pieced Borders, Rough Edges & Workflow Tweaks:** 9 built-in border-specific pieced styles, start offset + ½-unit toggle, individual border/corner patch recoloring, suggested FPP grid sizes (`CellPlacement.custom_width_in`/`custom_height_in`), Duplicate Layer (`Ctrl+J`), palette auto-tool switching, Block/FPP inspector properties (`block_fpp_section.py`), inner `canvas_workspace` `QMainWindow` toolbar docking, and Select-tool 8-handle smart scaling (`smart_transform.py`).

## 2. Architecture & Key Files
- `AGENTS.md`: directory map, quiet test/lint commands, ignore rules.
- `src/gracie_blue/models/layers.py`: `CellPlacement` (optional `custom_width_in`, `custom_height_in`, `offset_x_in`, `offset_y_in`, `free_rotation_deg`), `BorderSpec` (`pieced_style`, `pieced_start_offset_in`, `pieced_patch_overrides`, etc.), `FloatingBlock`, `FPPLayer`.
- `src/gracie_blue/geometry/`: `borders.py` (`PIECED_BORDER_STYLES`, `builtin_pieced_border_unit_patches`), `grid/` (`cell_placement_polygon` in `base.py`), `smart_transform.py` (`smart_scale_rect`, `snap_rotation_angle`), `fpp/` (`assembly.py` inter-section Y-seam solver, `drafting.py` Phases 2–3 snap/angle/extend/symmetry/seam/sewability/vertex helpers, `designer_state.py`, `polygon_ops.py` anchor support).
- `src/gracie_blue/ui/`:
  - `main_window/` (`canvas_workspace` inner toolbar host in `window.py`; `duplicate_layer` in `layers.py`; `block_fpp_section` handlers in `blocks.py`)
  - `canvas/` (Select tool 8-handle free transform + smart scaling + live HUD in `selection.py`/`freeform_edit.py`/`input.py`)
  - `properties_panel/` (`block_fpp_section.py`, `border_section.py`, `grid_section.py`, `freeform_section.py`, `fpp_section.py`, `reference_section.py`)
  - `fpp_designer/` (`sections_panel.py` `FPPSectionsPanelWidget`, `canvas.py`, `canvas_input.py`, `dialog.py`, `dialog_actions.py`), `palette/`, `tool_options/`, `dialogs/`, `swatch_importer/`
- `src/gracie_blue/storage/`: `project_io.py` (`.gracie` JSON), `library/` (SQLite), `export/` (`_render.py`, `image.py`, `*_pdf.py`).
- `docs/ROADMAP.md` (Phase 5 milestones), `docs/WISHLIST.md` (open items), `tests/` (mirrors `src/`).

## 3. Locked-In Decisions & Constraints
- **Stack:** Python 3.13 + PySide6 + Pillow + SQLite, managed with `uv` (`uv.lock`, `pyproject.toml`). Lint with `ruff` (`line-length = 100`, `E/F/I/UP/B`), test with `pytest`.
- **Workspace Rules:** `.agents/rules/token-hygiene.md` (scoped reads, quiet flags) and `.agents/rules/session-handoff.md` (read & update `docs/HANDOFF.md`).
- **Release flow:** commit to `main`, create annotated tag `v0.1.0-beta.N`, then push `main` and tag (triggers `ci.yml` & `release.yml` for Windows/macOS/Linux builds). Ask before deleting releases.
- **Sandbox:** `git commit`, `git tag`, `git push`, and `gh` need `BypassSandbox: true` (try sandboxed first, keep identical `toolSummary` on retry).
- **Backward compatibility:** new model fields need `__post_init__` validation and optional defaults in `storage/project_io.py`; keep canvas, `storage/export/`, yardage, cutting checklist, and PDFs in sync.
- **Before every commit:** `uv run ruff check -q .` clean and `QT_QPA_PLATFORM=offscreen uv run pytest -q -x --no-header` green.

## 4. Known Issues / Open Work
- **Planned roadmap milestones:**
  - **Milestone 24:** laser and digital cutter cut sheets (SVG/DXF).
  - **Milestone 25:** appliqué motif designer workshop.
  - **Milestone 27:** remaining multi-row borders, block repeat sequences & scrappy cycling.
- **Open exploratory wishlist items (`docs/WISHLIST.md`):**
  - Plugin / module system; expanded color palettes & colorways; more rotations, symmetries & patterns for blocks/grids.
  - **Low priority:** Pantograph (edge-to-edge quilting stitch) designer + file import/export.

## 5. Immediate Next Step
1. Confirm `v0.1.0-beta.9` 3-OS release builds are green on GitHub Actions.
2. Begin **Milestone 24** (Laser / Digital Cutter SVG & DXF Export), **Milestone 25** (Appliqué Motif Designer), or **Milestone 27** (remaining multi-row borders, repeat sequences & scrappy cycling).
