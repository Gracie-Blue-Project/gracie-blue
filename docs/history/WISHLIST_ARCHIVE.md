# Completed & Promoted Archive
*Finished items and ideas already moved onto the roadmap. Kept for reference.*

## Completed — Rough Edges & Bugs
- [x] **Multi-select group move & snapping:** Fixed the snap-guide crash during Modular multi-select dragging, added a unified draggable marquee bounding box (dragging anywhere inside the selection box moves all selected blocks/objects together with all relative connections preserved), and added clean outer-bounds snapping for both Modular and Freeform groups.
- [x] **FPP suggested dimensions on grid placement:** FPP patterns placed in regular grids now default to their suggested dimensions (`CellPlacement.custom_width_in` / `custom_height_in`) with per-cell W × H override and `Fit Cell` controls.

## Answered Questions
- [x] **Is there an easy way to make the grids square within the border size, so there is a minimum of cropped blocks / patches in the grid?**
  - Added a one-click **Fit Whole Units Inside Borders** button in **Properties → Grid Properties** (automatically picks the closest square-proportioned `Columns × Rows` for Square Grids inside the inner border opening, or snaps piece size to an even divisor of the inner body width/height for Hexagon, Triangle, Diamond, On-Point, and Wedding Ring grids to minimize cropped edge slivers).
- [x] **Does the yardage calculator include the grid area hidden by the border?**
  - **No** when `Fit to Quilt Canvas (Constrained)` is checked (the default): constrained borders stack inward and automatically shrink/clip every constrained grid layer to the exact inner opening, so zero grid area is hidden behind the border. (Only *unconstrained* layers placed manually underneath a border are counted independently at their full bounds.)

## Completed — UX & Workflow Tweaks
- [x] **Hexagon & Triangle Grid Orientation:** Added **Orientation** selector in New Quilt, Add Custom Grid Layer, and Grid Properties — **Pointy-Top / Flat-Top** for Hexagon grids and **Horizontal (Up/Down) / Vertical (Left/Right)** for Triangle grids, with full vertex-exact pieced polygon block mapping on every orientation.
- [x] **Exact 60° Angle Constraint in Grid Properties:** Added **Exact 60° Equilateral / Diamond** lock to **Properties → Grid Properties** (and **Add Custom Grid Layer**) matching the New Quilt dialog.
- [x] **Quick Eyedropper ↔ Recolor Painting Workflow:** In **Eyedropper (`I`)**, **Left-Click** samples fabric and **Right-Click** immediately paints (Recolor); in **Recolor (`G`)**, **Left-Click** paints and **Right-Click** immediately samples fabric (`Shift+Right-Click` or `Shift+F` opens Fussy Cut).
- [x] **More FPP Designer sections:** Allow unlimited (or many more) sections in the FPP Designer. Sections are currently capped at `A–F`.
- [x] **Place FPP patterns like Blocks (instead of requiring a dedicated FPP layer):** Make `FPPPattern` placeable anywhere a regular Block can go — Grid cells, Modular layouts, Freeform/Floating blocks, and Pieced Borders — so FPP patterns share the same grid alignment, snapping, rotation, flipping, copy/paste, and multi-select tools while keeping FPP numbering, editing, and 1:1 mirrored PDF export. Keep `FPPLayer` supported under the hood for backwards compatibility and whole-quilt pictorial/Photo-to-FPP layouts.
- [x] **FPP Library management:** Add basic library management for FPP patterns, such as **Duplicate**, **Save As New**, and similar actions.
- [x] **Dedicated Designers / Studios toolbar & buttons:** Add dedicated buttons and/or a toolbar to open the Block Designer, FPP Designer, and the other pop-up designers and studios (for example Photo-to-Quilt Studio, Smart Stash Matcher & Planner, Hero Palette, and the future Appliqué Motif Designer). Right now these can only be opened from the **Library** and **Pattern** menus or with shortcuts.
- [x] **Duplicate layer:** Added `Ctrl+J` / Layers panel button & context menu to deep-copy any layer with Undo/Redo support.
- [x] **Palette auto-tool switching:** Selecting a fabric/color switches cleanly to **Recolor (`G`)**, and selecting a Block or FPP Pattern switches to **Place Block (`B`)** (guarded on startup, refreshes, Eyedropper, and Freeform).
- [x] **Block & FPP Pattern inspector properties:** Added dedicated **Block Properties** & **FPP Pattern Properties** sections in the Properties panel.
- [x] **Canvas-docked toolbars:** Toolbars snap cleanly inside the left/right edges or top/bottom of the canvas workspace via `View → Panels → Toolbar Docking` (with saved layout).
- [x] **Select-tool 8-handle free transform & smart scaling:** Corner aspect-lock (Shift unlock, Alt center-scale), edge stretching, magnetic snaps, and live HUD readouts on Modular/Freeform/Grid blocks and FPP blocks.
- [x] **FPP Designer Workshop Phases 1–3:** Inter-section Y-seam validator & binary assembly solver, Layers-style Sections panel, drafting precision tools (15° angle snap, HUD, Auto-Extend, Mirror symmetry, Eyedropper, single-click seam dissolve), shared-vertex nudge editing, Wireframe/¼" SA/Mirror/Photo-Hide modes, sewability warnings, and dynamic color slots.

## Promoted Feature Ideas
- [x] **Rotate blocks in pieced borders** → promoted to **Milestone 26**.
- [x] **Symmetry rotations in pieced borders** → promoted to **Milestone 26**.
- [x] **Change strip border orientation** (horizontal strips are always the full quilt width) → promoted to **Milestone 26**.

## Promoted to Phase 3 Roadmap (in [../ROADMAP.md](../ROADMAP.md))
- **Milestone 13 (Icon-First UI, Tooltips & Label Polish) *(Done)*:**
  - Fix squished/clipped text labels on buttons.
  - Remove underscores (`snake_case`) from UI labels.
  - Replace Layers panel arrows with crisp custom vector arrow icons.
  - Expand tooltips across tool panel, toolbars, and menus.
  - Move toward icon-first UI controls with info in tooltips.
- **Milestone 14 (Effortless Stash Entry, Smart Swatch Capture & Stash-Driven Design) *(Done)*:**
  - Low-friction stash entry (palette quick-add, spreadsheet bulk grid, shorthand parser, bundle adder, swatch-import-to-stash, CSV import/export, inline `±¼ yd` steppers).
  - Smart swatch capture & ingestion (scanner DPI auto-scale, multi-swatch scan splitter, 4-corner perspective flatten + white-balance eyedropper, `Ctrl+V` clipboard paste, auto-trim vendor borders, filename metadata parsing, and watched inbox / LAN phone upload — see [../SWATCH_CAPTURE_GUIDE.md](SWATCH_CAPTURE_GUIDE.md)).
  - Smart stash sufficiency & eligible-fabric matcher ("which fabrics in my stash have enough yardage / cut size for this design?"), live stash usage meter, Auto-Color From Stash, wideback/backing finder, and precut calculator.
- **Milestone 15 (Color Harmony, Value Balance & Modular Layouts) *(Done)*:**
  - Hero Print → Matching Palette Extractor, Live Value Distribution Bar, Modular / Mixed-Size Snapping Grid (`Snap Together` toggleable seam-to-seam placement), and On-Point setting & corner triangle cutting math.
- **Milestone 16 (Sewing Room Companion) *(Done)*:**
  - Project Spec Card (`File → Project Spec Card…`, live Quilt Label preview, stored in `.gracie` & printed on Pattern PDF) and interactive Cutting Mat Checklist (checkable WOF strips in `Yardage & Cutting Estimator` + printable checkboxes on Pattern PDF).
- **Milestone 17 (Dedicated FPP Designer Workshop & FPP Library) *(Done)*:**
  - First-class reusable `FPPPattern` assets in SQLite (schema v4) + dedicated **FPP** tab in the Library palette (4 built-in multi-section starters, `.graciefpp` pack import/export, direct placement onto quilt layouts).
  - Dedicated **FPP Designer** workshop (`Library → FPP Designer Workshop…` / `Ctrl+Shift+F`, or `gracie-blue --fpp`): reference photo underlay, freeform straight-line polygon splitting, piece merging, multi-section grouping (`A–F`), automatic Y-seam & sewing-order validator, step-through sewing preview, live Library/Stash fabric coloring, and Page 1 Assembly Key + 1:1 mirrored section PDF export.
- **Milestone 18 (Photo-to-Quilt & Photo-to-FPP Pipeline) *(Done)*:**
  - Stage 1: Photo-to-Mosaic / Postage-Stamp & HST Quilt matched to personal stash or solids library (`Pattern → Photo-to-Quilt Studio…`).
  - Stage 2: Zero-Y-seam BSP straight-line Photo-to-FPP Vectorization (1/2/4 sections) with automatic valid sewing order, opening directly in the FPP Designer with the source photo loaded.

## Promoted to Phase 4 Roadmap (in [../ROADMAP.md](../ROADMAP.md))
- **Milestone 19 (True Rectangular Blocks & Aspect-Aware Block Studio) *(Done)*:**
  - Independent `Columns × Rows` & aspect-ratio presets (`2:1`, `1:2`, `3:2`, `4:3`, custom) in Block Designer, true-aspect thumbnails & Brick/Half-Drop Repeat Preview, `W × H` Suggested/Min sizes, rotated Modular footprint snapping, and rectangular built-in starters.
- **Milestone 20 (Modular-First Multi-Size Canvas, Smart Fills & Copy/Paste) *(Done)*:**
  - Multi-select, Copy/Paste/Duplicate (`Ctrl+C`/`Ctrl+V`/`Ctrl+D`) for Modular blocks, Floating Blocks, and Appliqué shapes (including multi-block clusters + Align/Distribute).
  - Smart **Fill Quilt**, **Fill Horizontally (Row Run)**, **Fill Vertically (Column Run)**, and **Fill Empty Region** tools using each block's suggested `W × H` (with optional brick offset, alternating rotation/flip, and sashing gutters).
  - Promote Modular Multi-Size Layout as a primary Start Screen / New Quilt option alongside Classic Grid + one-click **Convert Square Grid → Modular Layout**.
- **Milestone 21 (Pieced Polygon Blocks — Hexagon, 60° Triangle & 60° Diamond) *(Done)*:**
  - Polygon block shapes in Block Designer with isometric snap grids & 3-/6-fold symmetry, native zero-distortion mapping onto Hex/Triangle/Diamond grid layers (and Modular/Freeform layers) with 60°/120° rotation, palette shape badges/filtering, and pieced polygon starters.
- **Milestone 22 (Specialty Interlocking Curved & Shaped Quilt Grids) *(Done)*:**
  - First-class **Clamshell**, **Apple Core**, and **Tumbler** grid layer geometries with curved/trapezoidal recoloring, accurate yardage math, and 1:1 printable cutting templates with registration notches.

## Promoted to Phase 5 Roadmap (in [../ROADMAP.md](../ROADMAP.md))
- **Milestone 23 (Shaped / Non-Straight Outer Borders) *(Done)*:**
  - **Scalloped**, **Rounded Corners**, **Wavy / Swag**, and **Sawtooth / Prairie-Point** outer border edge shapes with automatic symmetrical corner-turn fitting, shaped canvas/export silhouette clipping, **Bias Binding** yardage math, and 1:1 printable scallop/corner marking templates (PDF).
- **Milestone 24 (Laser Cutter / Digital Cutter Nested Cut-Sheet Export — SVG / DXF) *(Planned)*:**
  - Tight 2D polygon nesting per fabric onto custom bed/WOF sheets with seam allowances, kerf spacing, grain-direction constraints, dog-ear trimming, and color-coded hairline Cut / Score SVG & DXF export.
- **Milestone 25 (Dedicated Appliqué Motif Designer Workshop & Reusable Motifs Library) *(Planned)*:**
  - Reusable multi-piece `AppliqueMotif` assets in SQLite + **Motifs** palette tab, plus a focused workshop dialog with Bezier curve handles, `4×`/`8×` radial wreath symmetry, grouping, Boolean Weld/Punch, and underlap bulk-trimming.
- **Milestone 26 (Pieced Border Rotation, Symmetry & Whole-Unit Fitting) *(Done)*:**
  - Lock Unit Size + mismatch warning + one-click **Fit Whole Units** spacer-border math (fixes units stretching differently on top vs. sides).
  - Base Rotation, Alternate Rotation (zigzag / sawtooth from one HST), and per-unit click-to-rotate overrides.
  - Edge symmetry (mirror at center inward/outward + optional center unit) and around-quilt Rotational vs. Mirror symmetry.
  - Corner-turn behavior: Cornerstone, Continuous, or Dedicated Corner Unit.
  - Butt-corner Strip Orientation: Top & Bottom Full Width, Sides Full Length, or Pinwheel / Partial Seam, with updated strip cut lengths.
  - 9 border-specific pieced styles, start offsets & ½-unit offsets, and individual pieced border/corner patch recoloring.
- **Milestone 27 (Pieced Border Sequences, Scrappy Cycling & Multi-Row Borders) *(Planned)*:**
  - A-B / A-A-B block repeat sequences, scrappy fabric cycling from sets or stash, multi-row borders (diamonds, Wild Goose Chase), and half-unit repeat offset.
