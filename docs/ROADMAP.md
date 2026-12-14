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

*Milestones 1–23 and Milestone 26 are complete; see [history/MILESTONES_DONE.md](history/MILESTONES_DONE.md).*

### Tier 1 — Foundations & Studio Consistency (Phase 5A)

28. **Milestone 28 — Designer UX Consistency Pass & Shared Studio Shell *(Done)*:**
    - **Shared Designer Chrome (`ui/designer_common/`):** Extracted common tool rail, contextual options bar, resizable `QSplitter` inspector, zoom/pan controls, dynamic `> 6` color slots, Eyedropper (`I` / `Alt+Click`), `Hide Ref (H)`, spinbox-safe shortcut guard, and consistent **Save** / **Save As New** / **Save & Use/Place** footer semantics across Block Designer and FPP Designer.
    - **Code Modularity:** Split right-hand inspectors (`block_designer/inspector.py`, `fpp_designer/inspector.py`) so both designer dialogs stay under ~800 lines and are ready for Milestone 25 (Appliqué Motif Designer).

29. **Milestone 29 — Solid Color & Fabric Background Layers *(Done)*:**
    - **First-Class `BackgroundLayer`:** Polymorphic layer (`models/layers.py`, `BackgroundGraphicsItem`) supporting both Sketch solid colors and Library fabric swatches, `fit_to_canvas` (auto-tracking quilt dimensions) or custom rectangle bounds (for split backgrounds / medallion panels), `.gracie` persistence, canvas/PNG/SVG/PDF export, Colorways, Recolor (`BackgroundTarget`), and Duplicate Layer.
    - **Accurate Yardage Modes:** `yardage_mode` (`"whole_piece"` vs `"visual_only"`) so uncut appliqué/wholecloth backgrounds count full area in Yardage & Value Distribution while visual backdrops behind pieced grids never double-count fabric.

30. **Milestone 30 — Layer Relationships, Overlap Warnings & Grouping *(Planned)*:**
    - **Grid-Bound Borders:** Tie border layers to specific grid layers so borders surround the target grid rather than only nesting inward from `QuiltDocument` bounds.
    - **Layer Grouping & Overlap Warnings:** Group layers to move, hide, lock, or duplicate as a unit, with non-blocking warnings when layers overlap unexpectedly.

### Tier 2 — Core Quilting Design Power (Phase 5B)

27. **Milestone 27 — Shared Layout Pattern, Symmetry & Scrappy Engine (Grids, Selections & Pieced Borders) *(Planned)*:**
    - **Unified Sequence & Symmetry Engine:** Support alternating block sequences (`A-B`, `A-A-B`), Pinwheel 4-patch rotation, Mirror H/V/4-Way, Diagonal/Brick fills, and seeded Scrappy fabric cycling from a palette or stash across **Grid Layouts**, **Canvas Selections**, and **Pieced Borders**.
    - **Multi-Row Pieced Borders & Half-Unit Offset:** Stack 2+ rows of units per border layer with per-row rotation/mirroring, plus half-unit repeat offset so units center on each edge.

31. **Milestone 31 — Strip Quilt Grids & Measurements *(Planned)*:**
    - **Strip Quilt Geometry (`geometry/grid/`):** Strip-pieced, jelly-roll, brick, and bargello-style grids with configurable strip widths (including `1.5"` / `2.5"` presets), variable strip lengths, symmetry modes, and WOF strip cutting math.

32. **Milestone 32 — Reusable Color Palettes & Expanded Colorways *(Planned)*:**
    - **Saved Color Palettes:** First-class reusable Color Palette assets in SQLite (build from library, stash, photo, or harmony rules) with 1-click **Apply Palette to Quilt / Selection**.
    - **Expanded Colorways:** Side-by-side Colorway Comparison view and streamlined palette-to-colorway workflows.

### Tier 3 — Workshops, Manufacturing Exports & Studio Polish (Phase 6)

25. **Milestone 25 — Dedicated Appliqué Motif Designer Workshop & Reusable Motifs Library *(Planned)*:**
    - **Reusable `AppliqueMotif` Library & Palette Tab:** Store multi-piece appliqué motifs as first-class assets in SQLite alongside Blocks and FPP Patterns, with a dedicated **Motifs** tab in the Library palette, starter motifs, `.graciemotif` pack import/export, and one-click stamping & recoloring onto Freeform/Background layers.
    - **Appliqué Motif Designer Workshop:** Built on the shared designer shell (M28) with Bezier curve handles, `4×` / `8×` radial wreath symmetry, Grouping/Ungrouping, Boolean Weld & Punch Hole, and optional underlap bulk-trimming.

33. **Milestone 33 — Unified Cut-Piece Pipeline, Quilt Pre-Flight Check & Start Screen Templates *(Planned)*:**
    - **Unified Piece Collector (`operations/cut_pieces.py`):** Centralize polygon/piece collection across all layer, grid, border, motif, and FPP types so Yardage, Cutting Mat Checklist, Pattern PDF, and M24 Laser/Cutter exports stay guaranteed in sync.
    - **Quilt Pre-Flight Readiness Check:** Non-blocking diagnostic surfacing unassigned fabrics, layer overlaps, border whole-unit mismatches, tiny FPP pieces (`< 0.50"` / `< 18°`), and stash shortfalls before export.
    - **Start Screen Quilt Archetypes:** Interactive starter templates (Classic Sampler, Modern Negative-Space + Appliqué, Jelly-Roll Strip Quilt, On-Point Medallion, FPP Wall Hanging).

24. **Milestone 24 — Laser Cutter & Digital Cutter Nested Cut-Sheet Export (SVG / DXF) *(Planned)*:**
    - **2D Nested Cut-Sheet Engine:** Built on `operations/cut_pieces.py` to collect all quilt pieces grouped by fabric with configurable seam allowance and kerf spacing, tightly 2D-nesting polygons onto user-specified bed/fabric sheet dimensions (auto-paginating across sheets).
    - **Grain Direction & Dog-Ear Controls:** Straight-of-grain locking (`0°/180°`), `90°` rotation, or free rotation for non-directional fabrics, plus optional dog-ear / sharp-tip blunting.
    - **Color-Coded Laser / Plotter SVG & DXF Output:** Hairline **Cut** outlines (`#FF0000`), optional **Score / Etch** seam-line guides (`#0000FF`), piece ID labels, and a `1"` calibration square in **SVG** and **DXF** (`File → Export → Export Laser / Digital Cutter Cut-Sheets…`).

### Tier 4 — Post-1.0 / Exploratory

- **Plugin / Module System:** Allow user-authored modules/plugins once core layer, motif, palette, and grid registries stabilize.
- **Pantograph Designer & File Import/Export *(Low priority)*:** Edge-to-edge longarm quilting stitch pattern designer and file I/O beyond the Milestone 12 Quilting Preview Overlay.

---

### Completed Reference

26. **Milestone 26 — Pieced Border Rotation, Symmetry & Whole-Unit Fitting *(Done)*:**
    - **Lock Unit Size & Fit Whole Units (Spacer Border Math):** Exact `pieced_unit_length_in`, live mismatch warning, and one-click **Fit Whole Units** spacer-border math.
    - **Unit Rotation, Symmetry, Overlap Order & Corner Modes:** Base/alternate/per-unit rotations, edge & around-quilt symmetry, butt-corner overlap orientations (`top_bottom_full`, `sides_full`, `pinwheel_*`), and `cornerstone` / `continuous` / `dedicated_corner` modes synced across canvas, exports, yardage, cutting checklist, and PDFs.
