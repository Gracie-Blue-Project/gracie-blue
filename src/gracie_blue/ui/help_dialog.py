from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.ui.start_screen import _build_rounded_portrait, _resolve_gracie_photo_path
from gracie_blue.ui.theme import get_studio_palette


@dataclass(frozen=True)
class GuideSection:
    """Single topic chapter in the built-in Gracie Blue User Guide."""

    slug: str
    title: str
    summary: str
    body_markdown: str


USER_GUIDE_SECTIONS: tuple[GuideSection, ...] = (
    GuideSection(
        slug="getting-started",
        title="1. Getting Started & Workspace",
        summary="Welcome screen, example quilts, themes, navigation, and panels.",
        body_markdown="""
## Welcome to Gracie Blue

Gracie Blue is a quilt design studio built for planning traditional, modern, curved, appliqué,
and Foundation Paper Pieced (FPP) quilts with accurate yardage and 1:1 printable templates.

### Starting a New Quilt
- Use **File → Welcome / Start Screen** or **File → New Quilt… (`Ctrl+N`)** to pick a standard
  preset (*Baby, Crib, Throw, Twin, Queen, King*) or enter custom dimensions, grid type, and
  seam allowance.
- Open the bundled starter project via **File → Open Example Quilt…** (in the `examples/`
  folder) to explore a simple classic block sampler with a solid border right away.

### Navigating the Quilt Canvas
- **Zoom:** Scroll the **Mouse Wheel**, press **`Ctrl++` / `Ctrl+-`**, or use the bottom-right
  zoom slider.
- **Fit to View:** Press **`Ctrl+0`** to frame the entire quilt cleanly.
- **Pan:** Hold **`Space + Left-Drag`** or drag with the **Middle Mouse Button**.
- **Canvas Focus Mode:** Press **`Tab`** (or **View → Workspace → Canvas Focus**) to hide side
  panels and maximize canvas space; press **`Tab`** again to restore them.

### Themes & Units
- Switch between **Light Studio** and **Dark Studio** anytime via **Settings → Theme** (both
  use neutral gray canvas surrounds so fabric colors stay visually accurate).
- Switch display units between **Inches (`in`)**, **Millimeters (`mm`)**, and **Centimeters
  (`cm`)** via **Settings → Display Units** or by clicking the top-left ruler corner button.

### Layers & Properties Panels
- Use **Layers** to add, reorder, hide, lock, adjust opacity, duplicate, or delete layers. Select a
  layer row and press **`Space`** to toggle visibility, **`F2`** to rename, or **`Delete`** to
  remove; right-click any layer for **Solo Layer (Toggle Others)**, **Show All Layers**, and
  **Unlock All Layers**.
- **Properties** puts **Units** and compact `W × H` **Canvas Size** inside a **Quilt Canvas**
  header with live dimensions. Locked layers show a notice banner with a 1-click **Unlock** button.

### History Timeline & Pinned Snapshots
- Open the **History** tab (docked behind **Layers**) to inspect step timestamps, filter steps by
  label, click any state to jump to it, or jump back to Step 1 with the **Initial State** button.
- Pin key milestones with **Edit → Save History Snapshot… (`Ctrl+Alt+S`)** (or the **History**
  snapshot button / step right-click menu). Pinned snapshots survive timeline branching and step
  limits, and restore as undoable edits. Right-click steps to **Rename Step…** or **Delete States
  After This**, or use **Clear History** to collapse the timeline while keeping your snapshots.
""",
    ),
    GuideSection(
        slug="canvas-tools",
        title="2. Canvas Tools & Recolor Scopes",
        summary="Placing blocks, rotating, recoloring with 4 scopes, eyedropper, and selection.",
        body_markdown="""
## Main Studio Toolbar

All drafting tools live on the left vertical rail, and the **Top Options Bar** automatically
adapts to show controls for whichever tool is active.

- **Place Block (`B`):** Click an empty cell to place the active block. Use the **Colors**
  slot chips in the top bar to pick any fabric or sketch color per slot, click **Cycle** to
  invert/rotate slots for alternating positive/negative blocks, or pick any auto-detected
  **Quilt Variant** already used on your quilt to stamp exact colored copies without cluttering
  your Block Library. Click an occupied cell again (or **Right-Click**) to rotate it 90°
  (`Shift+Click` rotates counter-clockwise). On fabric-only grids (*Hexagon, Diamond, Triangle,
  Double Wedding Ring*), click or drag to paint fabric cells directly.
- **Rotate / Flip (`R`):** Left-click any placed block to rotate 90° (or choose Rotate CCW /
  Flip H / Flip V in the top options bar). **Right-Click** flips the block.
- **Recolor / Paint Bucket (`G`):** Left-click any patch, border piece, sashing strip, appliqué
  shape, or FPP piece to paint it with the active fabric, or **Right-Click** any patch to
  instantly sample its fabric (Eyedropper) without switching tools (`Shift+Right-Click` or
  `Shift+F` opens Fussy Cut). Choose one of 4 scopes using the options bar or number keys
  **`1`–`4`**:
  - **`1` Patch:** Paints only the single clicked patch.
  - **`2` Block / Region:** Paints all patches sharing that color slot inside the clicked block
    (or matching Double Wedding Ring regions).
  - **`3` Layer:** Swaps every occurrence of the clicked fabric across the active layer.
  - **`4` All Layers:** Swaps the clicked fabric globally across all unlocked layers.
- **Eyedropper (`I` or `Alt+Click` from any tool):** **Left-Click** to sample a patch's fabric
  (and block, if applicable), and **Right-Click** to paint immediately with the sampled fabric.
- **Clear Cell (`E`):** Click cells to remove placed blocks or painted fabric fills.
- **Select / Move (`V`):** Drag across grid cells to marquee-select (`Ctrl+C` / `Ctrl+V` copies
  and pastes selections, or save a selection as a reusable block). On Modular, Freeform, and
  FPP layers, drag shapes/sections to move, drag corners to scale, and drag the top handle to
  rotate.
- **Freeform / Appliqué (`P`):** Stamp appliqué shapes, drop floating blocks, or click polygon
  vertices to trace custom improv shapes (double-click or `Enter` closes the polygon).
- **Hand / Pan (`H`):** Click and drag anywhere on the canvas to pan smoothly across large quilts
  (you can also hold `Space` to pan temporarily from any tool).
- **Tape Measure (`M`):** Click and drag between any two points on the quilt to read exact
  distance, `ΔX`, `ΔY`, and angle in your active display units. Hold `Shift` to snap to `45°`
  increments; right-click or press `Esc` to clear.
- **Quick Rail Controls:** Toggle **Show Seam Lines** or **Grayscale Value Check**, jump straight
  to **Undo / Redo**, open **Design Block** or **Yardage & Cutting Estimator**, or **Fit to View**
  directly from the left Tools rail.
""",
    ),
    GuideSection(
        slug="grids-and-layouts",
        title="3. Grids, On-Point, Hexagons & Modular",
        summary="Square sashing, 45° On-Point, Modular mixed-size blocks, EPP & Wedding Ring.",
        body_markdown="""
## Quilt Layout Types

Add new grid layers via **Layer → Add Square Grid Layer** or **Layer → Add Custom Grid Layer…**
(or the **Add Layer** button in the Layers panel).

### Square Grid + Sashing & Cornerstones
- Adjust columns, rows, and block dimensions in the **Properties** panel.
- Expand **Sashing & Cornerstones** in Properties to add interior (and optional outer-edge)
  sashing strips plus contrasting cornerstones, with automatic yardage calculation.
- Use **Edit → Layout Helpers** for one-click **Alternating Checkerboard** fills and **Scrappy
  Randomize**.

### On-Point (`45°`) Setting
- Rotates every block 45° on point and automatically computes exact **Side Setting Triangle**
  and **Corner Setting Triangle** cutting square sizes inside **Pattern → Yardage & Cutting
  List…**.

### Modular / Multi-Size Blocks (Recommended Studio Layout)
- Place square and rectangular blocks of any size (e.g., `12"` stars next to `9"×12"` houses and
  `8"×4"` flying geese) on one magnetic seam-to-seam snapping canvas.
- **Smart Fills (`Fill ▾` in top bar or Edit → Layout Helpers):**
  - **Fill Quilt** (Uniform, **Brick Half-Drop**, or **Alternating Rotate**), automatically
    skipping around already-placed medallion/focal blocks, with optional gutter/sashing spacing.
  - **Fill Horizontally (Row Run)** & **Fill Vertically (Column Run):** Extend the active or
    selected block cleanly across a row or down a column for instant flying-geese bands, strip
    runs, and piano-key borders.
- **Multi-Select, Copy/Paste & Align (`Select / Move (V)`):** Drag a rubber-band marquee or
  `Shift+Click` multiple blocks (or Freeform appliqué shapes) to move them together, **Copy
  (`Ctrl+C`) / Paste (`Ctrl+V`) / Duplicate (`Ctrl+D`)** seam-flush across the quilt, or
  **Align & Distribute** edges cleanly.
- **Convert Anytime:** Use **Layer → Convert Square Grid to Modular Layout** to convert any
  fixed grid layer into a Modular layout while keeping every placed block, rotation, and fabric.

### Specialized Tessellations & Pieced Polygon Blocks
- **Hexagon (EPP), 60° Triangle (Pyramids), & 60° Diamond:** Paint solid fabrics fast by
  drag-painting with a standard square block selected, **or** select a matching **Pieced Polygon
  Block** (*Hexagon Star (Hex)*, *Kaleidoscope Wedge (60° Tri)*, *Tumbling Star (60° Dia)*, or
  your own custom polygon block) to stamp multi-patch pieced units directly into every cell with
  exact vertex alignment and native `60°` / `120°` / `180°` rotation (plus one-click **Fill
  Empty Cells**). Switch **Orientation** (*Pointy-Top / Flat-Top* hexagons or *Horizontal /
  Vertical* triangles), toggle **Exact 60° Proportion**, or click **Fit Whole Units Inside
  Borders** anytime in **Properties → Grid Properties**.
- **Double Wedding Ring:** Interactive interlocking arcs, melons, centers, and cornerstones
  with **Auto-Color Rings** and region-level recoloring.
- **Clamshell, Apple Core & Tumbler:** First-class interlocking curved and trapezoidal quilt
  grids with drag-to-paint fabric coloring, one-click **Fill Alternate Rows / Fill Alternating**,
  accurate curved-piece yardage, and **File → Export → Export 1:1 Curved & Shaped Grid
  Templates (PDF)…** (with solid seam line, dashed `1/4"` cut line, registration notches,
  grainline arrow, and `1"` calibration square).

### Per-Layer Grid Line Colors
- Single-grid quilts keep a clean neutral slate-gray grid line by default.
- When a quilt has **two or more Grid Layers**, Gracie Blue automatically assigns each grid
  layer a distinct guide-line color (with a matching color dot in the **Layers** panel) so
  overlapping grids are easy to tell apart—the active layer draws crisp and bright while
  inactive visible grids stay softly translucent.
- Customize any grid layer's guide color in **Properties → Grid Lines**, or click **Auto** to
  return to automatic per-layer colors.
""",
    ),
    GuideSection(
        slug="borders-freeform-quilting",
        title="4. Borders, Appliqué & Quilting Overlay",
        summary="Stacked solid/pieced borders, freeform appliqué, tracing underlays, and quilting.",
        body_markdown="""
## Background Layers (Solid or Fabric)
- Add a bottom backdrop via **Layer → Add Background Layer** (or the **Layers** `+` menu) using
  any Sketch solid color or Library fabric swatch.
- Leave **Fit to Quilt Canvas** checked so the background tracks quilt resizes automatically, or set
  custom rectangle bounds for split backgrounds and medallion panels.
- Choose **Whole Piece / Appliqué Backing** vs **Visual Only** yardage mode so uncut wholecloth
  backgrounds count toward yardage while visual-only backdrops behind pieced grids never
  double-count fabric.

## Stacked Borders
- Choose **Layer → Add Border Layer…** to wrap a solid or pieced border around your quilt
  (multiple borders stack automatically from inside out, expanding the quilt canvas and keeping
  Grid, Freeform, and FPP layers centered).
- Customize **Top / Right / Bottom / Left** widths independently, choose **Butt**, **Mitered**,
  or **Cornerstone** corners, and switch to **Pieced Border** mode for Piano Keys or repeating
  border blocks.
- **Shaped Outer Borders:** Set **Outer Edge** on the outermost border to **Scalloped**,
  **Rounded Corners**, **Wavy / Swag**, or **Sawtooth / Prairie-Point** with automatic
  symmetrical corner-turn fitting. Gracie Blue clips the quilt silhouette (both solid and pieced
  outer borders!) cleanly on canvas and in PNG/SVG/PDF exports, flags **Bias Binding** yardage
  using the true curved perimeter, and prints 1:1 corner-turn & edge-repeat guides via **File →
  Export → Export 1:1 Shaped Border Marking Templates (PDF)…**.

## Freeform & Appliqué Layers
- Add a **Freeform / Appliqué** layer (**Layer → Add Freeform / Appliqué Layer**) to place any of
  the **12 classic quilting appliqué motifs** (*Star, Circle, Oval, Half-Circle, Melon/Orange
  Peel, Heart, Diamond, Leaf, Teardrop/Petal, 5-Petal Flower, Folk Tulip, Curved Bias Stem*),
  trace custom shapes with **Smooth Curve** enabled, or float scaled/rotated blocks above your grid.
- **Import SVG & Add Text / Monograms:** Click **Import SVG…** or **Add Text…** on the Freeform
  options bar (or under **Layer**) to import multi-part SVG motifs with preserved layout & colors
  or stamp fabric-filled names and monograms in any installed font.
- **Layering, Quick Actions & Edit Points:** When an appliqué shape is selected in **Select (`V`)**,
  the top options bar displays contextual quick controls (**Edit Points**, **Duplicate (`Ctrl+D`)**,
  **Flip H / V**, **Up / Down** stacking, **Center**, and **Delete**). Click **Edit Points** (or
  double-click any appliqué shape) to drag individual vertices directly on the quilt, double-click
  an edge to add a point, right-click a point to delete it, or press `Esc` to exit. Exact numeric
  controls and **Fabric / Color** also live in the **Properties** panel.
- **1:1 Appliqué Templates (PDF):** Export via **File → Export → Export 1:1 Appliqué Templates
  (PDF)…** with a Page 1 numbered **Placement & Layering Key** plus your choice of **Raw-Edge
  Fusible (Mirrored, `0"` allowance)** or **Needle-Turn (Right-side-up, `3/16"` or `1/4"`
  turn-under line)**.
- Toggle **View → Guides & Overlays → Alignment Snap Guides** for smart magnetic center and
  edge alignment while dragging.

## Reference Image Underlay
- Choose **Layer → Add Reference Image Underlay…** to place a translucent photo or sketch
  beneath your quilt layers for tracing appliqué or improv designs (reference layers are
  automatically excluded from final PNG/SVG/PDF exports).

## Non-Destructive Quilting Overlay
- Preview finished stitch texture via **View → Guides & Overlays → Quilting Overlay…**.
- Choose **Matchstick**, **Crosshatch**, **Echo**, or **Stipple**, and adjust line spacing,
  angle, thread color, and opacity without modifying any piecing layers.
""",
    ),
    GuideSection(
        slug="block-designer",
        title="5. Block Designer Studio",
        summary="Drafting straight & curved blocks, sub-unit stamps, symmetry, and repeat preview.",
        body_markdown="""
## Designing Custom Quilt Blocks

Open the Block Designer via **Library → Design New Block… (`Ctrl+B`)**, or click **+** /
**Edit** on the **Blocks** palette tab.

### Drafting Tools (Left Vertical Rail)
- **Draw Seam (`S`):** Drag between grid snap dots to slice patches with straight seams. Toggle
  **Half-Step** for midpoint snaps or **Freehand** for improv lines.
- **Draw Curve (`C`):** Two-step intuitive Bezier curves: (1) drag from start point to end
  point, (2) move your mouse to bend the arc, and (3) click to commit (`Esc` or Right-Click
  cancels).
- **Stamp Sub-Unit (`U`):** Click any grid cell to stamp classic straight units (*Square, HST,
  QST, Flying Geese, Half Split*) or curved units (*Drunkard's Path, Orange Peel, Arch/
  Clamshell, Circle in Square*). Press **`R`** or **Right-Click** to rotate the stamp 90°.
- **Paint Slot (`P`):** Click or drag across patches to assign Color Slots `1`–`6` (keys
  **`1`–`6`** switch slots directly; each drag commits as a single Undo step). Click **Fabric
  / Color…** (or right-click any slot chip or click a row in **Slot Fabrics & Colors**) to
  preview any real Library Fabric (solid or print) or ideal Sketch Color live on the block and
  its `2×2`/`3×3` repeat preview.
- **Erase Seam (`E`):** Hover any straight seam or entire curved arc (highlighted red) and
  click to remove it cleanly.

### Rectangular & Polygon Blocks, Symmetry, Preview & Import
- Draft **square, rectangular, or polygon blocks** at their true proportions:
  - Choose **Shape** in the top bar: **Square / Rectangle**, **Hexagon**, **60° Triangle**, or
    **60° Diamond**.
  - For rectangular blocks, use the **Grid** preset menu (`4×4`, `2×1`, `4×2`, `3×4`, etc.) or
    independent **Grid (C × R)** spinboxes in **Block Details** (`1–12` × `1–12`). Built-in
    rectangular starters include **Flying Geese (2:1)**, **Brick Tile (2:1)**, and **Tall House
    (3:4)**.
  - For polygon blocks, Gracie Blue automatically displays an isometric/triangular/diamond snap
    lattice, unlocks **3-Way Rotate / 6-Way Kaleidoscope** (60° Triangle) and **6-Way Rotate /
    12-Way Kaleidoscope** (Hexagon) symmetry modes, and tessellates the **Live Quilt Repeat
    Preview** as a true honeycomb, alternating 60° triangle mosaic, or diamond lattice. Built-in
    polygon starters include **Hexagon Star (Hex)**, **Kaleidoscope Wedge (60° Tri)**, and
    **Tumbling Star (60° Dia)**.
- Choose symmetry modes in the top bar (**Mirror H**, **Mirror V**, **4-Way Mirror**, **4-Way
  Rotate**, **8-Way Octagonal**, or **3-/6-/12-Way** for polygon shapes) to mirror seams, curves,
  stamps, and slot painting automatically.
- Watch secondary quilt patterns emerge live in the right inspector's **Live Quilt Repeat
  Preview** (`2×2` or `3×3`, with **Alt. Rot** and **Brick** half-drop offset toggles).
- Filter the **Blocks** palette by **Rectangular Blocks** or **Polygon (Hex / 60°)** to jump
  right to non-square blocks.
- Set optional **Suggested (`W × H`)** and **Min Size (`W × H`)** (or click **Auto**) inside
  **Block Details** to record ruler-friendly finished sizes and preview the smallest finished
  patch dimension live. Modular grids automatically default to a block's suggested `W × H` and
  snap rotated rectangular blocks flush along their rotated footprint, while placing a block
  smaller than its minimum shows a gentle non-blocking advisory in the status bar and Yardage
  Estimator.
- Expand **Start From Existing Block** to modify any built-in block as a starting point, or
  expand **Import & Tracing** to import an **SVG** vector block or load a translucent tracing
  image.
- Use **Mouse Wheel** to zoom, **`Space+Drag`** to pan, **`Ctrl+0`** to fit, **`I` / `Alt+Click`**
  for Eyedropper, and **`H`** to toggle any tracing reference image. Both **Block Designer** and
  **FPP Designer** share dynamic `> 6` color slots and consistent **Save** / **Save As New** /
  **Save & Use/Place** buttons.
""",
    ),
    GuideSection(
        slug="fpp-studio",
        title="6. Foundation Paper Piecing (FPP) Studio",
        summary="Vector FPP drafting, Y-seam validation, photo tracing, and 1:1 mirrored PDFs.",
        body_markdown="""
## FPP Designer Workshop

Open the workshop via **Library → FPP Designer Workshop…** or click **+** / **Edit** in the
**FPP** palette tab.

### Drafting & Organizing Pieces
- **Split Line (`S`):** Drag a straight cut across one or more pieces (automatically snaps to
  existing vertices, edge midpoints, edges, and the optional snap grid).
- **Assign Section (`A`):** Click or drag across pieces to group them into sections **A–F**
  using the color-coded chips in the top bar (keys **`1`–`6`**).
- **Paint Fabric (`P`):** Click or drag across pieces to assign Color Slots `1`–`6`, any
  Library Fabric (via the searchable **Fabrics | Colors** picker), or an ideal Sketch Color
  (each drag is one Undo step), and click **Find Closest Fabric…** anytime to match a sketch
  color to a real fabric.
- **Merge Pieces (`E`):** Click two adjacent pieces to merge them across their shared seam.
- Toggle **Numbers** (`A1, A2…`) in the top bar, or use **Mouse Wheel** / **`Space+Drag`** /
  **`Ctrl+0`** to zoom and pan.

### Live Y-Seam Validator & Step-Through Sewing
- Gracie Blue runs an exact geometric straight-line peeling validator after every edit.
- A **green banner** confirms every section is 100% straight-line sewable with zero Y-seams. A
  **red warning** highlights any conflicting pieces so you can split them into a separate
  section.
- Click **Auto-Number** to recompute guaranteed valid sewing order (`1..N`), and check
  **Step-Through Sewing** to walk through the assembly order piece by piece.

### Unmodified Photo Tracing → Set & Crop
1. Expand **Reference Tracing Photo** in the right inspector and click **Load Photo…**.
2. Your photo loads unmodified at native aspect ratio in **Adjust Photo (`M`)** mode: drag to
   move, drag corners or scroll to scale, drag the top handle to rotate (`Shift` snaps 15°), or
   click **Fit / 100% / Flip H**.
3. Click **Set & Crop Photo** to lock and crop it cleanly to the FPP frame and start tracing
   with **Split Line (`S`)** (click **Re-Adjust Photo** anytime to unlock).

### Printing Mirrored FPP Packets
- Click **Export Mirrored FPP PDF…** inside the workshop (or **Pattern → Print & Pattern PDFs →
  Mirrored FPP Templates PDF…** for FPP layers on a quilt) to generate a complete packet:
  **Page 1 Colored Assembly Key**, **Step-by-Step Section Joining Guide**, and **1:1 Mirrored
  Tiled Section Sheets** with exact angled `1/4"` seam allowances and `1"` calibration squares.
- Press **`I` / `Alt+Click`** anytime to sample an FPP piece color or **`H`** to hide/show the
  tracing photo; save cleanly with **Save**, **Save As New**, or **Save & Place**.
""",
    ),
    GuideSection(
        slug="photo-to-quilt",
        title="7. Photo-to-Quilt & Photo-to-FPP Wizard",
        summary="Convert any photograph into a mosaic quilt or zero-Y-seam geometric FPP pattern.",
        body_markdown="""
## Photo-to-Quilt Wizard

Launch from **Pattern → Photo to Quilt / FPP Wizard…** to turn any photograph into a sewable
quilt pattern matched to your fabric library or personal stash.

### Tab 1: Photo-to-Mosaic Quilt
- Choose **Pixel Squares** or **Half-Square Triangles (HST)** (doubles diagonal edge detail!).
- Adjust grid columns/rows, finished cell size, maximum fabric count, **Dithering** (for
  smoother gradients), **Value-Weighted Matching**, or restrict colors to **My Personal Stash
  Only**.
- Preview the live side-by-side comparison and click **Create Mosaic Quilt** to open it
  directly on the main canvas with full yardage & cutting lists.

### Tab 2: Photo-to-FPP Pattern (Zero Y-Seam BSP)
- Choose between two geometric partitioning engines:
  - **Organic Shapes (No Grid — Auto-Angles):** Uses two-level angled Binary Space Partitioning
    (BSP) to cut your photo into custom odd-shaped geometric sections and numbered angular
    pieces that follow edges and contours — guaranteed 100% straight-line sewable with exact
    bottom-up tree-joining assembly steps!
  - **Regular Grid Sections:** Divides the image into an even grid of up to `8×8` (`64`)
    subsections (`A` through `BL`), each peeled with angled straight seams.
- Control **Target Subsections** (up to `64`), **Max Pieces / Section**, and a physical **Min
  Piece Size** (`0.35"`–`3.0"`) so no piece ever becomes too tiny to sew.
- Save directly to your FPP Library, place onto the quilt, open in FPP Designer for manual
  refinement, or export a ready-to-sew **Mirrored FPP PDF** immediately.
""",
    ),
    GuideSection(
        slug="fabrics-fussy-cut-harmony",
        title="8. Fabrics, Fussy Cutting & Color Harmony",
        summary="Palette browsing, swatch calibration, fussy cutting, colorways, and value checks.",
        body_markdown="""
## Palette Browser, Zoom & Fabric Library Studio
- **Blocks**, **FPP**, and **Fabrics** support **Instant Search**, **Category Filters**,
  **Sorting**, and a **Grid / List View** toggle in their headers.
- Adjust fabric swatch scale directly in the sidebar with the **Thumb** slider (`24–96 px`) or
  **`Ctrl+Scroll`** over the list.
- Open **Fabric Library Studio (`Ctrl+Shift+L`)** (via **Library → Fabrics & Swatches → Fabric
  Library Studio…** or the palette header button) for a full-window workspace with resizable Gallery
  tiles (`48–180 px`), a **Color & Value Map**, **Compare & 2×2 Block Audition** (with ΔE
  contrast), **Stash View**, **Cleanup & Tags** (duplicate finder + restore starter fabrics),
  persistent fabric deletion, and CSV/JSON export.
- Switch to the **Colors** tab next to **Fabrics** to sketch freely with curated artist hues
  or any custom **Color Wheel** swatch without cluttering your fabric library. Click **Find
  Closest Fabric…** or **Match Quilt…** (**Pattern → Color & Fabric Tools → Match Sketch
  Colors to Real Fabrics…**) to match ideal sketch colors to the closest real Library or
  Personal Stash fabrics via CIE L*a*b* color matching.
- Right-click any fabric swatch for quick stash actions, favorite toggling, deleting, **Find
  Closest Fabrics…**, or **Extract Matching Palette…**.

## Importing, Cropping & Ruler-Calibrating Swatches
- Use **Library → Fabrics & Swatches → Add Fabric Swatch…** (or paste with `Ctrl+V` / drag an
  image in) to crop with the interactive **8-handle Crop Box** (toggle **1:1 Square** lock or free
  aspect), level uneven phone lighting, and calibrate physical scale (`in` or `cm`).
- If your photo includes a quilting ruler beside the fabric, click **Auto-Detect Ruler** to detect
  tick spacing automatically, scale the swatch accurately, and **Crop Ruler Out** in one step.
- Inspect seams and motif size with the zoomable **`3×3` Tile Repeat Preview** (`0.5×–3.0×` via
  scroll wheel or `−`/`100%`/`+` buttons).
- Use **Batch Import Fabrics…** to import a folder of swatch images or a CSV/JSON solids color card.

## Fussy Cutting Patterned Fabrics
- **Right-Click** any patch, appliqué shape, or FPP piece while using **Recolor (`G`)** or
  **Select (`V`)** — or press **`Shift+F`** (**Pattern → Color & Fabric Tools → Fussy Cut
  Fabric Mode**) and **Left-Click** any patch.
- In the **Fussy Cut Window**:
  - Drag the fabric directly inside the exact patch cutout window to center a motif.
  - Rotate (`0°–360°` or quick `-90°/-45°/0°/+45°/+90°` buttons), scale (`Scroll`), or
    **Mirror Horizontally**.
  - Toggle the dashed **`1/4"` Seam Allowance** and **Center Crosshair** guides.
  - Apply to **This Patch Only**, **Same Patch in Matching Blocks (Layer)** (great for Economy
    Blocks or Stars), or **All Patches Using This Fabric (Layer)**.
  - Even on a solid fabric, click **Load Print Image for This Fabric…** right inside the dialog
    to mock up a patterned fussy cut on the spot.

## Colorways & Value Contrast Tools
- **Saved Colorways:** Open **Pattern → Color & Fabric Tools → Saved Colorways…** to save
  multiple fabric palettes on the same layout without duplicating your quilt, and press
  **Switch Next Colorway** to compare side-by-side.
- **Grayscale Value Check:** Click the bottom status bar's **Value Distribution Bar** (or
  **View → Guides & Overlays → Grayscale Value Check**) to inspect Light / Medium / Dark tonal
  balance in monochrome.
- **Hero Print Palette Extractor:** Select a patterned hero fabric and choose **Extract Palette
  from Hero Print…** to automatically extract dominant print colors and match coordinating
  library or stash solids.
""",
    ),
    GuideSection(
        slug="stash-yardage-cutting",
        title="9. Stash, Yardage & Sewing-Room Checklists",
        summary="Yardage estimates, WOF diagrams, Cutting Mat Checklist, Stash Planner & Spec.",
        body_markdown="""
## Yardage, WOF Cutting Diagrams & Cutting Mat Checklist
- Open **Pattern → Yardage & Cutting List…** to see exact piece counts, finished areas, cut
  sizes (rounded cleanly to `1/8"` increments with seam allowance), recommended yardage,
  backing, and binding calculations.
- Switch to the **WOF Cutting Diagrams** tab to inspect visual `42"` Width-of-Fabric strip
  packing layouts.
- Check off each cut strip in the interactive **Cutting Mat Checklist** as you cut at your mat
  — progress saves right inside your `.gracie` file and prints with fillable checkboxes in
  Pattern Summary PDFs.

## Personal Fabric Stash & Smart Stash Planner
- Open **Library → Personal Fabric Stash…** to track owned yardage, fat quarters, charm packs,
  jelly rolls, and remnants.
- The status bar's live **Stash Meter** shows how many quilt fabrics are covered by your stash.
- Use **Pattern → Planning & Calculators → Smart Stash Planner…** to check shortfalls, deduct
  cut yardage from stash when starting a project, or run **Auto-Color Quilt from Stash…** to
  propose value-matched colorways using fabrics you already own.
- Use **Pre-Cut Quilt Calculator…** to plan quilts around Charm Packs, Layer Cakes, Jelly
  Rolls, and Fat Quarter Bundles.

## Project Spec Card & Quilt Labels
- Open **File → Project Spec Card…** to record recipient, occasion, maker, batting, thread,
  care notes, and assembly notes — automatically included on Pattern Summary PDFs and formatted
  as a ready-to-stitch quilt label.
""",
    ),
    GuideSection(
        slug="saving-export-printing",
        title="10. Saving, Sharing & Printing",
        summary=".gracie projects, portable packages, block/FPP packs, PNG/SVG & PDF exports.",
        body_markdown="""
## Project Files & Autosave
- **Save (`Ctrl+S`) / Save As (`Ctrl+Shift+S`):** Saves your complete quilt (layers, blocks,
  fabrics, fussy cuts, colorways, spec card, and cutting checklist) in a `.gracie` project
  file.
- **Export Portable Quilt Package (`File → Export`):** Bundles every referenced custom fabric
  swatch image directly inside the archive so you can move projects between computers with zero
  broken image paths.
- **Autosave & Recovery:** Enabled by default under **Settings → Enable Autosave** so unsaved
  work can be recovered after an unexpected close.

## Sharing Block & FPP Packs
- Export and import reusable collections via **Library → Blocks → Export/Import Block Pack…**
  (`.gracieblock`) and **Library → FPP Patterns → Export/Import FPP Pack…** (`.graciefpp`).
- Pull custom blocks straight out of any saved `.gracie` file using **Library → Blocks → Import
  Blocks from Quilt…**.

## Exporting Images & Printable PDFs
- **PNG Image / Vector SVG (`File → Export`):** High-resolution artwork with optional grid
  lines and FPP numbers.
- **Pattern Summary PDF:** Full quilt diagram, Project Spec Card, fabric swatches, yardage
  table, WOF cutting diagrams, and printable cutting checkboxes.
- **Tiled 1:1 Template PDF:** True-to-scale multi-page Letter or A4 sheets with registration
  crop marks, page grid indices (`R1C1`), and a `1"` calibration check square (print at **100% /
  Actual Size**).
- **Mirrored FPP Templates PDF:** Assembly Key + Section Joining Guide + 1:1 mirrored
  paper-piecing sheets with exact angled `1/4"` seam allowances.
""",
    ),
)


def render_guide_markdown_document() -> str:
    """Render the complete User Guide as a standalone Markdown document."""
    lines: list[str] = [
        "# Gracie Blue — User Guide",
        "",
        "Welcome to the complete reference manual for **Gracie Blue**, a cross-platform quilt "
        "design studio.",
        "",
        "## Contents",
        "",
    ]
    for sec in USER_GUIDE_SECTIONS:
        lines.append(f"- [{sec.title}](#{sec.slug}) — {sec.summary}")
    lines.append("")
    for sec in USER_GUIDE_SECTIONS:
        lines.append(f'<a id="{sec.slug}"></a>')
        lines.append("")
        lines.append(f"# {sec.title}")
        lines.append("")
        lines.append(sec.body_markdown.strip())
        lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _markdown_to_themed_html(markdown_text: str, *, dark_mode: bool) -> str:
    """Convert simple User Guide markdown into crisp theme-styled HTML for QTextBrowser."""
    p = get_studio_palette("dark" if dark_mode else "light")
    code_bg = "#2E323B" if dark_mode else "#EEF2F7"
    code_fg = "#93C5FD" if dark_mode else "#1E40AF"
    h_accent = "#60A5FA" if dark_mode else "#1D4ED8"

    def _inline(text: str) -> str:
        s = escape(text)
        s = re.sub(
            r"`([^`]+)`",
            rf'<code style="background:{code_bg};color:{code_fg};padding:1px 4px;'
            r'border-radius:3px;">\1</code>',
            s,
        )
        s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"\*([^*]+)\*", r"<i>\1</i>", s)
        return s

    blocks: list[tuple[str, str]] = []
    for raw_line in markdown_text.strip().splitlines():
        line = raw_line.strip()
        if not line:
            blocks.append(("blank", ""))
        elif line.startswith("### "):
            blocks.append(("h3", line[4:]))
        elif line.startswith("## "):
            blocks.append(("h2", line[3:]))
        elif line.startswith("- "):
            blocks.append(("ul", line[2:]))
        elif re.match(r"^\d+\.\s+", line):
            blocks.append(("ol", re.sub(r"^\d+\.\s+", "", line)))
        elif blocks and blocks[-1][0] in ("p", "ul", "ol"):
            kind, prev = blocks[-1]
            blocks[-1] = (kind, f"{prev} {line}")
        else:
            blocks.append(("p", line))

    out: list[str] = []
    in_ul = False
    in_ol = False

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    for kind, text in blocks:
        if kind == "blank":
            _close_lists()
        elif kind == "h3":
            _close_lists()
            out.append(
                f'<h3 style="color:{p.text_primary};margin-top:14px;margin-bottom:4px;">'
                f"{_inline(text)}</h3>"
            )
        elif kind == "h2":
            _close_lists()
            out.append(
                f'<h2 style="color:{h_accent};margin-top:4px;margin-bottom:8px;'
                f'border-bottom:1px solid {p.border};padding-bottom:4px;">'
                f"{_inline(text)}</h2>"
            )
        elif kind == "ul":
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append('<ul style="margin-top:4px;margin-bottom:8px;">')
                in_ul = True
            out.append(f'<li style="margin-bottom:4px;">{_inline(text)}</li>')
        elif kind == "ol":
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append('<ol style="margin-top:4px;margin-bottom:8px;">')
                in_ol = True
            out.append(f'<li style="margin-bottom:4px;">{_inline(text)}</li>')
        else:
            _close_lists()
            out.append(f'<p style="margin-top:4px;margin-bottom:8px;">{_inline(text)}</p>')

    _close_lists()
    return (
        f'<div style="color:{p.text_primary};font-size:13px;line-height:1.5;">'
        + "".join(out)
        + "</div>"
    )


class UserGuideDialog(QDialog):
    """Built-in searchable User Guide dialog accessible from Help -> User Guide (F1)."""

    def __init__(
        self,
        *,
        dark_mode: bool = False,
        on_open_shortcuts: object | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Gracie Blue — User Guide")
        self.resize(900, 620)
        self._dark_mode = bool(dark_mode)
        self._on_open_shortcuts = on_open_shortcuts
        self._visible_sections: list[GuideSection] = list(USER_GUIDE_SECTIONS)
        palette = get_studio_palette("dark" if self._dark_mode else "light")

        # Left navigation pane
        nav_pane = QWidget()
        nav_pane.setMinimumWidth(260)
        nav_pane.setMaximumWidth(330)
        nav_layout = QVBoxLayout(nav_pane)
        nav_layout.setContentsMargins(10, 10, 6, 10)
        nav_layout.setSpacing(6)

        nav_title = QLabel("Contents")
        nav_title.setStyleSheet("font-weight: 600; font-size: 13px;")
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search guide (e.g. fussy cut, FPP, border)…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_search)

        self.topic_list = QListWidget()
        self.topic_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.topic_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.topic_list.setSpacing(2)
        self.topic_list.currentRowChanged.connect(self._on_topic_changed)

        nav_layout.addWidget(nav_title)
        nav_layout.addWidget(self.search_edit)
        nav_layout.addWidget(self.topic_list, 1)

        # Right content viewer
        content_pane = QWidget()
        content_layout = QVBoxLayout(content_pane)
        content_layout.setContentsMargins(6, 10, 10, 10)
        content_layout.setSpacing(6)

        self.viewer = QTextBrowser()
        self.viewer.setOpenExternalLinks(False)
        self.viewer.setStyleSheet(
            f"QTextBrowser {{ background-color: {palette.surface_bg}; "
            f"color: {palette.text_primary}; border: 1px solid {palette.border}; "
            f"border-radius: 5px; padding: 12px 16px; }}"
        )
        content_layout.addWidget(self.viewer, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(nav_pane)
        splitter.addWidget(content_pane)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([285, 615])

        # Bottom navigation & footer bar
        footer = QWidget()
        footer.setObjectName("guide_footer")
        footer.setStyleSheet(
            f"QWidget#guide_footer {{ background-color: {palette.surface_bg}; "
            f"border-top: 1px solid {palette.border}; }}"
        )
        footer_row = QHBoxLayout(footer)
        footer_row.setContentsMargins(12, 8, 12, 8)
        footer_row.setSpacing(6)

        self.prev_btn = QPushButton("← Previous Topic")
        self.prev_btn.clicked.connect(self._on_prev_topic)
        self.next_btn = QPushButton("Next Topic →")
        self.next_btn.clicked.connect(self._on_next_topic)
        self.shortcuts_btn = QPushButton("Keyboard Shortcuts…")
        self.shortcuts_btn.setToolTip("Open the searchable Keyboard Shortcuts cheat-sheet")
        self.shortcuts_btn.clicked.connect(self._on_shortcuts_clicked)
        self.close_btn = QPushButton("Close")
        self.close_btn.setDefault(True)
        self.close_btn.clicked.connect(self.accept)

        footer_row.addWidget(self.prev_btn)
        footer_row.addWidget(self.next_btn)
        footer_row.addStretch(1)
        if callable(self._on_open_shortcuts):
            footer_row.addWidget(self.shortcuts_btn)
        footer_row.addWidget(self.close_btn)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(splitter, 1)
        root.addWidget(footer)

        self._apply_search("")

    def _apply_search(self, query_text: str) -> None:
        q = query_text.strip().lower()
        prev_slug = (
            self._visible_sections[self.topic_list.currentRow()].slug
            if 0 <= self.topic_list.currentRow() < len(self._visible_sections)
            else None
        )
        self._visible_sections = [
            sec
            for sec in USER_GUIDE_SECTIONS
            if not q
            or q in sec.title.lower()
            or q in sec.summary.lower()
            or q in sec.body_markdown.lower()
        ]

        self.topic_list.blockSignals(True)
        self.topic_list.clear()
        sel_row = 0
        for idx, sec in enumerate(self._visible_sections):
            item = QListWidgetItem(sec.title)
            item.setToolTip(sec.summary)
            self.topic_list.addItem(item)
            if prev_slug is not None and sec.slug == prev_slug:
                sel_row = idx
        self.topic_list.blockSignals(False)

        if self._visible_sections:
            self.topic_list.setCurrentRow(sel_row)
            self._on_topic_changed(sel_row)
        else:
            p = get_studio_palette("dark" if self._dark_mode else "light")
            self.viewer.setHtml(
                f'<p style="color:{p.text_secondary};padding:12px;">'
                f'No User Guide topics matched "<b>{escape(query_text)}</b>".</p>'
            )
            self.prev_btn.setEnabled(False)
            self.next_btn.setEnabled(False)

    def _on_topic_changed(self, row: int) -> None:
        if not (0 <= row < len(self._visible_sections)):
            self.prev_btn.setEnabled(False)
            self.next_btn.setEnabled(False)
            return
        sec = self._visible_sections[row]
        self.viewer.setHtml(
            _markdown_to_themed_html(sec.body_markdown, dark_mode=self._dark_mode)
        )
        self.prev_btn.setEnabled(row > 0)
        self.next_btn.setEnabled(row < len(self._visible_sections) - 1)

    def _on_prev_topic(self) -> None:
        row = self.topic_list.currentRow()
        if row > 0:
            self.topic_list.setCurrentRow(row - 1)

    def _on_next_topic(self) -> None:
        row = self.topic_list.currentRow()
        if row + 1 < self.topic_list.count():
            self.topic_list.setCurrentRow(row + 1)

    def _on_shortcuts_clicked(self) -> None:
        if callable(self._on_open_shortcuts):
            self._on_open_shortcuts()


class AboutGracieBlueDialog(QDialog):
    """Clean About dialog accessible from Help -> About Gracie Blue."""

    def __init__(self, *, dark_mode: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("About Gracie Blue")
        self.setFixedWidth(480)
        palette = get_studio_palette("dark" if dark_mode else "light")

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 16)
        root.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(16)
        photo_path = _resolve_gracie_photo_path()
        portrait = (
            _build_rounded_portrait(photo_path, target_w=110, target_h=150, radius=10.0)
            if photo_path is not None
            else None
        )
        if portrait is not None:
            pic = QLabel()
            pic.setPixmap(portrait)
            pic.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            top.addWidget(pic)

        info = QVBoxLayout()
        info.setSpacing(6)
        title = QLabel("Gracie Blue")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        sub = QLabel("Quilt Design Studio  •  Version 0.1.0")
        sub.setStyleSheet(f"color: {palette.text_secondary}; font-weight: 600;")
        desc = QLabel(
            "A cross-platform quilt design studio for traditional, modern, curved, "
            "appliqué, and Foundation Paper Pieced (FPP) quilts — with exact yardage, "
            "stash planning, fussy cutting, photo conversion, and 1:1 printable templates."
        )
        desc.setWordWrap(True)
        tech = QLabel(
            "Gracie Blue Project  •  GNU GPLv3 (GPL-3.0-or-later)\n"
            "Contact: graciebluequiltstudio@proton.me\n"
            "Built with Python 3 • PySide6 (LGPLv3) • Pillow • SQLite"
        )
        tech.setStyleSheet(f"color: {palette.text_secondary}; font-size: 11px;")

        info.addWidget(title)
        info.addWidget(sub)
        info.addSpacing(4)
        info.addWidget(desc)
        info.addStretch(1)
        info.addWidget(tech)
        top.addLayout(info, 1)
        root.addLayout(top)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        ok_btn = QPushButton("Close")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(ok_btn)
        root.addLayout(btn_row)
