# Gracie Blue — Comprehensive Feature Testing Guide

This guide walks through **every feature in Gracie Blue** in practical, hands-on order so you can test the entire app systematically and capture detailed feedback.

> **Tip while testing:** Check off each box (`[x]`) as you go, and jot down any rough edges, visual glitches, confusing labels, or wishlist ideas in the **Feedback Log** at the bottom of this file (or directly inline under any section).

**Launch command:**
```bash
uv run gracie-blue
# Or launch straight into the FPP Designer Workshop:
uv run gracie-blue --fpp
```

---

## 1. Startup, Navigation, Themes & Workspaces
- [ ] **Start Screen:** Launch `uv run gracie-blue`. Verify the Start Screen offers standard quilt size presets (Baby, Lap/Throw, Twin, Queen, King) and Recent Projects. Create a new **Lap / Throw** quilt.
- [ ] **Light & Dark Themes (`View → Theme`):** Switch between **Light Studio** and **Dark Studio**.
  - *What to check:* All toolbar icons (Undo, Redo, Select, Place, Rotate, Recolor, Clear, Eyedropper, Freeform, Design Block) stay clearly visible in both themes; checkboxes have crisp, visible borders and checkmarks in both themes; no dark-on-dark or white-on-white controls.
- [ ] **Workspaces (`View → Workspace`):** Try **Design**, **Color & Value** (switches to Grayscale + hides grid lines), and **Canvas Focus** (hides docks for maximum viewing area). Toggle back to **Design**.
- [ ] **Canvas Pan, Zoom & Rulers:**
  - Scroll wheel zooms smoothly; `Space + Drag` or Middle-Mouse pans; `Ctrl+0` fits quilt to view.
  - Status-bar zoom slider and synchronized top/left rulers match the quilt dimensions.
  - Switch **Display Units** (`View → Display Units` or Properties panel) between `in`, `cm`, and `mm` and confirm rulers and spinboxes update cleanly.
- [ ] **Tooltips & Labels:** Hover across toolbar buttons, Tool Options bar, Properties panel, Layers panel, and menus. Confirm tooltips are helpful and there are no raw `snake_case` underscores in any visible UI label.
- [ ] **Keyboard Shortcuts (`Help → Keyboard Shortcuts`):** Verify shortcut dialog opens cleanly and lists current tools.

---

## 2. Grid Types & Core Block Placement
Test creating new quilts (`File → New Quilt…`) or adding grid layers (`Layer → Add Custom Grid Layer…`) across all grid families:

### A. Block-Based Grids
- [ ] **Square Grid:**
  - Select a block (e.g., *Sawtooth Star* or *Pinwheel*) in the **Blocks** tab and a fabric in **Fabrics**.
  - **Place Block (`B`):** Click cells to place; click again or right-click to rotate 90°; test **Symmetry** mode (Mirror / 4-Way Pinwheel) and **Fill Empty Cells**.
  - **Rotate / Flip (`R`):** Click to rotate CW (`Shift+Click` CCW), right-click to flip.
  - **Select / Copy / Paste (`V`):** Drag across cells, `Ctrl+C`, click another cell, `Ctrl+V`. Try **Edit → Alternating / Checkerboard Layout…** and **Edit → Scrappy Randomizer…**.
  - **Clear Cell (`X`):** Click a cell to clear it.
- [ ] **On-Point (`45°`) Grid:**
  - Create an On-Point grid (`3×3` or `4×4`, `12"` blocks) and fill with blocks.
  - Open **Pattern → Yardage & Cutting Estimator…** and verify the **On-Point Setting & Corner Triangles** section shows exact oversized QST side squares (`18.25"` for 12" blocks) and HST corner squares (`9.375"`).
- [ ] **Modular / Mixed-Size Snapping Grid:**
  - Create a new quilt or grid layer with Geometry = **Modular / Mixed-Size Blocks**.
  - In the Place (`B`) Tool Options bar, pick `12"` and click near the top-left corner to place a 12" block.
  - Switch size to `6"` (or custom `4" × 8"`) and click near the right edge of the 12" block. Verify it snaps flush seam-to-seam.
  - Switch to **Select / Move (`V`)**, drag blocks around to verify magnetic snap guides, resize from corners, rotate from the top handle, and press `Delete` to remove a block.
  - **Uncheck `Snap Together`**, then place/drag a block to confirm completely free un-snapped positioning.
  - Verify Recolor (`G`) and Eyedropper (`I` / `Alt+Click`) work on individual patches of modular blocks.

### B. Fabric-First Tessellation Grids
- [ ] **Hexagon (EPP), Diamond, Triangle (Pyramids):**
  - Create one of each. Notice the Place tool automatically adapts to **Paint Fabric** mode (click & drag across cells to paint fabrics seamlessly without picking a block).
- [ ] **Double Wedding Ring:**
  - Create a Double Wedding Ring grid. Paint centers, cornerstones, melons, and segmented arc wedges. Test **Recolor (`G`)** with **Region** scope (`Block` scope) to recolor all melons or centers together.

---

## 3. Recoloring, Value Balance, Hero Print & Colorways
- [ ] **Recolor Scopes (`G`):** Test all 4 scopes in the Tool Options bar:
  - **Patch** (single clicked triangle/square)
  - **Block** (all matching color slots in that block)
  - **Layer** (all matching fabric instances on the active layer)
  - **Quilt / Global** (swap fabric across the entire quilt)
- [ ] **Eyedropper (`I` or `Alt+Click` from any tool):** Click any patch on any layer (grid, modular, border, freeform, FPP) and confirm it picks that fabric in the palette.
- [ ] **Live Value Distribution Bar (Status Bar):**
  - Watch the `L / M / D` bar in the bottom status bar update as you place/recolor light, medium, and dark fabrics.
  - Hover over it to check the contrast coaching tooltip; **click the bar** to toggle **Grayscale Value Check (`Ctrl+Shift+G`)**.
- [ ] **Hero Print → Matching Palette Extractor:**
  - Right-click any patterned print (or solid) in the Fabric Palette → **Extract Matching Palette…** (or **Pattern → Extract Palette From Hero Print…**).
  - Adjust color count (`3–8`), toggle **Solids & Blenders only**, verify `In Stash` indicators, and select a suggested match to jump straight to it in the palette.
- [ ] **Saved Colorways (`Pattern → Saved Colorways…`):**
  - Save Colorway 1 ("Original"), recolor the quilt dramatically, save Colorway 2 ("Alternate").
  - Press the quick colorway toggle (`Pattern → Toggle Next Colorway`) to flip back and forth instantaneously without touching layout geometry.

---

## 4. Layers, Properties Panel, Sashing, Borders & History
- [ ] **Properties Pane Collapsible Sections:**
  - Verify every section (`Quilt Canvas`, `Layer`, `Grid Properties`, `Sashing`, `Border Properties`, `Freeform Items`, `Reference Image`, `FPP Section`, `Sewing Order`) collapses/expands cleanly.
  - Verify **Sashing** starts collapsed when unused and auto-expands when sashing width > `0"`.
- [ ] **Sashing & Cornerstones (Square Grid):**
  - Set Sashing Width to `2.0"`, toggle **Include Outer Edges** and **Cornerstones**, and pick strip + cornerstone fabrics. Verify Yardage includes sashing strips.
- [ ] **Borders (`Layer → Add Border Layer…`):**
  - Test **Butt (Straight)**, **Mitered (45°)**, **Cornerstone**, and **Pieced Border** (Piano Keys or any library block!).
  - Stack a 2nd outer border and check **Fit Inside Quilt Canvas** vs. auto-expanding canvas.
- [ ] **Layers Panel:** Reorder layers with up/down arrows, toggle visibility, lock a layer (confirm edits are blocked while locked), adjust opacity slider, duplicate/delete a layer.
- [ ] **Undo / Redo & History Panel:** Perform 5–6 actions, test `Ctrl+Z` / `Ctrl+Y`, and click an earlier step directly in the **History** panel to jump back.

---

## 5. Block Designer Workshop & Block Library
- [ ] **Open Block Designer (`Ctrl+B` or `+` button on Blocks tab):**
  - Draw straight seams (`S`), bend a curved seam (`C`), stamp a sub-unit (`U` — HST, Flying Geese, Drunkard's Path, etc.), erase a seam (`E`), paint color slots (`P`).
  - Test **Symmetry** (Mirror H/V, 4-Way Rotate) and live **Repeat Preview** (`2×2` / `3×3`).
  - Save the custom block → verify it appears in the **Blocks** tab and places cleanly on a quilt.
- [ ] **Edit / Delete Custom Block:** Edit your custom block, confirm built-in blocks can be duplicated (edit saves a copy) and cannot be deleted.
- [ ] **Block Packs & SVG Import (`Library` menu):**
  - Export custom blocks (`.gracieblock`), import an SVG block, and test **Save Selected Grid Cells as Block** (`Select` 2×2 cells → `Library → Save Selected Cells as Block`).

---

## 6. Fabric Library, Swatch Importer & Capture Tools
- [ ] **Search & Filters (Fabrics Panel):** Test instant search, sort by Name / Hue / Value, filter by Favorites (`★`), In Stash, In Quilt, Manufacturer, and Tags; toggle between List view and Visual Swatch Grid view.
- [ ] **Swatch Importer (`+` button on Fabrics tab or `Library → Add Fabric Swatch…`):**
  - Import a fabric photo (or paste directly from clipboard with `Ctrl+V` / drag-and-drop an image onto the dialog).
  - Test **Auto-Trim Borders**, **4-Corner Perspective Straighten** (click 4 corners of a ruler/cutting mat square), **White-Balance Eyedropper**, **DPI Auto-Scale**, and **Ruler Calibration**.
  - Check **"Also add to Personal Stash"** and save.
- [ ] **Batch Import & Multi-Swatch Scan Splitter (`Library → Batch Import Fabrics…`):**
  - Test folder import with filename metadata parsing (`Manufacturer - Collection - Name`).
  - Test **Split Multi-Swatch Scan** if you have a scanned page with multiple swatches.
- [ ] **Watched Fabric Inbox (`Edit → Preferences` / `Library → Check Fabric Inbox`):**
  - Set an inbox folder in Preferences, drop an image into it, and confirm Gracie Blue detects new swatches ready for batch import.

---

## 7. Personal Stash Manager & Smart Stash Planner
- [ ] **Quick-Add from Palette:** Right-click any fabric in the palette → add a Fat Quarter, ½ Yard, or 1 Yard. Confirm the `[0.50 yd]` inline badge appears immediately.
- [ ] **Stash Manager (`Library → Personal Stash Manager…`):**
  - Test **Shorthand Quick-Add** (e.g., type `2.5 yd 44" bin A3 prewashed` or `3 fq bin B1`).
  - Use inline `±¼ yd` / `±1 qty` steppers and confirm **Remember Last Bin/WOF**.
  - Test **Rapid Bulk Entry Grid**, **Add Bundle / Precut Pack** (Fat Quarter Bundle, Jelly Roll, Charm Pack), and **CSV Import / Export**.
- [ ] **Live Stash Usage Meter (Status Bar):**
  - Watch the status bar pill (`Stash: X/Y covered`) shift color (green / amber / red) as your quilt uses owned vs. unowned fabrics. Click it to open the Yardage / Stash view.
- [ ] **Smart Stash Planner (`Pattern → Smart Stash Planner…`):**
  - **Eligible Stash Matcher:** Check which stashed fabrics have enough yardage *and* cut-size feasibility (e.g. continuous border strips vs. Fat Quarters), and 1-click swap a fabric.
  - **Auto-Color From My Stash (`Pattern → Auto-Color From My Stash…`):** Generate feasible colorways from owned fabrics and save one as a Colorway.
  - **Backing & Wideback Stash Finder:** Check wideback/backing suggestions for the current quilt size.
  - **Precut "What Can I Make?" Calculator (`Pattern → Precut Quilt Calculator…`):** Pick a precut pack (Charm Pack, Layer Cake, Jelly Roll, FQ Bundle) and check generated quilt plans.

---

## 8. Freeform / Appliqué, Reference Layer & Quilting Preview
- [ ] **Reference Tracing Layer (`Layer → Add Reference Tracing Image…`):** Load a tracing photo, adjust opacity/position/size in Properties, lock it.
- [ ] **Freeform / Appliqué Layer (`Layer → Add Freeform Layer` + `D` tool):**
  - Stamp shapes (Circle, Heart, Petal, Star, Tumbler), drop floating blocks, or click vertices to trace a custom polygon.
  - Switch to **Select / Move (`V`)** to drag with alignment snap guides, scale from corners, rotate from the top handle, rename in Properties, or press `Delete`.
- [ ] **Quilting Stitch Overlay (`View → Quilting Overlay Preview…`):** Try Matchstick, Crosshatch, Echo, and Stipple overlays with custom thread color, spacing, angle, and opacity.

---

## 9. Dedicated FPP Workshop & FPP Library
- [ ] **FPP Library Tab (Left Palette → `FPP` tab):**
  - Browse the 4 built-in starter patterns (*Flying Geese Stack*, *Origami Heart*, *Evergreen Pine Tree*, *Compass Starburst*) and test search.
  - Double-click a starter pattern (or click the `+` layer button) to **place it onto the quilt canvas**.
  - Switch to **Select / Move (`V`)** and drag the placed FPP pattern around the quilt canvas, scale from corners, and rotate from the top handle — verify all sections (`A, B, C…`) move together cleanly!
  - Right-click a pattern in the **FPP** tab → **Export FPP PDF (Assembly Key + Tiled Templates)…** and inspect the PDF.
- [ ] **FPP Designer Workshop (`Library → FPP Designer Workshop…`, `Ctrl+Shift+F`, or `uv run gracie-blue --fpp`):**
  - **Unmodified Reference Photo → Position → Set & Crop:**
    1. Click **Load Photo…** with a non-square photo. Confirm it loads at unmodified native `100%` aspect ratio (no stretching!) and automatically enters **Adjust Photo (`M`)** mode.
    2. Drag to move, drag corners or scroll wheel to scale, drag the top handle to rotate, try **Fit**, **100%**, and **Flip H**.
    3. Click **Set & Crop Photo** → confirm it crops cleanly to the FPP frame and switches to **Split Line (`S`)**. Click **Re-Adjust Photo** to verify non-destructive re-framing.
  - **Drafting & Y-Seam Validation:**
    1. Drag straight **Split Lines (`S`)** across pieces; verify vertex/edge/grid snapping.
    2. Try creating a 3-way **Y-seam** (3 rays meeting at an interior point) inside Section A → confirm the **Y-Seam Validator** turns red and highlights the conflicting pieces!
    3. Switch to **Assign Section (`A`)**, pick `Section B`, and click one red piece → confirm the validator turns green (`✓ All sections valid FPP sewing order`)!
    4. Test **Merge Pieces (`E`)**, **Paint Fabric (`P`)** with real library fabrics, **Auto-Number**, Undo/Redo, and the **Step-Through Sewing** slider (`A1 → A2 → A3…`).
  - **Save & Export:**
    - Click **Export Mirrored FPP PDF…** directly from the workshop and verify **Page 1 Assembly Key**, **Page 2+ Step-by-Step Joining Instructions**, and **1:1 Mirrored Tiled Section Sheets**.
    - Test **Save to FPP Library**, **Save & Place on Quilt**, and `.graciefpp` pack Import/Export (`Library` menu).

---

## 10. Photo-to-Quilt Studio (Mosaic & High-Detail Photo-to-FPP)
Open **Pattern → Photo-to-Quilt Studio…** and load a colorful photo:

- [ ] **Stage 1 — Mosaic / Postage-Stamp Quilt:**
  - Try **Solid Squares** (`24×24`, `2.0"` squares) with **Dithering** on/off.
  - Switch to **Squares + Half-Square Triangles** and observe smoother diagonal edges in the preview.
  - Try **My Personal Stash Only** and **Match by Value (Monochrome / Portrait)**.
  - Click **Create Mosaic Quilt** → confirm it opens as a full editable quilt on the main canvas with instant Yardage and Stash checking.
- [ ] **Stage 2 — Geometric FPP (Organic Non-Grid Shapes OR Up to 64 Grid Subsections):**
  - Switch to the **Geometric FPP** tab.
  - **Organic Shapes (No Grid — Auto-Angles):** Try `12`, `24`, or `48` Target Sections on a `36" × 36"` quilt. Verify it creates natural odd-shaped polygonal sections (triangles, trapezoids, pentagons) following the photo's real angles — with more detail in busy areas and clean large pieces in flat areas.
  - **Regular Grid (`Cols × Rows`):** Switch Section Style to **Regular Grid** and try `4 Quadrants (2×2)`, `16 Sections (4×4)`, and `64 Sections (8×8)`.
  - Adjust **Min Piece Size** (`0.50"` vs `1.25"`) with **Auto-Split All Sewable Pieces** checked (and unchecked with a custom Max Pcs / Sec cap). Confirm zero impossible slivers and `✓ Zero Y-seams`.
  - Click **Export FPP PDF…** directly from Photo-to-Quilt Studio and verify the multi-page PDF contains:
    - Page 1: Unmirrored colored **Assembly Key** with exact polygonal section outlines & badges (`A–BL`),
    - Page 2+: **Step-by-Step Joining Instructions** (exact zero-Y-seam tree order for Organic mode, or Row-by-Row order for Grid mode),
    - Remaining pages: **1:1 Tiled Mirrored Templates** with true angled `1/4"` dashed seam allowances and 1" scale square.
  - Click **Open in FPP Designer…** → confirm the generated FPP pattern opens in the FPP Designer with the source photo pre-loaded underneath for manual refinement!

---

## 11. Sewing Room Companion, Saving & Exports
- [ ] **Project Spec Card (`File → Project Spec Card…`):**
  - Fill in Recipient, Occasion, Maker, Batting, Thread, Dates, Care Instructions, and Assembly Notes.
  - Check the live **Quilt Label Preview** and click **Copy Label Text**.
- [ ] **Yardage Estimator & Interactive Cutting Mat Checklist (`Pattern → Yardage & Cutting Estimator…`):**
  - Inspect exact vs. `1/8 yd` rounded yardage, backing, binding, On-Point setting triangles, and Personal Stash shortfall + **Deduct from Stash** / **Undo Last Deduction**.
  - Switch to **WOF Cutting Diagrams & Checklist**: check off several WOF strips, verify strikethrough + live progress (`Cut Progress: X / Y strips`), try **Check All (Fabric)** and **Reset Checklist**.
  - Save the `.gracie` project, close/reopen it, and confirm both the **Project Spec Card** and **checked WOF strips** persisted!
- [ ] **All Export Formats (`File → Export`):**
  - [ ] **PNG Image** & **SVG Vector** (check clean seams, textures, borders, modular & FPP layers).
  - [ ] **Pattern Summary & Cutting Guide PDF:** Verify Page 1 has Overview + Yardage + On-Point specs + **Project Spec Card**, and Page 2+ has Visual WOF Bolt Diagrams + printable `[ ]` / `[✓]` cut checkboxes.
  - [ ] **1:1 Tiled Printable PDF (Full Quilt)** (Letter & A4, registration marks, 1" scale check).
  - [ ] **1:1 Mirrored FPP Templates PDF** (confirm `"Include FPP Assembly Key & Step-by-Step Joining Instructions"` works from both `File → Export` and `Properties Panel → Export Mirrored FPP PDF…`).
  - [ ] **Portable Bundle (`.gracie` ZIP):** Export and reopen to confirm embedded swatch images load cleanly.
- [ ] **Autosave & Crash Recovery:** Confirm modified indicator (`*`) updates accurately and save prompts work on close.

---

## Feedback & Bug Log
*Fill in anything you notice while testing (paste this back into chat whenever you're ready for fixes/polish!):*

| Area / Section | Severity (Bug / UX / Idea) | What Happened / What You Expected |
|---|---|---|
| e.g., Section 9 (FPP Designer) | UX | |
| | | |
| | | |
