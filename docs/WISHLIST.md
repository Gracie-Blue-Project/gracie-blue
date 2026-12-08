# Gracie Blue — Wishlist, Rough Edges & Testing Notes

A living scratchpad for bugs, rough edges, UX tweaks, and future feature ideas discovered while using **Gracie Blue**.
Referenced by [DESIGN.md](DESIGN.md).

---

## Rough Edges & Bugs
*Jot down anything that feels clunky, breaks, or doesn't behave the way you expected.*

- [ ] *(Add new items here as you test!)*

---

## UX & Workflow Tweaks
*Small quality-of-life improvements, shortcuts, labels, or layout adjustments.*

- [ ] *(Add new ideas here!)*

---

## Feature Wishlist & Exploratory R&D
*Bigger features and future capabilities to consider beyond Phase 3.*

- [ ] **Shaped / Non-Straight Outer Borders (Scalloped, Rounded Corners, Wavy / Swag, Sawtooth / Prairie-Point):**
  - Outer edge shape option on the outermost border layer with automatic corner-turn / repeat fitting (target scallop width & depth that lands symmetrically at all 4 corners).
  - Shaped quilt silhouette & canvas background clipping so curved/scalloped edges display cleanly against the studio surround.
  - Keep rectangular strip yardage for the border fabric itself (sew straight, then trim after quilting), while computing true curved perimeter and flagging **Bias Binding** yardage in the Yardage Report.
  - Future phase: concave clipping for *pieced* outer borders + 1:1 printable scallop/corner marking templates in the tiled PDF exporter.
- [ ] **Laser Cutter / Digital Cutter Nested Cut-Sheet Export (SVG / DXF):**
  - Export all quilt pieces grouped by fabric with seam allowances applied, **tightly 2D-nested** onto user-specified fabric/bed sheet dimensions (e.g., laser bed size or fat quarter / WOF sheet, auto-paginating across multiple sheets when needed).
  - Support polygon nesting (triangles, diamonds, hexagons, curves, appliqué, FPP pieces) with configurable **piece spacing / kerf**, **grain-direction constraint** (lock to straight-of-grain `0°/180°`, `90°` steps, or free rotation for non-directional fabrics), and optional **shared-edge / dog-ear trimming**.
  - Color-coded vector layers for laser workflows (e.g., hairline **Cut** outlines vs. optional **Score / Etch** seam-line guides and piece ID labels, plus optional `1"` calibration square).
- [ ] **Dedicated Appliqué Motif Designer Workshop & Reusable Motifs Library:**
  - Focused workshop dialog (matching **Block Designer** and **FPP Designer**) that saves multi-piece appliqué motifs to a **Motifs** tab in the Library palette for stamping and recoloring across quilts.
  - Quilt-native vector drafting tools inside the workshop: Bezier curve handles, radial/mirror wreath symmetry (`4×` / `8×` Baltimore Album style), Grouping / Ungrouping, Boolean Weld (Union) & Punch Hole (Subtract), and optional underlap bulk-trimming for layered pieces.

---

## Promoted to Phase 3 Roadmap (in [DESIGN.md](DESIGN.md))
- **Milestone 13 (Icon-First UI, Tooltips & Label Polish) *(Done)*:**
  - Fix squished/clipped text labels on buttons.
  - Remove underscores (`snake_case`) from UI labels.
  - Replace Layers panel arrows with crisp custom vector arrow icons.
  - Expand tooltips across tool panel, toolbars, and menus.
  - Move toward icon-first UI controls with info in tooltips.
- **Milestone 14 (Effortless Stash Entry, Smart Swatch Capture & Stash-Driven Design) *(Done)*:**
  - Low-friction stash entry (palette quick-add, spreadsheet bulk grid, shorthand parser, bundle adder, swatch-import-to-stash, CSV import/export, inline `±¼ yd` steppers).
  - Smart swatch capture & ingestion (scanner DPI auto-scale, multi-swatch scan splitter, 4-corner perspective flatten + white-balance eyedropper, `Ctrl+V` clipboard paste, auto-trim vendor borders, filename metadata parsing, and watched inbox / LAN phone upload — see [SWATCH_CAPTURE_GUIDE.md](SWATCH_CAPTURE_GUIDE.md)).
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

## Promoted to Phase 4 Roadmap (in [DESIGN.md](DESIGN.md))
- **Milestone 19 (True Rectangular Blocks & Aspect-Aware Block Studio) *(Done)*:**
  - Independent `Columns × Rows` & aspect-ratio presets (`2:1`, `1:2`, `3:2`, `4:3`, custom) in Block Designer, true-aspect thumbnails & Brick/Half-Drop Repeat Preview, `W × H` Suggested/Min sizes, rotated Modular footprint snapping, and rectangular built-in starters.
- **Milestone 20 (Modular-First Multi-Size Canvas, Smart Fills & Copy/Paste) *(Done)*:**
  - Multi-select, Copy/Paste/Duplicate (`Ctrl+C`/`Ctrl+V`/`Ctrl+D`) for Modular blocks, Floating Blocks, and Appliqué shapes (including multi-block clusters + Align/Distribute).
  - Smart **Fill Quilt**, **Fill Horizontally (Row Run)**, **Fill Vertically (Column Run)**, and **Fill Empty Region** tools using each block's suggested `W × H` (with optional brick offset, alternating rotation/flip, and sashing gutters).
  - Promote Modular Multi-Size Layout as a primary Start Screen / New Quilt option alongside Classic Grid + one-click **Convert Square Grid → Modular Layout**.
- **Milestone 21 (Pieced Polygon Blocks — Hexagon, 60° Triangle & 60° Diamond) *(Done)*:**
  - Polygon block shapes in Block Designer with isometric snap grids & 3-/6-fold symmetry, native zero-distortion mapping onto Hex/Triangle/Diamond grid layers (and Modular/Freeform layers) with 60°/120° rotation, palette shape badges/filtering, and pieced polygon starters.
- **Milestone 22 (Specialty Interlocking Curved & Shaped Quilt Grids) *(Planned)*:**
  - First-class **Clamshell**, **Apple Core**, and **Tumbler** grid layer geometries with curved/trapezoidal recoloring, accurate yardage math, and 1:1 printable cutting templates with registration notches.

---

## Notes & Ideas Scratchpad
*Freeform notes while designing quilts.*

- 
