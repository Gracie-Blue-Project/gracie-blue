# Gracie Blue — Design & Architecture Brief

## Vision
**Gracie Blue** is a Linux-native quilt design application inspired by Adobe Illustrator's layer/vector workflow, tailored specifically to quilting (precision geometry, reusable block libraries, fabric swatches, borders, yardage math, and printable templates).

## Tech Stack & Environment
- **OS:** Linux (CachyOS / Arch)
- **Language:** Python 3.13 (managed via `uv`)
- **GUI & 2D Canvas:** PySide6 (`QGraphicsScene` / `QGraphicsView`)
- **Imaging:** Pillow (fabric swatch loading/tiling)
- **Storage:** SQLite (`sqlite3`) for central asset library + JSON `.gracie` files for individual quilt projects
- **Tooling:** `pytest`, `ruff`, `pyproject.toml`, `.vscode/` launch & settings configs

---

## Core Architectural Concepts

### 1. Hybrid Storage Model
1. **Central Library (`~/.local/share/gracie-blue/library.db` — SQLite):**
   Stores universal assets shared across projects: Fabric Stash, Block Templates, and (later) Grid Presets and Tags.
2. **Standalone Quilt Document (`*.gracie` — JSON, later optionally ZIP with embedded swatches):**
   Each quilt is a self-contained file. When a fabric or block from `library.db` is used in a quilt, its definition is **snapshotted into the `.gracie` file** along with its `source_library_id`. This guarantees old quilts never break if the library changes.

### 2. Illustrator-Style Layer Stack
A quilt document consists of canvas dimensions (stored internally in **inches**; displayable as inches or mm) and an ordered list of polymorphic **Layers** (`id`, `name`, `type`, `visible`, `locked`, `opacity`, plus type-specific payload):

- **`grid`** *(Milestone 2+)* — A tessellated grid powered by a pluggable `GridGeometry` interface:
  - `cell_polygon(cell_key) -> list[tuple[float, float]]` (in quilt inches)
  - `cell_at_point(x, y) -> str | None`
  - `all_cell_keys() -> list[str]`
  - **Block Grids (`square`, `on_point`):** True square cells supporting multi-patch block placement, rotation, flipping, sashing (`square`), and 4-scope recoloring.
  - **Fabric-First Tessellation Grids (`hex`, `diamond`, `triangle`, `wedding_ring`):** Non-square tessellations focused on direct fabric painting (click or click-and-drag across cells with single-step Undo, empty-cell hover/paint, adaptive Fabric Paint tool options, and region-level `Block`/`Region` recoloring for Double Wedding Ring centers, cornerstones, melons, and arcs), stored internally as clean `Solid Square` fills for 100% compatibility with `.gracie` files, yardage math, and exports.
- **`border`** *(Milestone 5)* — A frame layer wrapping around an inner rectangle (typically the quilt body or previous border layers). Supports:
  - **Independent edge widths:** `top_in`, `right_in`, `bottom_in`, `left_in` (usually linked/equal in the UI, but allows asymmetric borders).
  - **Corner styles:** `butt` (straight-sewn strips), `mitered` (45° angled corners), or `cornerstone` (distinct corner squares using a fabric or block).
  - **Fill modes:** `solid` strips first, expanding to `pieced` borders (repeating block or strip units along each edge, e.g., piano keys or checkerboard).
  - Multiple `border` layers can be stacked, hidden, reordered, and recolored like any other layer, and automatically feed into yardage calculations.
- **`freeform`** *(Milestone 6)* — Freely placed vector polygons/paths (appliqué, improv, floating blocks) with `(x, y, scale, rotation)`.
- **`reference`** *(Milestone 6)* — Locked background photo/sketch with adjustable opacity for tracing.
- **`fpp`** *(Milestone 7)* — Foundation Paper Piecing sections with piece sewing order and seam-allowance template export.

### 3. Normalized Block Geometry & Color Slots
- Patches inside a block store coordinates normalized to `[0.0, 1.0]` (e.g., an HST is `[[0, 0], [1, 0], [0, 1]]`) so blocks scale cleanly to any cell size or shape.
- Block templates assign each patch an integer `color_slot` (`1, 2, 3...`), *not* a hardcoded fabric.

### 4. Four-Scope Recoloring System
Each patch resolves its fabric in order:
1. Explicit per-patch override (`patch_overrides[patch_index]`)
2. Cell's slot assignment (`slot_fabrics[color_slot]`)
3. Default fallback swatch

The Paint Bucket / Recolor tool supports toggling between **4 scopes**:
1. **`patch`** — Recolors only the clicked patch/strip (sets a local override).
2. **`block`** — Recolors all patches sharing that `color_slot` inside the clicked block instance (clears matching patch overrides in that cell).
3. **`layer`** — Swaps `old_fabric_id -> new_fabric_id` across every item on the active layer (works on `grid`, `border`, and `freeform` layers).
4. **`all_layers`** — Global Swatch swap of `old_fabric_id -> new_fabric_id` across all layers in the quilt.

### 5. Block Designer & Import Architecture *(Milestone 4)*
Custom blocks share the same normalized `[0.0, 1.0]` `Patch` + `color_slot` representation as built-in blocks and save directly into `library.db`. Complementary authoring and import workflows cover traditional piecing, quick composition, and external vector patterns:
1. **Snap-Grid Seam Drawing (Planar Patch Splitting):** Draw straight seam lines on a configurable snap grid (`2×2` through `8×8`, plus midpoint snaps). Line intersections automatically split the unit square into gap-free, non-overlapping `Patch` polygons (and erasing a seam merges adjacent patches).
2. **Sub-Unit Stamping & Live Symmetry:** Stamp common quilting sub-units (Square, HST, QST, Flying Geese) into sub-grid cells, with optional **4-way rotational** and **mirror symmetry** modes so drawing one quadrant builds stars (Sawtooth Star, Ohio Star, Churn Dash) in seconds.
3. **Save Canvas Selection as Block:** Select any rectangular region of cells (e.g., `2×2` or `3×3`) on the main quilt canvas and normalize their placed/rotated patches into a new reusable `[0.0, 1.0]` block template (remapping distinct fabrics to `color_slot` `1, 2, 3...`).
4. **Block Design Import & Export:**
   - **SVG Import (`*.svg`):** Parse closed `<polygon>`, `<rect>`, `<polyline>`, and `<path>` shapes from Inkscape/Illustrator/web block patterns, normalize coordinates to `[0.0, 1.0]`, and automatically group distinct fill colors into `color_slot`s (`1, 2, 3...`) with an interactive preview before saving to `library.db`.
   - **Native Block Packs (`*.gracieblock` / JSON) & Quilt Extraction:** Export/import shareable single blocks or multi-block packs, and import custom blocks embedded in any `.gracie` quilt file directly into `library.db`.
5. **Color Slot Painting & Live Preview:** Assign integer `color_slot`s directly on patches with live tiling preview (seeing how the block repeats in a `2×2` or `3×3` mini-grid before saving to `library.db`). *(Raster photo/diagram tracing joins in Milestone 6.)*

### 6. Managed Swatch Ingestion & High-Volume Library Architecture *(Milestone 9)*
To prevent broken external file links, inconsistent print scaling, and UI sluggishness when a user builds a library of thousands of fabrics (e.g., full Kona/Moda Bella color cards + personal prints):
1. **Managed Swatch Store (`~/.local/share/gracie-blue/swatches/`):** Imported images are never referenced in-place from temporary folders like `~/Downloads`. Instead, the importer normalizes and stores two standardized derivatives keyed by SHA-256 content hash (automatic deduplication):
   - **Canvas Tile (`tiles/<hash>.webp` or `.png`):** Square/cropped RGB image normalized to a capped resolution (e.g., max `1024 px` along the longest edge, ~100–150 DPI at typical swatch scales) for smooth `QBrush` tiling without bloating RAM.
   - **Palette Thumbnail (`thumbs/<hash>.webp`):** Pre-rendered `128×128` square icon for instant library scrolling.
2. **Physical Scale Calibration & Swatch Standards:**
   - **Explicit Real-World Scale (`swatch_scale_in`):** Swatch import provides an interactive **Crop + Scale Calibration** workflow — either entering known vendor tile dimensions (e.g., `4" × 4"` or `6" × 6"`) or drawing a calibration line across a ruler/known motif in a photo (`px_per_inch -> swatch_scale_in`).
   - **Image Cleanup & Tile Check:** Optional crop-to-square, auto white-balance/lighting evening for phone photos, live `3×3` repeat preview to spot tiling seams, and automatic extraction of `color_hex`, perceptual **Color Value (`0–100` luminance)**, and **Hue (`0–360°`)** for sorting.
   - **Portable `.gracie` Packaging:** Optional `.gracie` ZIP bundle mode embedding referenced managed tiles so quilts stay visually identical when shared across machines.
3. **High-Volume Library Performance (1,000–10,000+ Fabrics):**
   - **SQLite Indexing & FTS5:** Indexed columns (`manufacturer`, `collection`, `color_hue`, `color_value`, `is_favorite`, `swatch_hash`) plus an **FTS5 virtual table** for sub-10ms search across names, manufacturers, collections, notes, and tags.
   - **Virtualized Qt Model/View:** Migrate the fabric palette from eager `QListWidget` items to `QAbstractListModel` + `QListView` (icon grid & compact list modes) backed by a bounded **LRU Pixmap Cache** and asynchronous thumbnail loader (`QThreadPool`) so scrolling 5,000+ swatches stays fluid and memory-bounded.

### 7. Personal Fabric Stash Architecture *(Milestone 10)*
A user's physical fabric inventory lives strictly in `library.db` — completely independent of individual `.gracie` quilt save files — so yardage on hand is shared across all projects while `.gracie` files remain clean, shareable snapshots:
- **Multi-Cut Inventory per Fabric:** A single `fabrics` entry can have multiple physical cuts in `stash_items`:
  - **Yardage Cuts:** Width of fabric (`width_in`, e.g., `42"`, `44"`, `108"` wideback) + length (`length_yd` / `length_in`).
  - **Pre-Cuts & Remnants:** Quick presets (`Fat Quarter 18"×22"`, `Fat Eighth 9"×22"`, `Half Yard`, `Jelly Roll`, `Charm Pack`) or custom rectangular remnants (`width_in × length_in`) with quantity, storage location/bin, and pre-washed status.
- **Yardage Estimator ↔ Stash Cross-Check:** Matching quilt fabrics back to `library.db` via `source_library_id` lets the Yardage Estimator compare **Required vs. On Hand vs. Shortfall**, generate a **Shopping List** of only missing yardage, and optionally record a reversible **Stash Deduction** (`stash_transactions`) when cutting a project.

---

## Central Library Schema (`library.db`)

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE fabrics (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    manufacturer        TEXT,
    color_hex           TEXT NOT NULL DEFAULT '#CCCCCC',
    image_path          TEXT,
    swatch_scale_in     REAL NOT NULL DEFAULT 4.0,
    width_in            REAL NOT NULL DEFAULT 42.0,
    notes               TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE blocks (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    geometry_family     TEXT NOT NULL DEFAULT 'square', -- 'square', 'hex', 'diamond', 'triangle'
    grid_cols           INTEGER NOT NULL DEFAULT 3,
    grid_rows           INTEGER NOT NULL DEFAULT 3,
    is_builtin          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE block_patches (
    id                  INTEGER PRIMARY KEY,
    block_id            INTEGER NOT NULL REFERENCES blocks(id) ON DELETE CASCADE,
    patch_index         INTEGER NOT NULL,
    shape_type          TEXT NOT NULL DEFAULT 'polygon',
    points_json         TEXT NOT NULL, -- e.g. "[[0,0],[1,0],[0,1]]"
    color_slot          INTEGER NOT NULL DEFAULT 1,
    UNIQUE (block_id, patch_index)
);
```

### Planned Phase 2 Schema Extensions *(Milestones 9–10)*
Applied via versioned SQLite migrations (`PRAGMA user_version`) so existing `library.db` files upgrade seamlessly:
- **`fabrics` extensions:** `collection TEXT`, `fabric_type TEXT DEFAULT 'solid'` (`solid` / `print` / `batik` / `blender` / `wideback`), `swatch_hash TEXT`, `thumb_path TEXT`, `color_hue REAL`, `color_value REAL`, `is_favorite INTEGER DEFAULT 0`, plus `tags` / `fabric_tags` tables and a `fabrics_fts` FTS5 search index.
- **`stash_items` table:** `id`, `fabric_id REFERENCES fabrics(id) ON DELETE CASCADE`, `cut_kind` (`yardage` / `fat_quarter` / `fat_eighth` / `remnant` / `precut`), `width_in REAL`, `length_in REAL`, `quantity INTEGER DEFAULT 1`, `location TEXT`, `prewashed INTEGER DEFAULT 0`, `notes TEXT`, `updated_at TEXT`.
- **`stash_transactions` table:** `id`, `stash_item_id`, `fabric_id`, `delta_length_in REAL`, `project_name TEXT`, `reason TEXT` (`added` / `project_cut` / `adjustment` / `reverted`), `created_at TEXT`.

---

## Standalone Quilt File Format (`*.gracie` JSON)

```json
{
  "schema_version": 1,
  "quilt": {
    "name": "Gracie's First Quilt",
    "display_units": "in",
    "width_in": 56.0,
    "height_in": 56.0,
    "seam_allowance_in": 0.25
  },
  "fabrics": {
    "fab_1": {
      "source_library_id": 1,
      "name": "Kona Indigo",
      "color_hex": "#2B4C7E",
      "image_path": null,
      "swatch_scale_in": 4.0,
      "width_in": 42.0
    },
    "fab_2": {
      "source_library_id": 2,
      "name": "Kona Snow",
      "color_hex": "#F7F7F4",
      "image_path": null,
      "swatch_scale_in": 4.0,
      "width_in": 42.0
    },
    "fab_3": {
      "source_library_id": 3,
      "name": "Kona Ochre",
      "color_hex": "#C88A2B",
      "image_path": null,
      "swatch_scale_in": 4.0,
      "width_in": 42.0
    }
  },
  "blocks": {
    "blk_hst": {
      "source_library_id": 2,
      "name": "Half-Square Triangle",
      "geometry_family": "square",
      "patches": [
        { "patch_index": 0, "shape_type": "polygon", "points": [[0,0],[1,0],[0,1]], "color_slot": 1 },
        { "patch_index": 1, "shape_type": "polygon", "points": [[1,0],[1,1],[0,1]], "color_slot": 2 }
      ]
    }
  },
  "layers": [
    {
      "id": "layer_1",
      "name": "Main Grid",
      "type": "grid",
      "visible": true,
      "locked": false,
      "opacity": 1.0,
      "grid_spec": {
        "grid_type": "square",
        "cols": 4,
        "rows": 4,
        "cell_width_in": 12.0,
        "cell_height_in": 12.0,
        "origin_x_in": 4.0,
        "origin_y_in": 4.0
      },
      "cells": {
        "0,0": {
          "block_key": "blk_hst",
          "rotation_deg": 0,
          "flip_h": false,
          "flip_v": false,
          "slot_fabrics": { "1": "fab_1", "2": "fab_2" },
          "patch_overrides": {}
        }
      }
    },
    {
      "id": "layer_2",
      "name": "Outer Border",
      "type": "border",
      "visible": true,
      "locked": false,
      "opacity": 1.0,
      "border_spec": {
        "inner_bounds_in": { "x": 4.0, "y": 4.0, "width": 48.0, "height": 48.0 },
        "widths_in": { "top": 4.0, "right": 4.0, "bottom": 4.0, "left": 4.0 },
        "corner_style": "cornerstone",
        "fill_mode": "solid",
        "edge_fabrics": {
          "top": "fab_1",
          "right": "fab_1",
          "bottom": "fab_1",
          "left": "fab_1"
        },
        "cornerstone_fabrics": {
          "top_left": "fab_3",
          "top_right": "fab_3",
          "bottom_right": "fab_3",
          "bottom_left": "fab_3"
        }
      }
    }
  ]
}
```

---

## Development Milestones

1. **Milestone 1 — Core Data Layer & Tests (No GUI yet) *(Done)*:**
   - Python dataclasses for `Fabric`, `Patch`, `Block`, `Layer`, `GridLayer`, `BorderLayer`, `QuiltDocument`.
   - `GridGeometry` base protocol + `SquareGrid` implementation.
   - SQLite `LibraryRepository` (`library.db`) with built-in starter fabrics and blocks (Solid Square, HST, QST, Nine-Patch).
   - `.gracie` JSON save/load + 4-scope recoloring logic (`patch`, `block`, `layer`, `all_layers`) fully covered by `pytest`.
2. **Milestone 2 — Interactive Quilt Canvas (v0.1 GUI) *(Done)*:**
   - `QGraphicsView` canvas with smooth zoom/pan, rendering a `SquareGrid` layer.
   - Sidebar palette for picking blocks and fabrics; click cells to place/rotate blocks and recolor them.
   - File → New / Open / Save `.gracie`.
3. **Milestone 3 — Layers Panel, Full Recolor Scopes & Fabric Swatches *(Done)*:**
   - Illustrator-style Layers panel (add, rename, reorder, hide/show, lock, opacity).
   - Toolbar toggle for `Patch / Block / Layer / All Layers` recolor scopes.
   - Tiled fabric image textures clipped to patch polygons (`QBrush` + transform).
4. **Milestone 4 — Block Designer & Custom Block Library *(Done)*:**
   - Dedicated Block Editor workspace/dialog with configurable snap grid (`2×2` to `8×8` + half-step snaps).
   - Planar seam-line drawing & erasing (automatically splits/merges gap-free `[0.0, 1.0]` patch polygons), sub-unit stamping (Square, HST, QST, Flying Geese), and optional 4-way/mirror symmetry toggles.
   - Color slot assignment (`1, 2, 3...`), live `2×2` repeat preview, undo/redo, and Save / Duplicate / Edit / Delete directly in `library.db`.
   - "Save Selection as Block" on the main quilt canvas to turn any `2×2` or `3×3` arrangement of cells into a reusable block template.
   - **Block Import & Export:** Import vector blocks from **SVG (`*.svg`)** (auto-normalized to `[0.0, 1.0]` with fill colors clustered into `color_slot`s), import/export shareable **`.gracieblock` JSON packs**, and extract custom blocks from existing `.gracie` quilt files into `library.db`.
5. **Milestone 5 — Border Layers & Custom Grids *(Done)*:**
   - Interactive `border` layers: solid strips, `butt` / `mitered` / `cornerstone` corners, stackable multiple borders, and pieced borders.
   - Additional `GridGeometry` implementations: `OnPointGrid`, `HexGrid`, `DiamondGrid`, `TriangleGrid`.
6. **Milestone 6 — Freeform Layers & Reference Tracing *(Done)*:**
   - `freeform` vector layer (appliqué shapes & floating blocks) + `reference` image tracing layer (also usable as a tracing underlay inside the Block Designer for improv/appliqué blocks).
7. **Milestone 7 — FPP, Yardage Math & Print/Export *(Done)*:**
   - `fpp` layer with sewing-order numbering and mirrored seam-allowance templates.
   - Fabric yardage & cutting estimator across all grid, border, freeform, and FPP layers (accounting for WOF, seam allowance, backing, and binding).
   - Export to PNG, SVG, and 1:1 tiled printable PDF (both full-quilt patterns and mirrored FPP sheets).

### Phase 2 — Refinement, Swatch Standards, Personal Stash & Studio Polish

8. **Milestone 8 — Core Editing QoL & Quilter's Canvas Aids *(Done)*:**
   - **Global Undo / Redo Stack (`Ctrl+Z` / `Ctrl+Shift+Z`):** Full command/snapshot history across block placement, rotation/flip, 4-scope recoloring, layer operations, border/grid property changes, and freeform transforms.
   - **Eyedropper Tool (`I`) & `Alt+Click` Quick-Sample:** Sample any fabric (and optionally block) directly from the canvas into the active palette selection.
   - **Value Check & Finished-Look Toggles:** One-click **Grayscale / Value Preview** (to inspect light/medium/dark contrast like a B&W phone check) and **Hide Seam Lines** toggle for soft finished-quilt visualization.
   - **Canvas Rulers & Display Units (`in` / `mm`):** Edge rulers synchronized with canvas pan/zoom and live `in` ↔ `mm` / `cm` display unit switching across rulers, status bar, and Properties pane.
   - **Layout & Productivity Helpers:** 4-way quilt symmetry painting mode, cell Copy/Paste (`Ctrl+C`/`Ctrl+V`), Scrappy Randomize fill from selected fabrics, Recent Files menu, and periodic Auto-Save / Crash Recovery.
9. **Milestone 9 — Swatch Import Standards & High-Volume Library Optimization *(Done)*:**
   - **Standardized Swatch Ingestion Pipeline:** Convert imported images into managed, SHA-256 deduplicated normalized canvas tiles + `128×128` thumbnails under `~/.local/share/gracie-blue/swatches/`.
   - **Interactive Scale Calibration & Tile Preview Dialog:** Crop-to-square, physical scale ruler calibration (set inches across a drawn segment or enter vendor swatch dimensions), optional lighting/white-balance leveling, live `3×3` seamless-tile preview, and auto-computed `color_hex`, hue, and perceptual value.
   - **Batch Import & Solids Cards:** Folder batch import (shared manufacturer, collection, WOF, and scale) and CSV/JSON solid palette importer (e.g., Kona / Moda Bella color cards).
   - **High-Volume Library Performance (5,000+ Fabrics):** SQLite migrations with indexes + FTS5 full-text search, `tags` & `collections`, virtualized `QAbstractListModel` + `QListView` palette with bounded LRU thumbnail cache and background async loading (`QThreadPool`), plus fast filtering (manufacturer, collection, tags, solids/prints, favorites, "Used in This Quilt") and sorting (Name, Hue, Value).
   - **Portable Project Packaging:** Optional `.gracie` ZIP archive export/open bundling referenced managed swatches for sharing quilts across machines.
   - **History Palette:** Optional dockable History panel (tabbable alongside Layers/Properties and toggleable via **View → Panels**) listing labeled edit states with click-to-jump navigation across the Undo/Redo stack.
10. **Milestone 10 — Personal Fabric Stash & Inventory Manager *(Done)*:**
    - **Independent Library-Scoped Stash (`stash_items` in `library.db`):** Track owned yardage (`width_in` WOF × `length_yd`), widebacks, pre-cuts (`Fat Quarter`, `Fat Eighth`, `Half Yard`, `Jelly Roll`, `Charm Pack`), and custom remnants independently of `.gracie` quilt files.
    - **Dedicated Stash Manager View / Dialog:** Quick-add/edit cuts, storage bin/location notes, pre-washed flag, total stash yardage summary, and quick inline stash badges in the Fabric Palette.
    - **Design-From-Stash Mode:** One-click `"In My Stash"` palette filter to design projects using only fabrics already on the shelf.
    - **Yardage Estimator ↔ Stash Cross-Check & Shopping List:** Side-by-side **Needed vs. On Hand vs. Shortfall** columns in `YardageDialog`, status indicators (`Sufficient` / `Short` / `Not Owned`), exportable **Shopping List** (shortfalls only), and one-click reversible **"Deduct from Stash"** transaction logging when cutting a quilt.
11. **Milestone 11 — Cohesive Studio UI / UX Polish Pass *(Done)*:**
    - **Unified Theme & Visual Design System:** Custom Light Studio and Dark Studio QSS themes with neutral color-accurate canvas surround, consistent spacing/typography, cohesive vector icon set, and polished dock/toolbar chrome.
    - **Streamlined Layer & Inspector Ergonomics:** Consolidate the Layers panel's `+ Grid / + Border / + Freeform / + Ref / + FPP` buttons into a clean `+ Add Layer ▾` menu + compact action bar, add subtle active-layer visual cues, and refine Properties panel grouping with collapsible sections.
    - **Persistent Workspaces & Start Screen:** Persist window/dock/toolbar geometry, theme, and preferences via `QSettings`; add Workspace Presets (`Design`, `Color & Value`, `Canvas Focus` via `Tab`) and a Start Screen with standard quilt size presets (`Baby`, `Crib`, `Throw`, `Twin`, `Queen`, `King`) + Recent Projects.
    - **Discoverability & Polish:** Interactive keyboard shortcut cheat-sheet (`?`), canvas zoom slider in status bar, alignment snap guides for freeform/FPP items, and clean empty-state prompts.
12. **Milestone 12 — Quilter's Workflow Extras *(Done)*:**
    - **Saved Colorway Variations:** Store and A/B-toggle multiple fabric colorways inside a single `.gracie` project without duplicating layout geometry.
    - **Grid Sashing & Alternating Layouts:** Built-in horizontal/vertical sashing strips + cornerstones on `GridLayer`, plus one-click checkerboard A/B alternating block placement.
    - **Visual WOF Cutting Diagrams & Pattern Sheet PDF:** Upgrade the Yardage Estimator with visual WOF strip-cutting layout diagrams and a printable **Pattern Summary & Cutting Guide PDF** (quilt overview, fabric legend, cutting diagrams, and yardage table).
    - **Quilting / Stitching Preview Overlay:** Non-destructive quilting-line overlay (straight matchstick, diagonal crosshatch, echo, stipple) with adjustable thread color & spacing to preview how quilting texture interacts with piecing.

### Phase 3 — Iconography Polish, Smart Stash Workflows & Creative Quilting Tools

13. **Milestone 13 — Icon-First Studio UI, Tooltips & Label Polish *(Done)*:**
    - **Unified Vector Icon Set:** Replace verbose/clipped text buttons across Palette, Layers (crisp custom up/down layer arrows), Properties, Tool Options, and Dialogs with cohesive theme-aware vector icons.
    - **Zero Clipped Buttons & Clean Labels:** Audit all button sizing/padding so no text clips, and replace all raw `snake_case` / underscore strings (`on_point`, `fat_quarter`, `project_cut`, etc.) with clean human-readable labels.
    - **Comprehensive Tooltips:** Add clear action + shortcut + description tooltips to every tool button, toolbar item, panel icon, and menu action.
14. **Milestone 14 — Effortless Stash Entry, Smart Swatch Capture & Stash-Driven Design *(Done)*:**
    - **Low-Friction Stash Data Entry:**
      - Right-click / inline quick-add from Fabric Palette (`+ FQ`, `+ ½ yd`, `+ 1 yd`, `+ 2 yd`) and inline `±¼ yd` / `±1 qty` steppers inside the Stash Manager.
      - **Rapid Spreadsheet Bulk Entry Grid** (filter by brand/collection and tab down entering yardage, FQs, and bins) plus **Remember Last Bin / WOF / Pre-Washed**.
      - **One-Line Shorthand Quick-Add Parser** (e.g., `"3 fq Kona Indigo Bin B prewashed"` or `"Kona Snow 2.5yd Shelf A"`).
      - **Bundle / Pre-Cut Pack Adder** (add multi-fabric FQ bundles, Jelly Rolls, Layer Cakes, Charm Packs in one click), **"Also Add to Stash"** option inside Swatch & Batch Importers, and CSV stash import/export.
    - **Smart Swatch Capture & Ingestion Upgrades** *(see [SWATCH_CAPTURE_GUIDE.md](SWATCH_CAPTURE_GUIDE.md))*:
      - **Scanner DPI Auto-Scale:** Automatically read embedded DPI (`img.info["dpi"]`) from flatbed scans to compute exact `swatch_scale_in` with zero manual calibration.
      - **Multi-Swatch Scan Splitter:** Drop a single flatbed scan containing 4–6 swatches and split/crop them into separate library entries in one pass.
      - **4-Corner Perspective Straighten & White-Balance Eyedropper:** Click 4 corners of a `6"×6"` ruler or cutting-mat square to de-warp phone tilt and set physical scale in one step, plus a 1-click neutral white/gray-card eyedropper for true color.
      - **Clipboard Paste (`Ctrl+V`), Drag-and-Drop & Auto-Trim:** Paste shop swatches directly from a browser, automatically strip white vendor borders/ruler strips, and parse manufacturer/collection/SKU metadata from filenames during batch import.
      - **Phone-to-Desktop Inbox:** Watched fabric inbox folder (ideal for KDE Connect / Syncthing) and optional local-network QR upload page for cable-free phone capture straight into Batch Import.
    - **Smart Stash Matcher & Design Aids:**
      - **"Find Eligible Stash Fabrics"** per quilt role — filter your stash to only fabrics with enough yardage (plus cut-size feasibility checking for continuous border strips vs. Fat Quarters), sorted by color/value closeness with 1-click swap.
      - **Live Stash Usage Meter** while designing (warns amber/red when layout usage approaches or exceeds owned yardage).
      - **"Auto-Color From My Stash" Generator** (generate 3–5 feasible colorways from owned fabrics and save them to Saved Colorways).
      - **Backing & Wideback Stash Finder** and **Precut "What Can I Make?" Calculator**.
15. **Milestone 15 — Color Harmony, Value Balance & Modular Layouts *(Done)*:**
    - **Hero Print → Matching Palette Extractor:** Extract 4–6 dominant colors from any patterned print swatch (with color-wheel harmony fallback for solids) and suggest closest matching solids/blenders from your stash or library.
    - **Live Value Distribution Bar:** Display area-weighted Light / Medium / Dark contrast percentages and coaching hints in the status bar alongside one-click Grayscale Value Preview toggling.
    - **Modular / Mixed-Size Snapping Grid (`grid_type="modular"`):** Place blocks of any finished size (`4"`, `6"`, `8"`, `10"`, `12"`, `16"`, or custom `W × H`) anywhere on the quilt, with toggleable **Snap Together** magnetic seam-to-seam & inch-increment snapping, full move/resize/rotate/recolor/eyedropper/colorway/yardage/export support.
    - **On-Point Setting & Corner Triangles:** Automatic exact oversized straight-of-grain cutting math (QST side setting squares & HST corner squares) in the Yardage Estimator and Pattern Summary PDF.
16. **Milestone 16 — Sewing Room Companion (Project Spec Card & Cutting Checklist) *(Done)*:**
    - **Quilt Project Spec Card:** Store recipient, occasion, maker, batting, thread, backing/binding, start/finish dates, and care/assembly notes inside `.gracie` files (with a live Quilt Label preview & copy button in `File → Project Spec Card…`), printed cleanly on Page 1 of the Pattern Summary PDF.
    - **Interactive Cutting Mat Checklist:** Check off WOF strips directly inside the `Yardage & Cutting Estimator` WOF Cutting Diagrams tab (persisted inside `.gracie` with live progress, fabric check-all, and reset), plus printable `[ ]` / `[✓]` cut checkboxes on the Pattern Summary PDF.
17. **Milestone 17 — Dedicated FPP Designer Workshop & FPP Library *(Done)*:**
    - **Reusable `FPPPattern` Library & Palette Tab:** Store multi-section Foundation Paper Piecing patterns (`Section A`, `B`, `C`…) as first-class assets in SQLite (schema v4) alongside Blocks and Fabrics, with a dedicated **FPP** tab in the Library palette, 4 built-in multi-section starter FPP patterns, `.graciefpp` import/export, and one-click/double-click placement onto any quilt canvas (`FPPLayer`) with full Yardage, Stash, and Colorway integration.
    - **FPP Designer Workshop (Parallel to Block Designer):** Full-featured FPP drafting window (`Library → FPP Designer Workshop…` / `Ctrl+Shift+F`, or standalone via `gracie-blue --fpp`) supporting:
      - Faded **Reference Photo** underlay for tracing photos/sketches.
      - **Freeform Straight-Line Split Tool** with vertex/edge/grid snapping to subdivide arbitrary polygons (plus piece merging and Undo/Redo).
      - **Multi-Section Grouping & Y-Seam Validator:** Assign pieces to sections (`A, B, C…`), automatically validate whether each section has a legal straight-line FPP sewing order via backward collinear peeling, and highlight Y-seam conflicts in red.
      - **Auto-Numbering & Step-Through Sewing Preview:** Automatically compute valid `A1, A2, A3…` sewing sequences and step through assembly piece-by-piece.
      - **Fabric Coloring & Direct Mirrored 1:1 PDF Export:** Assign fabrics from your live Library/Stash and export Page 1 unmirrored **FPP Assembly Key** + Page 2+ tight-bounded mirrored 1:1 section templates with `1/4"` seam allowances.
18. **Milestone 18 — Photo-to-Quilt & Photo-to-FPP Pipeline *(Done)*:**
    - **Stage 1 — Photo-to-Mosaic / Postage-Stamp & HST Quilt:** Quantize any imported photograph onto a square or Half-Square Triangle (`HST`) quilt grid matched directly to your personal stash, solids library, or full fabric library (with optional error-diffusion dithering and monochrome value-matching) to generate a complete editable `.gracie` quilt with instant yardage and cutting lists (`Pattern → Photo-to-Quilt Studio…`).
    - **Stage 2 — Zero-Y-Seam BSP Photo-to-FPP Vectorization:** Recursively partition any photograph using either **Organic Shapes (No Grid — Auto-Angles)** (two-level angled BSP tree creating natural triangles, trapezoids, and pentagons with adaptive detail, exact angled `1/4"` polygonal seam outlines, and automatic bottom-up tree-joining instructions) or a **Regular Grid** up to `8×8 = 64` subsections (`A–BL`), guarded by physical **Min Piece Size** so pieces stay sewable — mathematically guaranteed to have zero Y-seams and valid straight-line sewing order (`A1, A2…`), handing off directly to the **FPP Designer Workshop**, FPP Library, quilt canvas, or full Assembly Key + Instructions + 1:1 Tiled PDF.

### Phase 4 — Non-Square Blocks, Modular-First Layout & Specialty Quilt Geometries

19. **Milestone 19 — True Rectangular Blocks & Aspect-Aware Block Studio *(Done)*:**
    - **Independent Aspect Ratio in Block Designer:** Support separate `Columns × Rows` (plus quick presets `1:1 Square`, `2:1 Wide`, `1:2 Tall`, `3:2`, `4:3`, `3:4`, `Custom`) so rectangular blocks draft at their true aspect ratio with accurate diagonals, snap points, curves, and symmetry (and `90°` rotate swaps `grid_cols ↔ grid_rows` cleanly with Undo/Redo).
    - **True-Aspect Previews & Brick Repeats:** Render letterboxed true-aspect block thumbnails in the Palette/Library and add an optional **Brick / Half-Drop Offset** mode in the Block Designer Repeat Preview alongside standard grid tiling.
    - **Aspect-Aware Size Guides (`W × H`):** Extend optional block size guidance to `W × H` (e.g., Suggested `12" × 6"`, Min `4" × 2"`), auto-sizing rectangular blocks to their natural proportions when placed on Modular or Freeform layers, and fixing rotated rectangular snapping (`footprint_size_in()` so a `12" × 6"` block rotated `90°` snaps seam-flush as `6" × 12"`).
    - **Rectangular Cell Rotation Guidance & Built-Ins:** Offer gentle aspect-mismatch / `180°` rotation guidance on fixed rectangular `SquareGrid` cells, plus a curated set of classic rectangular built-in blocks (e.g., `2:1 Flying Geese`, `Tall House`, `Brick / Subway Tile`).
20. **Milestone 20 — Modular-First Multi-Size Canvas, Smart Fills & Copy/Paste *(Done)*:**
    - **Multi-Select, Copy/Paste & Duplicate on Modular & Freeform Layers (`Ctrl+C` / `Ctrl+V` / `Ctrl+D`):** Marquee drag-select and `Shift+Click` multiple Modular blocks, Floating Blocks, and Appliqué shapes; copy, paste, and duplicate single items or entire multi-block clusters with smart seam-flush placement, group move/rotate/flip/delete, and Align / Distribute edge tools.
    - **Smart Auto-Fill & Row/Column Run Tools:**
      - **Fill Quilt:** Tile the selected block (or selected cluster / A–B alternating / Brick half-drop / Scrappy pattern) across the quilt canvas at each block's suggested `W × H` (with optional sashing/gutter spacing).
      - **Fill Horizontally (Row Run) & Fill Vertically (Column Run):** Repeat the selected block(s) across a horizontal row or vertical column from a clicked anchor or selected block — spanning edge-to-edge or filling the gap up to neighboring blocks — with optional alternating rotation/flip for instant Flying Geese bands, piano-key borders, and strip runs.
      - **Fill Empty Region:** Click an open rectangular gap surrounded by placed blocks to automatically pack it with the active block.
    - **Modular-First Studio Workflow & Seamless Grid Conversion:**
      - Promote **Modular / Multi-Size Layout** as a first-class choice on the Start Screen and New Quilt dialog (while keeping Classic Square Grid and specialized tessellation grids available for sashing/symmetry workflows and full `.gracie` backward compatibility).
      - Add one-click **Layer → Convert Square Grid to Modular Layout** so users who start with a uniform grid can break out into mixed-size blocks anytime without losing any placed blocks, fabrics, or rotations.
21. **Milestone 21 — Pieced Polygon Blocks (Hexagon, 60° Triangle & 60° Diamond) *(Done)*:**
    - **Polygon Block Shapes in Block Designer:** Choose **Block Shape** (`Rectangle / Square`, `Hexagon`, `60° Triangle`, `60° Diamond`) when creating a block, with isometric / triangular snap grids and `3-fold` / `6-fold` rotational & mirror symmetry inside the polygon boundary.
    - **Native Polygon Mapping & Zero Clipping Distortion:** Map pieced Hexagon, 60° Triangle, and 60° Diamond blocks cleanly onto matching quilt grid layers (`HexGrid`, `TriangleGrid`, `DiamondGrid`) and Modular/Freeform layers with exact vertex alignment, `60°` / `120°` rotation steps, and full Yardage, Cutting List, and 1:1 PDF template support.
    - **Geometry-Aware Block Palette:** Show subtle shape badges (`Hex`, `60° Tri`, `60° Dia`, `2:1`) and smart compatibility hints/filters so blocks matching the active layer surface immediately, along with starter pieced polygon blocks (e.g., `Hexagon Star`, `60° Kaleidoscope Wedge`, `Tumbling Star Diamond`).
22. **Milestone 22 — Specialty Interlocking Curved & Shaped Quilt Grids *(Done)*:**
    - **Dedicated Non-Polygon Tessellation Grids:** Add classic interlocking quilt geometries as first-class `GridLayer` types — **Clamshell**, **Apple Core**, and **Tumbler** (joining existing `Double Wedding Ring`) — with crisp curved/trapezoidal cell boundaries, drag-to-paint recoloring, and optional alternate-row color schemes.
    - **Curved Template Printing & Yardage Math:** Extend the Yardage Estimator and 1:1 Tiled PDF exporter with accurate curved-piece area, `1/4"` seam-allowance cutting templates, and registration notches for Clamshell, Apple Core, and Tumbler layouts.

### Phase 5 — Shaped Outer Borders, Digital Cutter Export, Appliqué Motif Studio & Pieced Border Studio

23. **Milestone 23 — Shaped / Non-Straight Outer Borders (Scalloped, Rounded, Wavy & Prairie-Point) *(Done)*:**
    - **Outer Edge Shapes on Outermost Border Layer:** Add **Edge Shape** (`Straight`, `Scalloped`, `Rounded Corners`, `Wavy / Swag`, `Sawtooth / Prairie-Point`) with configurable target repeat width, depth/radius, and automatic corner-turn fitting so scallops and points land symmetrically at all 4 corners.
    - **Shaped Quilt Silhouette & Export Clipping:** Clip the quilt canvas background, outer border rendering, and PNG/SVG/PDF exports to the exact shaped outer silhouette so curved/scalloped edges display cleanly against the studio surround.
    - **Bias Binding Yardage & 1:1 Marking Templates:** Keep rectangular strip cutting math for the border fabric (sew straight, trim after quilting), compute exact curved perimeter and flag **Bias Binding** yardage in the Yardage Estimator & Pattern PDF, and export 1:1 printable scallop/corner marking templates (PDF).
24. **Milestone 24 — Laser Cutter & Digital Cutter Nested Cut-Sheet Export (SVG / DXF) *(Planned)*:**
    - **2D Nested Cut-Sheet Engine:** Collect all quilt pieces grouped by fabric with configurable seam allowance and kerf spacing, and tightly 2D-nest polygons (squares, triangles, diamonds, hexagons, curves, appliqué, FPP pieces) onto user-specified bed/fabric sheet dimensions (auto-paginating across sheets).
    - **Grain Direction & Dog-Ear Controls:** Support straight-of-grain locking (`0°/180°`), `90°` rotation, or free rotation for non-directional fabrics, plus optional dog-ear / sharp-tip blunting.
    - **Color-Coded Laser / Plotter SVG & DXF Output:** Export clean hairline **Cut** outlines (`#FF0000`), optional **Score / Etch** seam-line guides (`#0000FF`), piece ID labels, and a `1"` calibration square in both **SVG** and **DXF** formats (`File → Export → Export Laser / Digital Cutter Cut-Sheets…`).
25. **Milestone 25 — Dedicated Appliqué Motif Designer Workshop & Reusable Motifs Library *(Planned)*:**
    - **Reusable `AppliqueMotif` Library & Palette Tab:** Store multi-piece appliqué motifs as first-class assets in SQLite alongside Blocks and FPP Patterns, with a dedicated **Motifs** tab in the Library palette, curated starter motifs, `.graciemotif` pack import/export, and one-click stamping & recoloring onto Freeform layers.
    - **Appliqué Motif Designer Workshop:** Focused vector workshop dialog (matching **Block Designer** and **FPP Designer**) with Bezier curve handles, radial/mirror wreath symmetry (`4×` / `8×` Baltimore Album style), Grouping/Ungrouping, Boolean Weld (Union) & Punch Hole (Subtract), and optional underlap bulk-trimming for layered pieces.
26. **Milestone 26 — Pieced Border Rotation, Symmetry & Whole-Unit Fitting *(Planned)*:**
    - **Lock Unit Size & Fit Whole Units (Spacer Border Math):** Today `_pieced_edge_pieces()` rounds the unit count independently per edge, so units silently stretch differently on top/bottom vs. left/right (squares stop being square). Add a **Lock Unit Size** toggle that keeps every unit at the exact `pieced_unit_length_in` on all edges, a live mismatch warning (e.g. *"Sides off by 1.25" — 0.6 unit"*), and a one-click **Fit Whole Units** button that computes the inner **spacer border** width (or suggests the nearest unit length) needed so both directions take an exact whole number of units — mirroring the grid **Fit Whole Units Inside Borders** button.
    - **Unit Rotation Controls:** Add **Base Rotation** (`0° / 90° / 180° / 270°`, applied on top of the automatic per-edge orientation) and **Alternate Rotation** (rotate every other unit by `90°` or `180°`) so a single HST or Flying Geese block produces zigzag, sawtooth, streak-of-lightning, and reversed-geese borders. Add per-unit **click-to-rotate overrides** (stored as `pieced_unit_overrides: dict[str, dict[int, int]]` keyed by edge → unit index → rotation), matching the right-click quick-paint workflow.
    - **Symmetry Modes:** **Edge Symmetry** — `None`, `Mirror at Center (Inward)`, `Mirror at Center (Outward)`, with an optional dedicated **Center Unit** block for odd counts (e.g. geese flying toward the middle of each edge). **Around-Quilt Symmetry** — `Rotational` (current default, 4-fold) vs. `Mirror` (left/right and top/bottom edges reflect rather than rotate, which matters for chiral blocks such as pinwheels and swirls).
    - **Butt-Corner Strip Orientation (Overlap Order):** Today `_solid_edge_polygons()` always runs the top/bottom strips the full outer width with the side strips butting between them. Add a **Strip Orientation** option for `Butt` corners: `Top & Bottom Full Width` (current), `Sides Full Length` (left/right strips run the full outer height, top/bottom fit between), and `Pinwheel / Partial Seam` (each strip overlaps the next clockwise or counter-clockwise, Log Cabin style). Applies to solid and pieced borders, round-trips in `.gracie`, and updates strip cut lengths in the Yardage Estimator, Cutting Mat Checklist, and Pattern PDF (including which strips need WOF piecing).
    - **Corner-Turn Behavior:** `Cornerstone Block` (current), `Continuous` (pattern direction turns the corner with an automatically rotated corner unit), and `Dedicated Corner Unit` (choose any Library block, auto-rotated per corner), with `.gracie` round-trip, canvas/export rendering, and yardage/cutting updates for every mode.
27. **Milestone 27 — Pieced Border Sequences, Scrappy Cycling & Multi-Row Borders *(Planned)*:**
    - **Repeat Sequences:** Alternate two or more Library blocks along a border with a simple sequence editor (`A-B`, `A-A-B`, star + plain spacer unit, etc.).
    - **Scrappy Fabric Cycling:** Per-slot fabric lists that cycle sequentially or draw randomly (seeded, re-rollable) from a fabric set or the personal stash, instead of one fabric per color slot.
    - **Multi-Row Pieced Borders:** Stack 2+ rows of units within one border layer with per-row rotation/mirroring (two mirrored HST rows → diamonds; two geese rows → Wild Goose Chase).
    - **Half-Unit Offset / Repeat Start:** Shift where the repeat begins so a unit (rather than a seam) is centered on each edge.

---

## Future Wishlist & Testing Notes
See [WISHLIST.md](WISHLIST.md) for the living scratchpad of testing notes, rough edges, and new ideas.
