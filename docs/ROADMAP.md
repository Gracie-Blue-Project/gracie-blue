# Gracie Blue — Architecture & Active Roadmap

Cross-platform desktop quilt design studio built with Python 3.13, PySide6 (`QGraphicsScene`/`QGraphicsView`), Pillow, and SQLite (`uv`, `ruff`, `pytest`).

For completed Milestones 1–23 & 26, SQLite schema (`library.db`), and `.gracie` JSON specs, see [history/MILESTONES_DONE.md](history/MILESTONES_DONE.md). For unpromoted ideas and testing notes, see [WISHLIST.md](WISHLIST.md).

---

## Core Architecture Summary
1. **Hybrid Storage:** Central SQLite asset library (`library.db` — fabrics, stash, blocks, FPP patterns) + self-contained `.gracie` JSON quilt files (snapshotting used assets with `source_library_id` so old files never break).
2. **Layer Stack:** Ordered polymorphic layers (`grid`, `border`, `freeform`, `reference`, `fpp`) stored in quilt inches (`display_units` switches `in`/`mm`).
3. **Normalized Blocks & 4-Scope Recoloring:** Block patches use `[0.0, 1.0]` coordinates and integer `color_slot`s; fabric lookup resolves `patch_overrides` → `slot_fabrics` → fallback swatch across `patch`, `block`, `layer`, and `all_layers`.
4. **Managed Swatch Store:** Deduplicated SHA-256 tiles (`tiles/<hash>`) + `128×128` thumbnails (`thumbs/<hash>`), FTS5 search, and personal stash tracking (`stash_items` / `stash_transactions`).

---

## Planned Work — Re-Prioritized Roadmap (Phases 5–6)

*Milestones 1–23, 26, 28, 29, and 34 are complete; see [history/MILESTONES_DONE.md](history/MILESTONES_DONE.md) and Completed Reference below.*

### Tier 1 — Studio Polish, Visual Identity & Flagship Refinements (Phase 5A)

*Land shared theme tokens, semantic button roles, scrollbars, and flagship studio refinements first so every subsequent milestone inherits the upgraded studio shell without rework.*

35. **Milestone 35 — Fabric Library Studio & Swatch Preview Refinement *(Planned — Next)*:**
    - **Resizable Full-Width Swatch Preview (`ui/swatch_importer/widgets.py`, `ui/fabric_manager/inspector.py`, `single_dialog.py`):** Expand `SwatchTilePreviewWidget` to fill the full inspector width (replacing the centered square frame and `165px` height cap) inside a user-adjustable vertical `QSplitter` persisted in `QSettings`; fix all clipped scale `%`, `−`/`+`, WOF (`42"`/`44"`/`108"`), and reset buttons using M34's `compact` role; add drag-to-pan, toggleable seam-line grid, physical `1"`/`2"` scale bar (`swatch_scale_in`), double-click Lightbox / True-Size Audition, and a decluttered media-strip control row.
    - **Color Map & Compare Board Polish (`color_map.py`, `compare_board.py`):** Add drag-box/lasso multi-select and a Dark/Medium/Light Value Distribution bar to Color & Value Map; add drag-to-reorder pinned fabrics to Compare & Audition (with hook ready for M32 "Save as Palette…").

36. **Milestone 36 — Photo-to-Quilt & Photo-to-FPP Studio v2 *(Planned)*:**
    - **Perceptual Color & Razor-Sharp BSP (`operations/photo_quilt/`):** Upgrade palette selection, pixel matching, and BSP split scoring from Redmean/RGB to perceptual **OKLab / CIELAB**; replace fixed 5-offset BSP cut sampling with a **sorted prefix-sum sweep** testing every cut position along each angle; add **Focal-Area Detail Weighting** (Focus Box/Brush weighting faces/subjects 3×–5× higher in BSP).
    - **Interactive Framing, Palette Curation & Mosaic Styles (`ui/photo_quilt_dialog.py`, `mosaic.py`):** Add draggable crop box, Brightness/Contrast/Saturation/Pre-Smooth controls, an interactive selected-fabric strip (**Lock / Swap / Exclude** + click preview region to inspect/reassign), and expanded mosaic piece styles (QST, Brick/Subway, Hexagon).
    - **Textured Studio Preview & Background Worker:** Render actual fabric textures in preview with Seam Lines toggle, Grayscale Value Check, Before/After split wipe / photo opacity overlay, resizable `QSplitter` studio shell, and non-blocking `QThread` generation with cancelable progress.
    - *Dependencies:* `numpy` **approved** for M36 (`pyproject.toml` update when M36 starts — 20×–100× speedup for OKLab/CIELAB, prefix-sum BSP, k-means, and `ruler_detect.py`); `opencv-python-headless` remains an optional future candidate pending approval.

### Tier 2 — Core Quilting Layout & Palette Power (Phase 5B)

*Land Layer Relationships first, then Reusable Palettes (M32) directly before the Scrappy Engine (M27) so M27 and M35 Compare Board consume real saved palettes with zero throwaway UI, followed by Strip Quilt Grids (M31) reusing M27's symmetry engine.*

30. **Milestone 30 — Layer Relationships, Overlap Warnings & Grouping *(Planned)*:**
    - **Grid-Bound Borders:** Tie border layers to specific grid layers so borders surround the target grid rather than only nesting inward from `QuiltDocument` bounds.
    - **Layer Grouping & Overlap Warnings:** Group layers to move, hide, lock, or duplicate as a unit, with non-blocking warnings when layers overlap unexpectedly.

32. **Milestone 32 — Reusable Color Palettes & Expanded Colorways *(Planned)*:**
    - **Saved Color Palettes:** First-class reusable Color Palette assets in SQLite (build from library, stash, photo, harmony rules, or Fabric Studio Compare Board) with 1-click **Apply Palette to Quilt / Selection**.
    - **Expanded Colorways:** Side-by-side Colorway Comparison view and streamlined palette-to-colorway workflows.

27. **Milestone 27 — Shared Layout Pattern, Symmetry & Scrappy Engine (Grids, Selections & Pieced Borders) *(Planned)*:**
    - **Unified Sequence & Symmetry Engine:** Support alternating block sequences (`A-B`, `A-A-B`), Pinwheel 4-patch rotation, Mirror H/V/4-Way, Diagonal/Brick fills, and seeded Scrappy fabric cycling powered by M32 palettes or stash across **Grid Layouts**, **Canvas Selections**, and **Pieced Borders**.
    - **Multi-Row Pieced Borders & Half-Unit Offset:** Stack 2+ rows of units per border layer with per-row rotation/mirroring, plus half-unit repeat offset so units center on each edge.

31. **Milestone 31 — Strip Quilt Grids & Measurements *(Planned)*:**
    - **Strip Quilt Geometry (`geometry/grid/`):** Strip-pieced, jelly-roll, brick, and bargello-style grids with configurable strip widths (including `1.5"` / `2.5"` presets), variable strip lengths, M27 symmetry modes, and WOF strip cutting math.

### Tier 3 — Workshops, Unified Pipeline & Manufacturing Exports (Phase 6)

*Finish the final asset workshop (M25) so M33's unified piece collector, Pre-Flight Check, and Start Screen archetypes cover every layer and asset type in one pass, feeding directly into M24.*

25. **Milestone 25 — Dedicated Appliqué Motif Designer Workshop & Reusable Motifs Library *(Planned)*:**
    - **Reusable `AppliqueMotif` Library & Palette Tab:** Store multi-piece appliqué motifs as first-class assets in SQLite alongside Blocks and FPP Patterns, with a dedicated **Motifs** tab in the Library palette, starter motifs, `.graciemotif` pack import/export, and one-click stamping & recoloring onto Freeform/Background layers.
    - **Appliqué Motif Designer Workshop:** Built on the shared designer shell (M28/M34) with Bezier curve handles, `4×` / `8×` radial wreath symmetry, Grouping/Ungrouping, Boolean Weld & Punch Hole, and optional underlap bulk-trimming.
    - *Candidate optional dependency (pending explicit user approval):* `shapely` (shared with M24 for exact polygon booleans and seam-allowance offsetting).

33. **Milestone 33 — Unified Cut-Piece Pipeline, Quilt Pre-Flight Check & Start Screen Templates *(Planned)*:**
    - **Unified Piece Collector (`operations/cut_pieces.py`):** Centralize polygon/piece collection across all layer, grid, border, motif, and FPP types so Yardage, Cutting Mat Checklist, Pattern PDF, and M24 Laser/Cutter exports stay guaranteed in sync.
    - **Quilt Pre-Flight Readiness Check:** Non-blocking diagnostic surfacing unassigned fabrics, layer overlaps, border whole-unit mismatches, tiny FPP pieces (`< 0.50"` / `< 18°`), and stash shortfalls before export.
    - **Start Screen Quilt Archetypes:** Interactive starter templates (Classic Sampler, Modern Negative-Space + Appliqué, Jelly-Roll Strip Quilt, On-Point Medallion, FPP Wall Hanging).

24. **Milestone 24 — Laser Cutter & Digital Cutter Nested Cut-Sheet Export (SVG / DXF) *(Planned)*:**
    - **2D Nested Cut-Sheet Engine:** Built on `operations/cut_pieces.py` to collect all quilt pieces grouped by fabric with configurable seam allowance and kerf spacing, tightly 2D-nesting polygons onto user-specified bed/fabric sheet dimensions (auto-paginating across sheets).
    - **Grain Direction & Dog-Ear Controls:** Straight-of-grain locking (`0°/180°`), `90°` rotation, or free rotation for non-directional fabrics, plus optional dog-ear / sharp-tip blunting.
    - **Color-Coded Laser / Plotter SVG & DXF Output:** Hairline **Cut** outlines (`#FF0000`), optional **Score / Etch** seam-line guides (`#0000FF`), piece ID labels, and a `1"` calibration square in **SVG** and **DXF** (`File → Export → Export Laser / Digital Cutter Cut-Sheets…`).
    - *Candidate optional dependency (pending explicit user approval):* `shapely` (shared with M25 for exact polygon offsetting and nesting).

### Tier 4 — Post-1.0 / Exploratory

- **Plugin / Module System:** Allow user-authored modules/plugins once core layer, motif, palette, and grid registries stabilize.
- **Pantograph Designer & File Import/Export *(Low priority)*:** Edge-to-edge longarm quilting stitch pattern designer and file I/O beyond the Milestone 12 Quilting Preview Overlay.

---

### Completed Reference

26. **Milestone 26 — Pieced Border Rotation, Symmetry & Whole-Unit Fitting *(Done)*:**
    - **Lock Unit Size & Fit Whole Units (Spacer Border Math):** Exact `pieced_unit_length_in`, live mismatch warning, and one-click **Fit Whole Units** spacer-border math.
    - **Unit Rotation, Symmetry, Overlap Order & Corner Modes:** Base/alternate/per-unit rotations, edge & around-quilt symmetry, butt-corner overlap orientations (`top_bottom_full`, `sides_full`, `pinwheel_*`), and `cornerstone` / `continuous` / `dedicated_corner` modes synced across canvas, exports, yardage, cutting checklist, and PDFs.

28. **Milestone 28 — Designer UX Consistency Pass & Shared Studio Shell *(Done)*:**
    - **Shared Designer Chrome (`ui/designer_common/`):** Extracted common tool rail, contextual options bar, resizable `QSplitter` inspector, zoom/pan controls, dynamic `> 6` color slots, Eyedropper (`I` / `Alt+Click`), `Hide Ref (H)`, spinbox-safe shortcut guard, and consistent **Save** / **Save As New** / **Save & Use/Place** footer semantics across Block Designer and FPP Designer.
    - **Code Modularity:** Split right-hand inspectors (`block_designer/inspector.py`, `fpp_designer/inspector.py`) so both designer dialogs stay under ~800 lines and are ready for Milestone 25 (Appliqué Motif Designer).

29. **Milestone 29 — Solid Color & Fabric Background Layers *(Done)*:**
    - **First-Class `BackgroundLayer`:** Polymorphic layer (`models/layers.py`, `BackgroundGraphicsItem`) supporting both Sketch solid colors and Library fabric swatches, `fit_to_canvas` (auto-tracking quilt dimensions) or custom rectangle bounds (for split backgrounds / medallion panels), `.gracie` persistence, canvas/PNG/SVG/PDF export, Colorways, Recolor (`BackgroundTarget`), and Duplicate Layer.
    - **Accurate Yardage Modes:** `yardage_mode` (`"whole_piece"` vs `"visual_only"`) so uncut appliqué/wholecloth backgrounds count full area in Yardage & Value Distribution while visual backdrops behind pieced grids never double-count fabric.

34. **Milestone 34 — Studio Visual Identity, Theme Polish & Design Wall Mode *(Done)*:**
    - **Gracie Indigo Brand Theme & Chrome (`ui/theme.py`):** Warm cotton-linen / slate-charcoal palettes with Gracie Indigo accents (`#2B5B9E` / `#4F83CC`), neutral drafting surrounds, slim `QScrollBar` rules, typography/label roles (`muted`, `section`, `accent`, `numeric`), softer `QGroupBox` cards, `resolve_parent_palette()`, and `primary` / `danger` / `compact` button roles fixing compact button clipping (`100%`, WOF chips, `Full`).
    - **Canvas Drafting & Design Wall Mode (`Tab`):** 3-layer soft quilt drop-shadow (`canvas/render.py`), accent ruler hairline + floating `DesignWallOverlayBar` (`rulers.py`, `main_window/`) hiding docks/toolbars/rulers with Grayscale, Grid, Fit, Step Back (`~65%`), and Exit controls.
    - **Cross-Dialog Theme Consistency:** Migrated `PhotoToQuiltDialog`, `YardageDialog`, `SmartStashPlannerDialog`, `HeroPaletteDialog`, `StashManagerDialog`, `ExportPdfDialog`, `NewQuiltDialog`, `AddGridLayerDialog`, and `ScrappyRandomizeDialog` to `StudioPalette` tokens.
